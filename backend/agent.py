import json
import logging
import os
from typing import Any

from langchain_core.messages import BaseMessage
from langchain_core.tools import BaseTool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent
from patient_agent_bench.assistant_agent.base import BaseAssistantAgent
from patient_agent_bench.config import ModelConfig

from backend.prompts import INTAKE_SYSTEM_PROMPT

logger = logging.getLogger(__name__)

class AsyncAssistantAgent(BaseAssistantAgent):
    """
    Asynchronous Assistant Agent that inherits from PAB's BaseAssistantAgent.
    Uses LangGraph's async streaming for FastAPI integration and includes
    a passive summarizer node for clinical memory.
    """

    NAME = "async_assistant"

    def __init__(
        self,
        model_config: ModelConfig,
        current_datetime: str,
        tools: list[BaseTool] | None = None,
        prompt_name: str | None = None,
        system_prompt: str | None = None,
        role_arn: str | None = None,
    ) -> None:
        """Initialize the async assistant agent."""
        if not model_config.model_id:
            raise ValueError("model_config.model_id is required")
        if not current_datetime:
            raise ValueError("current_datetime is required")

        self.model_config = model_config
        self.current_datetime = current_datetime
        self.tools = tools or []
        self.system_prompt_template = system_prompt or INTAKE_SYSTEM_PROMPT

        # We assume Ollama backend for this specific Async Agent
        base_url = os.getenv("OLLAMA_API_URL", "http://localhost:11434")
        api_key = os.getenv("OLLAMA_API_KEY", "ollama")
        if not base_url.endswith("/v1"):
             base_url = f"{base_url.rstrip('/')}/v1"

        self.llm = ChatOpenAI(
            model=model_config.model_id,
            base_url=base_url,
            api_key=api_key,
            max_tokens=2048,
            temperature=model_config.temperature,
        )

    def invoke(self, messages: list[BaseMessage], user_profile: str) -> dict[str, Any]:
        """Synchronous invoke to satisfy BaseAssistantAgent contract (not used in FastAPI)."""
        raise NotImplementedError("Use astream for this agent.")
        
    def get_tools(self) -> list[BaseTool]:
        """Get the list of tools bound to this agent."""
        return self.tools
        
    def create_agent(self, user_profile: str, clinical_memory: dict, available_slots: list) -> Any:
        """Creates the LangGraph agent with formatted prompt."""
        formatted_prompt = self.system_prompt_template.format(
            user_profile=user_profile,
            current_datetime=self.current_datetime,
            clinical_memory=json.dumps(clinical_memory, indent=2),
            available_slots=json.dumps(available_slots, indent=2) if available_slots else "[]"
        )
        return create_react_agent(
            model=self.llm,
            tools=self.tools,
            prompt=formatted_prompt
        )

    async def astream(self, agent, messages: list):
        """Async stream from the agent using LangGraph events."""
        async for chunk in agent.astream({"messages": messages}):
            yield chunk

    async def summarize_memory(self, current_memory: dict, new_messages: list) -> dict:
        """Updates the patient's ongoing clinical history based on the latest messages."""
        prompt = f"""You are a clinical memory summarizer.
Current memory:
{json.dumps(current_memory, indent=2)}

New messages:
{new_messages}

Update the current memory with any new clinical facts, symptoms, or context provided in the new messages. 
Return ONLY a valid JSON object representing the updated memory dictionary. Do not output anything else.
"""
        try:
            response = await self.llm.ainvoke(prompt)
            content = response.content
            start_idx = content.find('{')
            end_idx = content.rfind('}')
            if start_idx != -1 and end_idx != -1:
                return json.loads(content[start_idx:end_idx+1])
            return current_memory
        except Exception as e:
            logger.error(f"Summarizer error: {e}")
            return current_memory
