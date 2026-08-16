from pydantic import BaseModel, ConfigDict


class StrictBaseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

class SessionCreateRequest(StrictBaseModel):
    session_id: str

class SessionCreateResponse(StrictBaseModel):
    session_id: str
    patient_name: str
    condition_hint: str

class ChatMessage(StrictBaseModel):
    role: str
    content: str

class ChatRequest(StrictBaseModel):
    session_id: str
    message: str

class RegistrationRequest(StrictBaseModel):
    session_id: str
    first_name: str
    last_name: str
    dob: str
    gender: str
    phone: str
    email: str
    medications: str
    address_line1: str
    address_line2: str | None = None
    city: str
    state: str
    pincode: str
    emergency_contact_name: str
    emergency_contact_phone: str
    emergency_contact_relation: str

class PatientSummary(StrictBaseModel):
    chief_complaint: str
    symptoms: list[str]
    summary: str
    risk_level: str
    recommendation: str
    requires_human: bool
    missing_information: list[str]

class ChatResponse(StrictBaseModel):
    session_id: str
    reply: str
    finished: bool = False
    emergency: bool = False
    summary: PatientSummary | None = None
