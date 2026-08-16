import logging

from dotenv import load_dotenv

load_dotenv()

from contextlib import asynccontextmanager

import asyncpg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from backend import db
from backend.orchestrator import chat_stream
from backend.schemas import (
    ChatRequest,
    RegistrationRequest,
    SessionCreateRequest,
    SessionCreateResponse,
)
from backend.services import (
    PatientService,
    SessionService,
    get_db_connection,
    get_patient_service,
    get_session_service,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing Database...")
    await db.init_db()
    yield
    logger.info("Closing Database...")
    await db.close_db()

app = FastAPI(title="AI-Powered Patient Intake Assistant", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(Exception)
async def global_exception_handler(exc: Exception):
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please try again later."},
    )

@app.get("/api/health")
async def health_check():
    return {"status": "healthy"}

@app.post("/api/register")
async def register_patient(
    req: RegistrationRequest,
    service: PatientService = Depends(get_patient_service)
):
    patient_id = await service.register_patient(req)
    return {"status": "success", "patient_id": patient_id}

@app.post("/api/session", response_model=SessionCreateResponse)
async def create_session(
    request: SessionCreateRequest,
    service: SessionService = Depends(get_session_service)
):
    return await service.create_session(request)

@app.post("/api/chat")
async def chat_endpoint(request: ChatRequest, conn: asyncpg.Connection = Depends(get_db_connection)):
    """Process a message within an existing session using SSE."""
    return StreamingResponse(
        chat_stream(conn, request.session_id, request.message), 
        media_type="text/event-stream"
    )

@app.get("/api/session/{session_id}")
async def get_session(session_id: str, conn: asyncpg.Connection = Depends(get_db_connection)):
    """Get session state."""
    session = await db.get_session(conn, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session
