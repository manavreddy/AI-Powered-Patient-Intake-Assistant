import json

import asyncpg
from langchain_core.tools import tool

from backend import db
from backend.sandbox import PersistentHealthcareSandbox


def create_intake_tools(sandbox: PersistentHealthcareSandbox, conn: asyncpg.Connection) -> list:
    """Create tools bound to the session's sandbox and database connection."""
    
    @tool
    async def lookup_and_link_patient(patient_id: str = None, first_name: str = None, last_name: str = None, dob: str = None) -> str:
        """Look up a patient record by patient_id OR (first_name, last_name, dob) and link them to the active session."""
        patient = None
        if patient_id:
            patient = await db.find_patient_by_id(conn, patient_id)
        elif first_name and last_name and dob:
            patient = await db.find_patient_by_name_dob(conn, first_name, last_name, dob)
            
        if not patient:
            return "No patient record found matching those details. You should use the trigger_registration_form tool to let them register."
        
        sandbox.patient_id = patient['id']
        sandbox.patient_profile = patient
        await db.link_session_to_patient(conn, sandbox.session_id, patient['id'])
        return f"Successfully found and linked patient record for {patient['first_name']} {patient['last_name']}."

    @tool
    def trigger_registration_form() -> str:
        """Trigger the UI form to let a new patient register. Use this ONLY after lookup_and_link_patient fails to find a record."""
        return "Registration form triggered. Please wait for the patient to complete the form."

    @tool
    async def get_patient_profile() -> str:
        """Retrieve the patient's profile information."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session. Please use lookup_and_link_patient first."
        return json.dumps(sandbox.get_profile(), indent=2, default=str)
    
    @tool
    async def list_medications(status: str = "active") -> str:
        """List patient medications, optionally filtered by status."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session. Please use lookup_and_link_patient first."
        meds = await db.get_patient_medications(conn, sandbox.patient_id)
        if status:
            meds = [m for m in meds if m['status'].lower() == status.lower()]
        return json.dumps(meds, indent=2, default=str)
    
    @tool
    async def list_doctors(specialty: str = None) -> str:
        """List available doctors, optionally filtered by specialty."""
        doctors = await db.list_doctors(conn, specialty)
        if not doctors:
            return "No doctors found."
        return json.dumps(doctors, indent=2, default=str)

    @tool
    async def get_available_dates(doctor_id: str) -> str:
        """Get available dates for a specific doctor. Returns a list of dates."""
        dates = await db.get_available_dates(conn, doctor_id)
        if not dates:
            return "No available dates found for this doctor."
        return json.dumps(dates, indent=2, default=str)

    @tool
    async def get_available_time_slots(doctor_id: str, date: str) -> str:
        """Get specific available time slots for a doctor on a given date (YYYY-MM-DD)."""
        slots = await db.get_available_time_slots(conn, doctor_id, date)
        if not slots:
            return "No available time slots found for this date."
        
        sandbox.available_slots = slots
        await sandbox.persist_state()
        
        return json.dumps(slots, indent=2, default=str)
    
    @tool
    async def book_appointment(slot_id: str, reason: str = None) -> str:
        """Book an appointment slot for the patient."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session. Please use lookup_and_link_patient first."
        success = await db.book_appointment(conn, slot_id)
        if success:
            booking = {"slot_id": slot_id, "reason": reason}
            sandbox.booked_appointments.append(booking)
            return f"Successfully booked appointment slot {slot_id}."
        return "Failed to book appointment. Slot may be unavailable or invalid."
        
    @tool
    async def update_insurance(provider: str, policy_number: str) -> str:
        """Update the patient's insurance provider and plan/policy number."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session. Please use lookup_and_link_patient first."
        success = await db.update_patient_insurance(conn, sandbox.patient_id, provider, policy_number)
        if success:
            if sandbox.patient_profile:
                sandbox.patient_profile['insurance_provider'] = provider
                sandbox.patient_profile['insurance_plan'] = policy_number
            return f"Successfully updated insurance to {provider} ({policy_number})."
        return "Failed to update insurance."

    @tool
    async def update_pharmacy(pharmacy_name: str) -> str:
        """Update the patient's preferred pharmacy."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session. Please use lookup_and_link_patient first."
        success = await db.update_patient_pharmacy(conn, sandbox.patient_id, pharmacy_name)
        if success:
            if sandbox.patient_profile:
                sandbox.patient_profile['preferred_pharmacy'] = pharmacy_name
            return f"Successfully updated preferred pharmacy to {pharmacy_name}."
        return "Failed to update pharmacy."

    @tool
    async def update_contact_info(phone: str, email: str) -> str:
        """Update the patient's contact information (phone and email)."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session. Please use lookup_and_link_patient first."
        success = await db.update_patient_contact(conn, sandbox.patient_id, phone, email)
        if success:
            if sandbox.patient_profile:
                sandbox.patient_profile['phone'] = phone
                sandbox.patient_profile['email'] = email
            return "Successfully updated contact information."
        return "Failed to update contact information."

    @tool
    async def cancel_appointment(slot_id: str) -> str:
        """Cancel an existing appointment slot for the patient."""
        success = await db.cancel_appointment(conn, slot_id)
        if success:
            return "Successfully cancelled the appointment."
        return "Failed to cancel appointment. Slot may not exist or is already available."

    @tool
    async def request_refill(medication_id: str) -> str:
        """Request a refill for an existing prescription. Use list_medications to find the medication_id."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session."
        success = await db.request_refill(conn, medication_id)
        if success:
            return "Successfully requested refill. It will be sent to your preferred pharmacy."
        return "Failed to request refill. Ensure you have refills remaining."

    @tool
    async def request_new_prescription(medication_name: str, reason: str) -> str:
        """Request a new prescription (requires provider review)."""
        if not sandbox.patient_id:
            return "Error: No patient is linked to this session."
        profile = sandbox.patient_profile if sandbox.patient_profile else {}
        pharmacy = profile.get("preferred_pharmacy")
        if not pharmacy:
            return "Error: No pharmacy configured. Use update_pharmacy to set one first."
        
        med_id = await db.request_new_prescription(conn, sandbox.patient_id, medication_name, reason, pharmacy)
        if med_id:
            return f"Successfully requested new prescription for {medication_name}. It will be reviewed by a provider in 1-2 days."
        return "Failed to request new prescription."

    return [lookup_and_link_patient, trigger_registration_form, get_patient_profile, list_medications, list_doctors, get_available_dates, get_available_time_slots, book_appointment, cancel_appointment, request_refill, request_new_prescription, update_insurance, update_pharmacy, update_contact_info]
