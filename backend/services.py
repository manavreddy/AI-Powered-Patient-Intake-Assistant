import asyncpg
from fastapi import Depends, HTTPException

from backend import db
from backend.schemas import (
    RegistrationRequest,
    SessionCreateRequest,
    SessionCreateResponse,
)


async def get_db_connection():
    """Dependency provider for a database connection."""
    if not db.pool:
        raise HTTPException(status_code=500, detail="Database pool not initialized")
    async with db.pool.acquire() as conn:
        yield conn

def get_patient_service(conn: asyncpg.Connection = Depends(get_db_connection)):
    """Dependency provider for PatientService."""
    return PatientService(conn)

def get_session_service(conn: asyncpg.Connection = Depends(get_db_connection)):
    """Dependency provider for SessionService."""
    return SessionService(conn)

class PatientService:
    def __init__(self, conn: asyncpg.Connection):
        self.conn = conn

    async def register_patient(self, req: RegistrationRequest) -> str:
        """Register a new patient and link to the current session."""
        patient_id = await db.register_new_patient(self.conn, req)
        if not patient_id:
            raise HTTPException(status_code=500, detail="Registration failed")
            
        session = await db.get_session(self.conn, req.session_id)
        if session:
            await db.link_session_to_patient(self.conn, req.session_id, patient_id)
            from backend.sandbox import PersistentHealthcareSandbox
            sandbox = await PersistentHealthcareSandbox.load_or_create(self.conn, req.session_id)
            patient_profile = await db.find_patient_by_id(self.conn, patient_id)
            sandbox.patient_id = patient_id
            sandbox.patient_profile = patient_profile
            await sandbox.persist_state(self.conn)
            
        return patient_id


class SessionService:
    def __init__(self, conn: asyncpg.Connection):
        self.conn = conn

    async def create_session(self, request: SessionCreateRequest) -> SessionCreateResponse:
        """Initialize a new session with frontend-provided session_id."""
        existing_session = await db.get_session(self.conn, request.session_id)
        if existing_session:
            patient_id = existing_session.get('patient_id')
            if patient_id:
                patient = await db.find_patient_by_id(self.conn, patient_id)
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
        
        await db.create_session(self.conn, request.session_id, None, scenario_metadata)
        
        return SessionCreateResponse(
            session_id=request.request_id if hasattr(request, 'request_id') else request.session_id,
            patient_name="Anonymous",
            condition_hint="Please provide Name and DOB to lookup history."
        )
