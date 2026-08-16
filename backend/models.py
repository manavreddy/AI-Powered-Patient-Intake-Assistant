from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON
from sqlmodel import Column, Field, SQLModel


class Hospital(SQLModel, table=True):
    __tablename__ = "hospitals"
    id: str = Field(primary_key=True)
    name: str | None = None
    address: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    phone: str | None = None
    hours: str | None = None
    type: str | None = None

class Doctor(SQLModel, table=True):
    __tablename__ = "doctors"
    id: str = Field(primary_key=True)
    name: str | None = None
    specialty: str | None = None
    credentials: str | None = None
    hospital_id: str | None = Field(default=None, foreign_key="hospitals.id")
    languages: str | None = None

class Patient(SQLModel, table=True):
    __tablename__ = "patients"
    id: str = Field(primary_key=True)
    first_name: str | None = None
    last_name: str | None = None
    dob: str | None = None
    gender: str | None = None
    phone: str | None = None
    email: str | None = None
    address_line1: str | None = None
    address_line2: str | None = None
    city: str | None = None
    state: str | None = None
    pincode: str | None = None
    blood_group: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    emergency_contact_relation: str | None = None
    insurance_provider: str | None = None
    insurance_plan: str | None = None
    allergies: str | None = None
    chronic_conditions: str | None = None
    medical_history_notes: str | None = None
    preferred_pharmacy: str | None = None
    created_at: datetime | None = Field(default_factory=datetime.utcnow)

class PatientMedication(SQLModel, table=True):
    __tablename__ = "patient_medications"
    id: str = Field(primary_key=True)
    patient_id: str | None = Field(default=None, foreign_key="patients.id")
    name: str | None = None
    dosage: str | None = None
    frequency: str | None = None
    status: str | None = None
    prescribed_date: str | None = None
    pharmacy: str | None = None
    refills_remaining: int | None = None
    last_filled: str | None = None
    reason: str | None = None

class AppointmentSlot(SQLModel, table=True):
    __tablename__ = "appointment_slots"
    id: str = Field(primary_key=True)
    doctor_id: str | None = Field(default=None, foreign_key="doctors.id")
    hospital_id: str | None = Field(default=None, foreign_key="hospitals.id")
    date: date | None = None
    time: str | None = None
    duration_minutes: int | None = None
    available: bool | None = None
    appointment_type: str | None = None

class Session(SQLModel, table=True):
    __tablename__ = "sessions"
    session_id: str = Field(primary_key=True)
    patient_id: str | None = Field(default=None, foreign_key="patients.id")
    scenario_metadata: Any | None = Field(default=None, sa_column=Column(JSON))
    finished: bool | None = Field(default=False)
    emergency: bool | None = Field(default=False)
    summary: Any | None = Field(default=None, sa_column=Column(JSON))
    sandbox_state: Any | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime | None = Field(default_factory=datetime.utcnow)
    updated_at: datetime | None = Field(default_factory=datetime.utcnow)

class SessionMessage(SQLModel, table=True):
    __tablename__ = "session_messages"
    id: int | None = Field(default=None, primary_key=True)
    session_id: str | None = Field(default=None, foreign_key="sessions.session_id")
    role: str | None = None
    content: str | None = None
    tool_calls: Any | None = Field(default=None, sa_column=Column(JSON))
    created_at: datetime | None = Field(default_factory=datetime.utcnow)
