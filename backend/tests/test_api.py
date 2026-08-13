import uuid

import pytest
from httpx import ASGITransport, AsyncClient

from backend import db
from backend.main import app

# Use pytest-asyncio to handle async tests
pytestmark = pytest.mark.asyncio

@pytest.fixture(autouse=True)
async def setup_db():
    # Initialize DB before each test
    await db.init_db()
    yield
    # Close DB after each test
    await db.close_db()

@pytest.fixture
async def async_client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client

async def test_health_check(async_client):
    response = await async_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}

async def test_create_session(async_client):
    session_id = str(uuid.uuid4())
    response = await async_client.post("/api/session", json={"session_id": session_id})
    
    assert response.status_code == 200
    data = response.json()
    assert data["session_id"] == session_id
    assert data["patient_name"] == "Anonymous"
    assert "Please provide Name and DOB" in data["condition_hint"]
    
    # Verify it was actually created in the DB
    session = await db.get_session(session_id)
    assert session is not None
    assert session["session_id"] == session_id
    assert session["patient_id"] is None

async def test_register_patient(async_client):
    session_id = str(uuid.uuid4())
    # Create the session first
    await async_client.post("/api/session", json={"session_id": session_id})
    
    # Submit registration form
    registration_data = {
        "session_id": session_id,
        "first_name": "Test",
        "last_name": "User",
        "dob": "1990-01-01",
        "gender": "female",
        "phone": "+1 555-1234",
        "email": "test@example.com",
        "medications": "None",
        "address_line1": "123 Test St",
        "address_line2": "",
        "city": "Testville",
        "state": "TS",
        "pincode": "12345",
        "emergency_contact_name": "Emergency Test",
        "emergency_contact_phone": "+1 555-9876",
        "emergency_contact_relation": "Friend"
    }
    
    response = await async_client.post("/api/register", json=registration_data)
    assert response.status_code == 200
    
    data = response.json()
    assert data["status"] == "success"
    patient_id = data["patient_id"]
    assert patient_id.startswith("P")
    
    # Verify patient was created in DB
    patient = await db.find_patient_by_id(patient_id)
    assert patient is not None
    assert patient["first_name"] == "Test"
    
    # Verify session was linked
    session = await db.get_session(session_id)
    assert session["patient_id"] == patient_id
