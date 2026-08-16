import json
import logging
import asyncpg
import datetime
from collections.abc import AsyncGenerator

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from patient_agent_bench.config import ModelConfig

from backend import db
from backend.agent import AsyncAssistantAgent
from backend.sandbox import PersistentHealthcareSandbox
from backend.schemas import PatientSummary
from backend.tools import create_intake_tools

logger = logging.getLogger(__name__)

EMERGENCY_KEYWORDS = [
    "chest pain", "difficulty breathing", "can't breathe", "severe bleeding", 
    "unconscious", "stroke", "seizure", "heart attack",
    "suicidal", "self-harm", "overdose", "want to die",
    "coughing up blood", "vomiting blood", "sudden weakness", "face drooping",
    "can't speak", "worst headache of my life", "vision loss",
    "deep cut", "bone sticking out", "bad burn", "poisoned"
]

def _safe_dumps(obj) -> str:
    """json.dumps that never crashes on datetime or other weird types."""
    return json.dumps(obj, default=str)

def check_emergency(message: str) -> bool:
    msg_lower = message.lower()
    return any(keyword in msg_lower for keyword in EMERGENCY_KEYWORDS)


async def chat_stream(conn: asyncpg.Connection, session_id: str, user_message: str) -> AsyncGenerator[str, None]:
    """Handles the chat interaction and streams responses back to the client."""

    session = await db.get_session(conn, session_id)
    if not session:
        yield f"event: error\ndata: {_safe_dumps({'detail': 'Session not found'})}\n\n"
        return
        
    if session.get("finished"):
        yield f"event: error\ndata: {_safe_dumps({'detail': 'Session is already finished'})}\n\n"
        return

    patient_id = session.get('patient_id')
    

    patient_profile = None
    if patient_id:
        patient_profile = await db.get_patient_profile(conn, patient_id)
        

    sandbox = await PersistentHealthcareSandbox.load_or_create(conn, session_id)
    if patient_profile:
        sandbox.patient_profile = patient_profile
    

    tools = create_intake_tools(sandbox, conn)
    
    model_config = ModelConfig(
        model_id="gpt-oss:120b", 
        provider="ollama", 
        temperature=0.0,
        max_tokens=2048
    )
    agent = AsyncAssistantAgent(
        model_config=model_config,
        current_datetime=datetime.datetime.now().strftime("%A, %B %d, %Y at %I:%M %p"),
        tools=tools
    )
    

    new_memory = await agent.summarize_memory(sandbox.clinical_memory, [{"role": "user", "content": user_message}])
    sandbox.clinical_memory = new_memory
    
    profile_str = _safe_dumps(patient_profile) if patient_profile else "None (Anonymous Session)"
    react_agent = agent.create_agent(
        user_profile=profile_str, 
        clinical_memory=sandbox.clinical_memory,
        available_slots=sandbox.available_slots
    )
    

    db_messages = await db.get_messages(conn, session_id)
    langchain_messages = []
    
    for msg in db_messages:
        role = msg['role']
        content = msg['content']
        if role == 'user':
            langchain_messages.append(HumanMessage(content=content))
        elif role == 'assistant':
            # We strip past tool_calls from history to avoid API sequence errors
            # since we don't save or reconstruct ToolMessages in the DB.
            langchain_messages.append(AIMessage(content=content))
        elif role == 'tool':
            # LangGraph handles tool messages internally during the run.
            pass 
            

    await db.add_message(conn, session_id, "user", user_message)
    langchain_messages.append(HumanMessage(content=user_message))
    langchain_messages = langchain_messages[-12:]
    
    while langchain_messages and isinstance(langchain_messages[0], ToolMessage):
        langchain_messages.pop(0)
        

    is_emergency = check_emergency(user_message)
    

    final_content = ""
    agent_tool_calls = []
        
    if is_emergency:
        final_content = "I am detecting a potential medical emergency. Please STOP and immediately call emergency services (like 112 or 108) or go to the nearest emergency room."
        yield f"event: token\ndata: {_safe_dumps({'content': final_content})}\n\n"
        
        summary = PatientSummary(
            chief_complaint="Emergency symptoms detected",
            symptoms=[user_message],
            summary="Patient reported potential emergency symptoms.",
            risk_level="HIGH",
            recommendation="Immediate medical attention required.",
            requires_human=True,
            missing_information=[]
        )
        await sandbox.persist_state(conn)
        await db.update_session(conn, session_id, finished=True, emergency=True, summary=summary.dict())
        await db.add_message(conn, session_id, "assistant", final_content)
        
        yield f"event: done\ndata: {_safe_dumps({'session_id': session_id, 'finished': True, 'emergency': True, 'summary': summary.dict()})}\n\n"
        return


    trigger_form = False
    
    try:
        async for event in react_agent.astream_events(
            {"messages": langchain_messages},
            version="v2"
        ):
            if event["event"] == "on_chat_model_stream":
                chunk = event["data"]["chunk"]
                if chunk.content:
                    final_content += chunk.content
                    yield f"event: token\ndata: {_safe_dumps({'content': chunk.content})}\n\n"
                    
            elif event["event"] == "on_tool_start":
                tool_name = event["name"]
                tool_args = event["data"].get("input", {})
                agent_tool_calls.append({"name": tool_name, "args": tool_args})
                
            elif event["event"] == "on_tool_end":
                if event["name"] == "trigger_registration_form":
                    trigger_form = True
    except asyncpg.exceptions.PostgresError as e:
        logger.error(f"Database error during stream: {e}", exc_info=True)
        yield f"event: error\ndata: {_safe_dumps({'detail': 'A database error occurred. Please try again later.'})}\n\n"
        return
    except Exception as e:
        logger.error(f"Agent stream error: {e}", exc_info=True)
        yield f"event: error\ndata: {_safe_dumps({'detail': 'An unexpected error occurred while processing your request.'})}\n\n"
        return

    if trigger_form and not sandbox.patient_id:
        yield "event: show_registration_form\ndata: {}\n\n"

    await db.add_message(conn, session_id, "assistant", final_content, agent_tool_calls if agent_tool_calls else None)
    

    finished = False
    summary = None
    
    try:

        start_idx = final_content.find('{')
        end_idx = final_content.rfind('}')
        if start_idx != -1 and end_idx != -1 and start_idx < end_idx:
            json_str = final_content[start_idx:end_idx+1]
            summary_dict = json.loads(json_str)

            if "chief_compliant" in summary_dict and "chief_complaint" not in summary_dict:
                summary_dict["chief_complaint"] = summary_dict.pop("chief_compliant")

            summary = PatientSummary(**summary_dict).dict()
            finished = True
    except Exception as e:
        logger.error(f"Failed to parse summary JSON: {e}")
        
    await sandbox.persist_state(conn)
    await db.update_session(conn, session_id, finished=finished, emergency=False, summary=summary)    
    done_data = {
        'session_id': session_id,
        'finished': finished,
        'emergency': False,
        'summary': summary,
        'patient_profile': sandbox.patient_profile if isinstance(sandbox.patient_profile, dict) else (sandbox.patient_profile.to_dict() if sandbox.patient_profile else None)
    }
    yield f"event: done\ndata: {_safe_dumps(done_data)}\n\n"
