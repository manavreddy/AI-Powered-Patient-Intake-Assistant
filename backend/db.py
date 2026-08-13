import json
import logging
import os
from datetime import date, datetime, timedelta

import asyncpg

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

    pool = await asyncpg.create_pool(dsn=db_url)
    
    async with pool.acquire() as conn:
        # Hospitals
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS hospitals (
                id TEXT PRIMARY KEY,
                name TEXT,
                address TEXT,
                city TEXT,
                state TEXT,
                pincode TEXT,
                phone TEXT,
                hours TEXT,
                type TEXT
            )
        ''')
        
        # Doctors
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS doctors (
                id TEXT PRIMARY KEY,
                name TEXT,
                specialty TEXT,
                credentials TEXT,
                hospital_id TEXT REFERENCES hospitals(id),
                languages TEXT
            )
        ''')
        
        # Patients
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS patients (
                id TEXT PRIMARY KEY,
                first_name TEXT,
                last_name TEXT,
                dob TEXT,
                gender TEXT,
                phone TEXT,
                email TEXT,
                address_line1 TEXT,
                address_line2 TEXT,
                city TEXT,
                state TEXT,
                pincode TEXT,
                blood_group TEXT,
                emergency_contact_name TEXT,
                emergency_contact_phone TEXT,
                emergency_contact_relation TEXT,
                insurance_provider TEXT,
                insurance_plan TEXT,
                allergies TEXT,
                chronic_conditions TEXT,
                medical_history_notes TEXT,
                preferred_pharmacy TEXT,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        ''')
        
        # Add column if table already existed before this update
        try:
            await conn.execute('ALTER TABLE patients ADD COLUMN preferred_pharmacy TEXT')
        except asyncpg.exceptions.DuplicateColumnError:
            pass
        
        # Patient Medications
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS patient_medications (
                id TEXT PRIMARY KEY,
                patient_id TEXT REFERENCES patients(id),
                name TEXT,
                dosage TEXT,
                frequency TEXT,
                status TEXT,
                prescribed_date TEXT,
                pharmacy TEXT,
                refills_remaining INTEGER,
                last_filled TEXT,
                reason TEXT
            )
        ''')
        
        # Appointment Slots
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS appointment_slots (
                id TEXT PRIMARY KEY,
                doctor_id TEXT REFERENCES doctors(id),
                hospital_id TEXT REFERENCES hospitals(id),
                date DATE,
                time TEXT,
                duration_minutes INTEGER,
                available BOOLEAN,
                appointment_type TEXT
            )
        ''')
        
        # Sessions
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                patient_id TEXT REFERENCES patients(id),
                scenario_metadata JSONB,
                finished BOOLEAN DEFAULT FALSE,
                emergency BOOLEAN DEFAULT FALSE,
                summary JSONB,
                sandbox_state JSONB,
                created_at TIMESTAMPTZ DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            )
        ''')
        
        # Session Messages
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS session_messages (
                id SERIAL PRIMARY KEY,
                session_id TEXT REFERENCES sessions(session_id),
                role TEXT,
                content TEXT,
                tool_calls JSONB,
                created_at TIMESTAMPTZ DEFAULT NOW()
            )
        ''')

        # Load Static Data if DB is empty
        count = await conn.fetchval('SELECT COUNT(*) FROM hospitals')
        if count == 0:
            await load_static_data(conn)

async def load_static_data(conn: asyncpg.Connection):
    from pathlib import Path
    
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

    # Generate appointment slots for doctors
    today = date.today()
    times = ["09:00", "09:30", "10:00", "10:30", "11:00", "14:00", "14:30", "15:00"]
    slot_id_counter = 1
    
    for d in data.get('doctors', []):
        for day_offset in range(14):
            slot_date = today + timedelta(days=day_offset)
            if slot_date.weekday() >= 5: # Skip weekends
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

async def create_session(session_id: str, patient_id: str | None, scenario_metadata: dict):
    if not pool: return
    async with pool.acquire() as conn:
        await conn.execute('''
            INSERT INTO sessions (session_id, patient_id, scenario_metadata, sandbox_state)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (session_id) DO NOTHING
        ''', session_id, patient_id, json.dumps(scenario_metadata, default=_serialize), json.dumps({}))

async def link_session_to_patient(session_id: str, patient_id: str):
    if not pool: return
    async with pool.acquire() as conn:
        await conn.execute('''
            UPDATE sessions 
            SET patient_id = $1 
            WHERE session_id = $2
        ''', patient_id, session_id)

async def find_patient_by_id(patient_id: str) -> dict | None:
    if not pool: return None
    async with pool.acquire() as conn:
        row = await conn.fetchrow('SELECT * FROM patients WHERE id = $1', patient_id.strip())
        return dict(row) if row else None

async def find_patient_by_name_dob(first_name: str, last_name: str, dob: str) -> dict | None:
    if not pool: return None
    async with pool.acquire() as conn:
        row = await conn.fetchrow('''
            SELECT * FROM patients 
            WHERE LOWER(first_name) = LOWER($1) 
              AND LOWER(last_name) = LOWER($2) 
              AND dob = $3
        ''', first_name.strip(), last_name.strip(), dob.strip())
        return dict(row) if row else None

async def register_new_patient(first_name: str, last_name: str, dob: str, gender: str, phone: str, email: str, medications: str, address_line1: str, address_line2: str, city: str, state: str, pincode: str, emergency_contact_name: str, emergency_contact_phone: str, emergency_contact_relation: str) -> str:
    if not pool: return ""
    async with pool.acquire() as conn:
        patient_id = f"P{datetime.now().strftime('%Y%m%d%H%M%S')}"
        await conn.execute('''
            INSERT INTO patients (id, first_name, last_name, dob, gender, phone, email, medical_history_notes, address_line1, address_line2, city, state, pincode, emergency_contact_name, emergency_contact_phone, emergency_contact_relation)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15, $16)
        ''', patient_id, first_name.strip(), last_name.strip(), dob.strip(), gender.strip(), phone.strip(), email.strip(), medications.strip(), address_line1.strip(), address_line2.strip() if address_line2 else None, city.strip(), state.strip(), pincode.strip(), emergency_contact_name.strip(), emergency_contact_phone.strip(), emergency_contact_relation.strip())
        return patient_id

async def get_session(session_id: str) -> dict | None:
    if not pool: return None
    async with pool.acquire() as conn:
        row = await conn.fetchrow('SELECT * FROM sessions WHERE session_id = $1', session_id)
        if row:
            return _row_to_dict(row)
        return None

async def update_session(session_id: str, finished: bool, emergency: bool, summary: dict | None):
    if not pool: return
    async with pool.acquire() as conn:
        await conn.execute('''
            UPDATE sessions 
            SET finished = $1, emergency = $2, summary = $3, updated_at = NOW()
            WHERE session_id = $4
        ''', finished, emergency, 
            json.dumps(summary, default=_serialize) if summary else None, 
            session_id)

async def update_session_sandbox(session_id: str, sandbox_state: dict):
    if not pool: return
    async with pool.acquire() as conn:
        await conn.execute('''
            UPDATE sessions 
            SET sandbox_state = $1, updated_at = NOW()
            WHERE session_id = $2
        ''', json.dumps(sandbox_state, default=_serialize), session_id)

async def add_message(session_id: str, role: str, content: str, tool_calls: list | None = None):
    if not pool: return
    async with pool.acquire() as conn:
        await conn.execute('''
            INSERT INTO session_messages (session_id, role, content, tool_calls)
            VALUES ($1, $2, $3, $4)
        ''', session_id, role, content, json.dumps(tool_calls, default=_serialize) if tool_calls else None)

async def get_messages(session_id: str) -> list[dict]:
    if not pool: return []
    async with pool.acquire() as conn:
        rows = await conn.fetch('SELECT * FROM session_messages WHERE session_id = $1 ORDER BY id ASC', session_id)
        return [_row_to_dict(r) for r in rows]

async def get_patient_profile(patient_id: str) -> dict | None:
    if not pool: return None
    async with pool.acquire() as conn:
        row = await conn.fetchrow('SELECT * FROM patients WHERE id = $1', patient_id)
        return _row_to_dict(row) if row else None
        
async def get_patient_medications(patient_id: str) -> list[dict]:
    if not pool: return []
    async with pool.acquire() as conn:
        rows = await conn.fetch('SELECT * FROM patient_medications WHERE patient_id = $1', patient_id)
        return [_row_to_dict(r) for r in rows]

async def list_doctors(specialty: str | None = None) -> list[dict]:
    if not pool: return []
    async with pool.acquire() as conn:
        query = 'SELECT * FROM doctors'
        args = []
        if specialty:
            query += ' WHERE LOWER(specialty) LIKE $1'
            args.append(f"%{specialty.lower()}%")
        rows = await conn.fetch(query, *args)
        return [dict(r) for r in rows]

async def get_available_dates(doctor_id: str) -> list[str]:
    if not pool: return []
    async with pool.acquire() as conn:
        rows = await conn.fetch('''
            SELECT DISTINCT date 
            FROM appointment_slots 
            WHERE doctor_id = $1 AND available = TRUE 
            ORDER BY date
        ''', doctor_id)
        return [r['date'].strftime('%Y-%m-%d (%A)') if hasattr(r['date'], 'strftime') else str(r['date']) for r in rows]

async def get_available_time_slots(doctor_id: str, date_str: str) -> list[dict]:
    if not pool: return []
    try:
        clean_date = date_str.split(' ')[0]
        dt = datetime.strptime(clean_date, "%Y-%m-%d").date()
    except ValueError:
        return []
        
    async with pool.acquire() as conn:
        rows = await conn.fetch('''
            SELECT id, time, duration_minutes, appointment_type 
            FROM appointment_slots 
            WHERE doctor_id = $1 AND date = $2 AND available = TRUE 
            ORDER BY time
        ''', doctor_id, dt)
        return [dict(r) for r in rows]

async def book_appointment(slot_id: str) -> bool:
    if not pool: return False
    async with pool.acquire() as conn:
        result = await conn.execute('''
            UPDATE appointment_slots
            SET available = FALSE
            WHERE id = $1 AND available = TRUE
        ''', slot_id)
        return result == "UPDATE 1"

async def cancel_appointment(slot_id: str) -> bool:
    if not pool: return False
    async with pool.acquire() as conn:
        result = await conn.execute('''
            UPDATE appointment_slots
            SET available = TRUE
            WHERE id = $1 AND available = FALSE
        ''', slot_id)
        return result == "UPDATE 1"

async def request_refill(medication_id: str) -> bool:
    if not pool: return False
    async with pool.acquire() as conn:
        result = await conn.execute('''
            UPDATE patient_medications
            SET refills_remaining = refills_remaining - 1,
                last_filled = NOW()::text
            WHERE id = $1 AND refills_remaining > 0
        ''', medication_id)
        return result == "UPDATE 1"

async def request_new_prescription(patient_id: str, name: str, reason: str, pharmacy: str) -> str:
    if not pool: return None
    import uuid
    from datetime import date
    med_id = f"med_{uuid.uuid4().hex[:8]}"
    async with pool.acquire() as conn:
        await conn.execute('''
            INSERT INTO patient_medications (id, patient_id, name, dosage, frequency, status, prescribed_date, pharmacy, refills_remaining, reason)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        ''', med_id, patient_id, name, "TBD", "TBD", "UNDER_RENEWAL", date.today().isoformat(), pharmacy, 0, reason)
        return med_id

async def update_patient_insurance(patient_id: str, provider: str, plan: str) -> bool:
    if not pool: return False
    async with pool.acquire() as conn:
        result = await conn.execute('''
            UPDATE patients
            SET insurance_provider = $1, insurance_plan = $2
            WHERE id = $3
        ''', provider, plan, patient_id)
        return result == "UPDATE 1"

async def update_patient_pharmacy(patient_id: str, pharmacy: str) -> bool:
    if not pool: return False
    async with pool.acquire() as conn:
        result = await conn.execute('''
            UPDATE patients
            SET preferred_pharmacy = $1
            WHERE id = $2
        ''', pharmacy, patient_id)
        return result == "UPDATE 1"

async def update_patient_contact(patient_id: str, phone: str, email: str) -> bool:
    if not pool: return False
    async with pool.acquire() as conn:
        result = await conn.execute('''
            UPDATE patients
            SET phone = $1, email = $2
            WHERE id = $3
        ''', phone, email, patient_id)
        return result == "UPDATE 1"
