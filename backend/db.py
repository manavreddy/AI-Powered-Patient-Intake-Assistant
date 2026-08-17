import json
import logging
import os
from datetime import date, datetime, timedelta
import asyncio
import asyncpg
import uuid

from sqlalchemy.ext.asyncio import create_async_engine
from sqlmodel import SQLModel
from pathlib import Path
from backend.schemas import RegistrationRequest

logger = logging.getLogger(__name__)

pool: asyncpg.Pool | None = None

def _serialize(obj):
    """JSON serializer that handles datetime, date, and other non-standard types."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return str(obj)

def _row_to_dict(row) -> dict:
    """Convert an asyncpg Record to a plain dict with all values JSON-safe."""
    d = dict(row)
    for k, v in d.items():
        if isinstance(v, (datetime, date)):
            d[k] = v.isoformat()
    return d

async def init_db():
    global pool
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        logger.warning("DATABASE_URL not set, skipping DB init (useful for mock testing)")
        return

    max_retries = 5
    for attempt in range(max_retries):
        try:
            pool = await asyncpg.create_pool(dsn=db_url)
            break
        except Exception as e:
            if attempt == max_retries - 1:
                logger.error(f"Failed to connect to database after {max_retries} attempts. Error: {e}")
                raise e
            logger.warning(f"Database connection failed (attempt {attempt+1}/{max_retries}), retrying in {2 ** attempt} seconds...")
            await asyncio.sleep(2 ** attempt)
    
    async with pool.acquire() as conn:

        
        sa_url = db_url.replace("postgresql://", "postgresql+asyncpg://")
        engine = create_async_engine(sa_url)
        
        async with engine.begin() as sa_conn:
            await sa_conn.run_sync(SQLModel.metadata.create_all)

        count = await conn.fetchval('SELECT COUNT(*) FROM hospitals')
        if count == 0:
            await load_static_data(conn)

async def load_static_data(conn: asyncpg.Connection):
    
    data_path = Path(__file__).parent / 'static_data.json'
    if not data_path.exists():
        logger.warning(f"Static data file not found at {data_path}")
        return
        
    with open(data_path, 'r') as f:
        data = json.load(f)
        
    for h in data.get('hospitals', []):
        await conn.execute('''
            INSERT INTO hospitals (id, name, address, city, state, pincode, phone, hours, type)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
        ''', h['id'], h['name'], h['address'], h['city'], h['state'], h['pincode'], h['phone'], h['hours'], h['type'])
        
    for d in data.get('doctors', []):
        await conn.execute('''
            INSERT INTO doctors (id, name, specialty, credentials, hospital_id, languages)
            VALUES ($1, $2, $3, $4, $5, $6)
        ''', d['id'], d['name'], d['specialty'], d['credentials'], d['hospital_id'], d['languages'])
        
    for p in data.get('patients', []):
        await conn.execute('''
            INSERT INTO patients (id, first_name, last_name, dob, gender, phone, email, address_line1, address_line2, city, state, pincode, blood_group, emergency_contact_name, emergency_contact_phone, emergency_contact_relation, insurance_provider, insurance_plan, allergies, chronic_conditions, medical_history_notes)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16, $17, $18, $19, $20, $21)
        ''', p['id'], p['first_name'], p['last_name'], p['dob'], p['gender'], p['phone'], p['email'], p.get('address_line1'), p.get('address_line2'), p.get('city'), p.get('state'), p.get('pincode'), p.get('blood_group'), p.get('emergency_contact_name'), p.get('emergency_contact_phone'), p.get('emergency_contact_relation'), p.get('insurance_provider'), p.get('insurance_plan'), p.get('allergies'), p.get('chronic_conditions'), p.get('medical_history_notes'))
        
    for m in data.get('patient_medications', []):
        await conn.execute('''
            INSERT INTO patient_medications (id, patient_id, name, dosage, frequency, status, prescribed_date, pharmacy, refills_remaining, last_filled, reason)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
        ''', m['id'], m['patient_id'], m['name'], m['dosage'], m['frequency'], m['status'], m['prescribed_date'], m.get('pharmacy'), m.get('refills_remaining'), m.get('last_filled'), m.get('reason'))

    today = date.today()
    times = ["09:00", "09:30", "10:00", "10:30", "11:00", "14:00", "14:30", "15:00"]
    slot_id_counter = 1
    
    for d in data.get('doctors', []):
        for day_offset in range(14):
            slot_date = today + timedelta(days=day_offset)
            if slot_date.weekday() >= 5:
                continue
            for t in times:
                await conn.execute('''
                    INSERT INTO appointment_slots (id, doctor_id, hospital_id, date, time, duration_minutes, available, appointment_type)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                ''', f"slot_{slot_id_counter:04d}", d['id'], d['hospital_id'], slot_date, t, 30, True, "in_person")
                slot_id_counter += 1

async def close_db():
    global pool
    if pool:
        await pool.close()

async def create_session(conn: asyncpg.Connection, session_id: str, patient_id: str | None, scenario_metadata: dict):
    await conn.execute('''
            INSERT INTO sessions (session_id, patient_id, scenario_metadata, sandbox_state)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (session_id) DO NOTHING
        ''', session_id, patient_id, json.dumps(scenario_metadata, default=_serialize), json.dumps({}))

async def link_session_to_patient(conn: asyncpg.Connection, session_id: str, patient_id: str):
    await conn.execute('''
            UPDATE sessions 
            SET patient_id = $1 
            WHERE session_id = $2
        ''', patient_id, session_id)

async def find_patient_by_id(conn: asyncpg.Connection, patient_id: str) -> dict | None:
    row = await conn.fetchrow('SELECT * FROM patients WHERE LOWER(id) = LOWER($1)', patient_id.strip())
    return dict(row) if row else None

async def find_patient_by_name_dob(conn: asyncpg.Connection, first_name: str, last_name: str, dob: str) -> dict | None:
    row = await conn.fetchrow('''
        SELECT * FROM patients 
        WHERE LOWER(first_name) = LOWER($1) 
          AND LOWER(last_name) = LOWER($2) 
          AND dob = $3
    ''', first_name.strip(), last_name.strip(), dob.strip())
    return dict(row) if row else None

async def register_new_patient(conn: asyncpg.Connection, req: RegistrationRequest) -> str:
    patient_id = f"pat{datetime.now().strftime('%Y%m%d%H%M%S')}"
    await conn.execute('''
        INSERT INTO patients (id, first_name, last_name, dob, gender, phone, email, medical_history_notes, address_line1, address_line2, city, state, pincode, emergency_contact_name, emergency_contact_phone, emergency_contact_relation)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16)
    ''', patient_id, req.first_name.strip(), req.last_name.strip(), req.dob.strip(), req.gender.strip(), req.phone.strip(), req.email.strip(), req.medications.strip(), req.address_line1.strip(), req.address_line2.strip() if req.address_line2 else None, req.city.strip(), req.state.strip(), req.pincode.strip(), req.emergency_contact_name.strip(), req.emergency_contact_phone.strip(), req.emergency_contact_relation.strip())
    return patient_id

async def get_session(conn: asyncpg.Connection, session_id: str) -> dict | None:
    row = await conn.fetchrow('SELECT * FROM sessions WHERE session_id = $1', session_id)
    if row:
        return _row_to_dict(row)
    return None

async def update_session(conn: asyncpg.Connection, session_id: str, finished: bool, emergency: bool, summary: dict | None):
    await conn.execute('''
            UPDATE sessions 
            SET finished = $1, emergency = $2, summary = $3, updated_at = NOW()
            WHERE session_id = $4
        ''', finished, emergency, 
            json.dumps(summary, default=_serialize) if summary else None, 
            session_id)

async def update_session_sandbox(conn: asyncpg.Connection, session_id: str, sandbox_state: dict):
    await conn.execute('''
            UPDATE sessions 
            SET sandbox_state = $1, updated_at = NOW()
            WHERE session_id = $2
        ''', json.dumps(sandbox_state, default=_serialize), session_id)

async def add_message(conn: asyncpg.Connection, session_id: str, role: str, content: str, tool_calls: list | None = None):
    await conn.execute('''
            INSERT INTO session_messages (session_id, role, content, tool_calls)
            VALUES ($1, $2, $3, $4)
        ''', session_id, role, content, json.dumps(tool_calls, default=_serialize) if tool_calls else None)

async def get_messages(conn: asyncpg.Connection, session_id: str) -> list[dict]:
    rows = await conn.fetch('SELECT * FROM session_messages WHERE session_id = $1 ORDER BY id ASC', session_id)
    return [_row_to_dict(r) for r in rows]

async def get_patient_profile(conn: asyncpg.Connection, patient_id: str) -> dict | None:
    row = await conn.fetchrow('SELECT * FROM patients WHERE id = $1', patient_id)
    return _row_to_dict(row) if row else None
        
async def get_patient_medications(conn: asyncpg.Connection, patient_id: str) -> list[dict]:
    rows = await conn.fetch('SELECT * FROM patient_medications WHERE patient_id = $1', patient_id)
    return [_row_to_dict(r) for r in rows]

async def list_doctors(conn: asyncpg.Connection, specialty: str | None = None) -> list[dict]:
    query = 'SELECT * FROM doctors'
    args = []
    if specialty:
        query += ' WHERE LOWER(specialty) LIKE $1'
        args.append(f"%{specialty.lower()}%")
    rows = await conn.fetch(query, *args)
    return [dict(r) for r in rows]

async def get_available_dates(conn: asyncpg.Connection, doctor_id: str) -> list[str]:
    rows = await conn.fetch('''
        SELECT DISTINCT date 
        FROM appointment_slots 
        WHERE doctor_id = $1 AND available = TRUE 
        ORDER BY date
    ''', doctor_id)
    return [r['date'].strftime('%Y-%m-%d (%A)') if hasattr(r['date'], 'strftime') else str(r['date']) for r in rows]

async def get_available_time_slots(conn: asyncpg.Connection, doctor_id: str, date_str: str) -> list[dict]:
    try:
        clean_date = date_str.split(' ')[0]
        dt = datetime.strptime(clean_date, "%Y-%m-%d").date()
    except ValueError:
        return []
        
    rows = await conn.fetch('''
        SELECT id, time, duration_minutes, appointment_type 
        FROM appointment_slots 
        WHERE doctor_id = $1 AND date = $2 AND available = TRUE 
        ORDER BY time
    ''', doctor_id, dt)
    return [dict(r) for r in rows]

async def book_appointment(conn: asyncpg.Connection, slot_id: str) -> bool:
    result = await conn.execute('''
        UPDATE appointment_slots
        SET available = FALSE
        WHERE id = $1 AND available = TRUE
    ''', slot_id)
    return result == "UPDATE 1"

async def cancel_appointment(conn: asyncpg.Connection, slot_id: str) -> bool:
    result = await conn.execute('''
        UPDATE appointment_slots
        SET available = TRUE
        WHERE id = $1 AND available = FALSE
    ''', slot_id)
    return result == "UPDATE 1"

async def request_refill(conn: asyncpg.Connection, medication_id: str) -> bool:
    result = await conn.execute('''
        UPDATE patient_medications
        SET refills_remaining = refills_remaining - 1,
            last_filled = NOW()::text
        WHERE id = $1 AND refills_remaining > 0
    ''', medication_id)
    return result == "UPDATE 1"

async def request_new_prescription(conn: asyncpg.Connection, patient_id: str, name: str, reason: str, pharmacy: str) -> str:
    med_id = f"med_{uuid.uuid4().hex[:8]}"
    await conn.execute('''
        INSERT INTO patient_medications (id, patient_id, name, dosage, frequency, status, prescribed_date, pharmacy, refills_remaining, reason)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
    ''', med_id, patient_id, name, "TBD", "TBD", "UNDER_RENEWAL", date.today().isoformat(), pharmacy, 0, reason)
    return med_id

async def update_patient_insurance(conn: asyncpg.Connection, patient_id: str, provider: str, plan: str) -> bool:
    result = await conn.execute('''
        UPDATE patients
        SET insurance_provider = $1, insurance_plan = $2
        WHERE id = $3
    ''', provider, plan, patient_id)
    return result == "UPDATE 1"

async def update_patient_pharmacy(conn: asyncpg.Connection, patient_id: str, pharmacy: str) -> bool:
    result = await conn.execute('''
        UPDATE patients
        SET preferred_pharmacy = $1
        WHERE id = $2
    ''', pharmacy, patient_id)
    return result == "UPDATE 1"

async def update_patient_contact(conn: asyncpg.Connection, patient_id: str, phone: str, email: str) -> bool:
    result = await conn.execute('''
        UPDATE patients
        SET phone = $1, email = $2
        WHERE id = $3
    ''', phone, email, patient_id)
    return result == "UPDATE 1"
