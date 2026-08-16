import json

from patient_agent_bench.sandbox.sandbox import HealthcareSandbox

from backend import db


class PersistentHealthcareSandbox(HealthcareSandbox):
    """
    Extends PatientAgentBench's HealthcareSandbox to persist state to PostgreSQL.
    Bridges PAB's in-memory requirements with production database needs.
    """
    def __init__(self, session_id: str):
        super().__init__()
        self.session_id = session_id
        self.clinical_memory = {}
        self.patient_id = None
        self.available_slots = []

    async def persist_state(self, conn):
        """Save the sandbox state back to the database."""
        state_dict = {
            "patient_id": self.patient_id,
            "booked_appointments": [app.to_dict() for app in self.booked_appointments.values()],
            "patient_profile": self.patient_profile if isinstance(self.patient_profile, dict) else (self.patient_profile.to_dict() if hasattr(self.patient_profile, "to_dict") else None),
            "clinical_memory": self.clinical_memory,
            "available_slots": self.available_slots,
        }
        await db.update_session_sandbox(conn, self.session_id, state_dict)

    @classmethod
    async def load_or_create(cls, conn, session_id: str) -> "PersistentHealthcareSandbox":
        """Load state from DB or create fresh."""
        session = await db.get_session(conn, session_id)
        sandbox = cls(session_id)
        
        if not session:
            return sandbox
            
        state_str = session.get("sandbox_state")
        if not state_str:
            return sandbox
            
        state_dict = json.loads(state_str) if isinstance(state_str, str) else state_str
        
        # Hydrate sandbox
        sandbox.patient_id = state_dict.get("patient_id")
        sandbox.clinical_memory = state_dict.get("clinical_memory", {})
        sandbox.available_slots = state_dict.get("available_slots", [])
        
        return sandbox
