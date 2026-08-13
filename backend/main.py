import logging

from dotenv import load_dotenv

load_dotenv()
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend import db
from backend.orchestrator import chat_stream
from backend.schemas import (
    ChatRequest,
    RegistrationRequest,
    SessionCreateRequest,
    SessionCreateResponse,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="AI-Powered Patient Intake Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup_event():
    logger.info("Initializing Database...")
    await db.init_db()

@app.on_event("shutdown")
async def shutdown_event():
    logger.info("Closing Database...")
    await db.close_db()

@app.get("/api/health")
async def health_check():
    return {"status": "healthy"}

@app.post("/api/register")
async def register_patient(req: RegistrationRequest):
    patient_id = await db.register_new_patient(
        req.first_name, req.last_name, req.dob, req.gender, req.phone, req.email, req.medications,
        req.address_line1, req.address_line2, req.city, req.state, req.pincode,
        req.emergency_contact_name, req.emergency_contact_phone, req.emergency_contact_relation
    )
    if not patient_id:
        raise HTTPException(status_code=500, detail="Registration failed")
        
    session = await db.get_session(req.session_id)
    if session:
        await db.link_session_to_patient(req.session_id, patient_id)
        from backend.sandbox import PersistentHealthcareSandbox
        sandbox = await PersistentHealthcareSandbox.load_or_create(req.session_id)
        patient_profile = await db.find_patient_by_id(patient_id)
        sandbox.patient_id = patient_id
        sandbox.patient_profile = patient_profile
        await sandbox.persist_state()
        
    return {"status": "success", "patient_id": patient_id}

@app.post("/api/session", response_model=SessionCreateResponse)
async def create_session(request: SessionCreateRequest):
    """Initialize a new session with frontend-provided session_id."""
    # We will pick a random patient from the database for the demo scenario
    if not db.pool:
        raise HTTPException(status_code=500, detail="Database not initialized")
        
    existing_session = await db.get_session(request.session_id)
    if existing_session:
        patient_id = existing_session.get('patient_id')
        if patient_id:
            patient = await db.find_patient_by_id(patient_id)
            if patient:
                name = f"{patient['first_name']} {patient['last_name']}"
                conditions = patient.get('chronic_conditions', '[]')
                return SessionCreateResponse(
                    session_id=request.session_id,
                    patient_name=name,
                    condition_hint=f"Known conditions: {conditions}"
                )
        return SessionCreateResponse(
            session_id=request.session_id,
            patient_name="Anonymous",
            condition_hint="Please provide Name and DOB to lookup history."
        )
        
    scenario_metadata = {
        "task_type": "anonymous_intake_interview"
    }
    
    await db.create_session(request.session_id, None, scenario_metadata)
    
    return SessionCreateResponse(
        session_id=request.session_id,
        patient_name="Anonymous",
        condition_hint="Please provide Name and DOB to lookup history."
    )

@app.post("/api/chat")
async def chat_endpoint(request: ChatRequest):
    """Process a message within an existing session using SSE."""
    return StreamingResponse(
        chat_stream(request.session_id, request.message), 
        media_type="text/event-stream"
    )

@app.get("/api/session/{session_id}")
async def get_session(session_id: str):
    """Get session state."""
    session = await db.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session
