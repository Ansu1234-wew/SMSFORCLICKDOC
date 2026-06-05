import os
import time
import requests
from datetime import datetime

import firebase_admin
from firebase_admin import credentials, firestore
from dotenv import load_dotenv


# ============================================================
# CONFIG
# ============================================================
load_dotenv()

SMS_API_KEY = os.getenv("SMS_API_KEY")
SMS_BASE_URL = os.getenv("SMS_BASE_URL", "https://api.smsmobileapi.com")

# Railway trained model API URL
# Example:
# RAILWAY_MODEL_URL=https://your-clickdoc-ai.up.railway.app/predict
RAILWAY_MODEL_URL = os.getenv("RAILWAY_MODEL_URL")

FIREBASE_KEY_PATH = os.getenv(
    "FIREBASE_KEY_PATH",
    "clickdoc-7a312-firebase-adminsdk-fbsvc-248e587146.json"
)

# Numbers that should be ignored by bot
IGNORE_NUMBERS = {
    "03326873756",
    "+923326873756",
}


# ============================================================
# FIREBASE INIT
# ============================================================
if not firebase_admin._apps:
    cred = credentials.Certificate(FIREBASE_KEY_PATH)
    firebase_admin.initialize_app(cred)

db = firestore.client()


# ============================================================
# DEPARTMENT MAPPING
# ============================================================
APP_DEPARTMENTS = {
    "Cardiology",
    "Neurology",
    "Dermatology",
    "Orthopedics",
    "Pediatrics",
    "General Physician",
    "ENT",
    "Psychiatry",
}

DEPARTMENT_ALIASES = {
    # Cardiology
    "cardiology": "Cardiology",
    "cardiologist": "Cardiology",
    "heart": "Cardiology",
    "chest pain": "Cardiology",
    "bp": "Cardiology",
    "blood pressure": "Cardiology",

    # Neurology
    "neurology": "Neurology",
    "neurologist": "Neurology",
    "brain": "Neurology",
    "migraine": "Neurology",
    "headache": "Neurology",
    "dizziness": "Neurology",
    "dizzy": "Neurology",
    "seizure": "Neurology",

    # Dermatology
    "dermatology": "Dermatology",
    "dermatologist": "Dermatology",
    "skin": "Dermatology",
    "rash": "Dermatology",
    "allergy": "Dermatology",
    "itching": "Dermatology",
    "acne": "Dermatology",

    # Orthopedics
    "orthopedics": "Orthopedics",
    "orthopedic": "Orthopedics",
    "orthopaedic": "Orthopedics",
    "bone": "Orthopedics",
    "bones": "Orthopedics",
    "fracture": "Orthopedics",
    "joint": "Orthopedics",
    "back pain": "Orthopedics",
    "knee": "Orthopedics",

    # Pediatrics
    "pediatrics": "Pediatrics",
    "pediatrician": "Pediatrics",
    "child": "Pediatrics",
    "children": "Pediatrics",
    "baby": "Pediatrics",
    "kid": "Pediatrics",

    # General Physician
    "general physician": "General Physician",
    "general": "General Physician",
    "physician": "General Physician",
    "medicine": "General Physician",
    "fever": "General Physician",
    "flu": "General Physician",
    "cold": "General Physician",
    "cough": "General Physician",
    "stomach": "General Physician",
    "vomit": "General Physician",
    "vomiting": "General Physician",
    "nausea": "General Physician",
    "diabetes": "General Physician",
    "weakness": "General Physician",

    # ENT
    "ent": "ENT",
    "ear": "ENT",
    "nose": "ENT",
    "throat": "ENT",
    "sore throat": "ENT",
    "tonsils": "ENT",
    "sinus": "ENT",

    # Psychiatry
    "psychiatry": "Psychiatry",
    "psychiatrist": "Psychiatry",
    "mental": "Psychiatry",
    "stress": "Psychiatry",
    "anxiety": "Psychiatry",
    "depression": "Psychiatry",
    "sleep": "Psychiatry",
}


def normalize_department(value: str) -> str:
    if not value:
        return "General Physician"

    cleaned = str(value).strip().lower()

    if cleaned in DEPARTMENT_ALIASES:
        return DEPARTMENT_ALIASES[cleaned]

    for key, department in DEPARTMENT_ALIASES.items():
        if key in cleaned:
            return department

    for department in APP_DEPARTMENTS:
        if department.lower() == cleaned:
            return department

    return "General Physician"


# ============================================================
# PHONE / PATIENT HELPERS
# ============================================================
def normalize_phone(phone: str) -> str:
    if not phone:
        return ""

    return (
        str(phone)
        .replace(" ", "")
        .replace("-", "")
        .replace("(", "")
        .replace(")", "")
        .strip()
    )


def get_session_id(phone: str) -> str:
    return normalize_phone(phone)


def get_patient_reference(phone: str) -> str:
    digits = "".join(ch for ch in str(phone) if ch.isdigit())
    last_four = digits[-4:] if len(digits) >= 4 else digits
    return f"SMS{last_four}"


def ensure_sms_patient_profile(sender_phone: str):
    phone = normalize_phone(sender_phone)
    patient_reference = get_patient_reference(phone)

    patient_data = {
        "name": f"SMS Patient {patient_reference}",
        "email": "",
        "phone": phone,
        "patientReference": patient_reference,
        "referenceNumber": patient_reference,
        "isSmsPatient": True,
        "createdFrom": "sms_bot",
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }

    db.collection("patients").document(phone).set(
        patient_data,
        merge=True
    )

    return phone, patient_reference


# ============================================================
# SMS FUNCTIONS
# ============================================================
def send_sms(recipient: str, message: str) -> dict:
    try:
        if not SMS_API_KEY:
            print("[ERROR] SMS_API_KEY missing in .env")
            return {"success": False, "error": "SMS_API_KEY missing"}

        url = f"{SMS_BASE_URL}/sendsms/"
        payload = {
            "apikey": SMS_API_KEY,
            "recipients": recipient,
            "message": message,
        }

        response = requests.post(url, data=payload, timeout=20)

        try:
            return response.json()
        except Exception:
            return {
                "success": False,
                "status_code": response.status_code,
                "text": response.text,
            }

    except Exception as e:
        print(f"[ERROR] SMS send failed: {e}")
        return {"success": False, "error": str(e)}


def get_all_sms() -> list:
    try:
        if not SMS_API_KEY:
            print("[ERROR] SMS_API_KEY missing in .env")
            return []

        url = f"{SMS_BASE_URL}/getsms/"
        params = {"apikey": SMS_API_KEY}

        response = requests.get(url, params=params, timeout=20)
        data = response.json()

        return data.get("result", {}).get("sms", [])

    except Exception as e:
        print(f"[ERROR] Failed to get SMS: {e}")
        return []


def mark_as_read(guid: str) -> None:
    try:
        if not guid:
            return

        url = f"{SMS_BASE_URL}/getsms/set-read/"
        params = {
            "apikey": SMS_API_KEY,
            "guid_message": guid,
        }

        requests.get(url, params=params, timeout=20)

    except Exception as e:
        print(f"[WARN] Failed to mark SMS as read: {e}")


def sms_sent_successfully(result: dict) -> bool:
    error_value = result.get("result", {}).get("error")
    return error_value in (0, "0", None)


# ============================================================
# SESSION HELPERS
# ============================================================
def get_session(phone: str):
    session_id = get_session_id(phone)
    doc_ref = db.collection("sessions").document(session_id)
    doc = doc_ref.get()

    if doc.exists:
        return doc.to_dict() or {}

    return {"state": "new"}


def save_session(phone: str, session_data: dict):
    session_id = get_session_id(phone)

    data = {
        **session_data,
        "phone": normalize_phone(phone),
        "updatedAt": firestore.SERVER_TIMESTAMP,
    }

    db.collection("sessions").document(session_id).set(data, merge=True)


def reset_session(phone: str):
    save_session(phone, {"state": "new"})


# ============================================================
# VALIDATION / AI MODEL
# ============================================================
def is_valid_symptom_input(symptoms: str) -> bool:
    if not symptoms:
        return False

    text = symptoms.strip().lower()

    if len(text) < 3:
        return False

    invalid_exact_inputs = {
        "hi",
        "hello",
        "hey",
        "ok",
        "okay",
        "yes",
        "no",
        "test",
        "abc",
        "xyz",
        "123",
    }

    if text in invalid_exact_inputs:
        return False

    symptom_keywords = [
        "fever",
        "pain",
        "headache",
        "cough",
        "cold",
        "flu",
        "rash",
        "vomit",
        "vomiting",
        "nausea",
        "dizzy",
        "dizziness",
        "chest",
        "stomach",
        "skin",
        "eye",
        "ear",
        "nose",
        "throat",
        "breathing",
        "injury",
        "fracture",
        "anxiety",
        "depression",
        "weakness",
        "diabetes",
        "bp",
        "blood pressure",
        "heart",
        "back",
        "leg",
        "arm",
        "child",
        "baby",
        "sleep",
        "allergy",
        "itching",
        "acne",
        "joint",
        "knee",
    ]

    if any(word in text for word in symptom_keywords):
        return True

    # Allow sentence-like symptom descriptions
    words = text.split()
    return len(words) >= 3


def suggest_department_from_railway(symptoms: str) -> str:
    if not RAILWAY_MODEL_URL:
        print("[WARN] RAILWAY_MODEL_URL missing. Fallback: General Physician")
        return "General Physician"

    try:
        response = requests.post(
            RAILWAY_MODEL_URL,
            json={"symptoms": symptoms},
            timeout=25
        )

        response.raise_for_status()
        data = response.json()

        print(f"[DEBUG] Railway response: {data}")

        disease = data.get("disease", "")
        model_disease = data.get("model_disease", "")
        department = data.get("department", "")

        # First priority: if Railway directly gives department
        if department:
            final_department = normalize_department(department)
            print(f"[DEBUG] Railway department: {department}")
            print(f"[DEBUG] Final department: {final_department}")
            return final_department

        # Second priority: map disease to department
        disease_text = f"{disease} {model_disease}".lower()

        if any(word in disease_text for word in [
            "heart", "cardiac", "chest pain", "hypertension", "blood pressure"
        ]):
            final_department = "Cardiology"

        elif any(word in disease_text for word in [
            "migraine", "headache", "brain", "seizure", "stroke", "neurological"
        ]):
            final_department = "Neurology"

        elif any(word in disease_text for word in [
            "skin", "rash", "allergy", "acne", "eczema", "fungal"
        ]):
            final_department = "Dermatology"

        elif any(word in disease_text for word in [
            "bone", "fracture", "joint", "knee", "back pain", "orthopedic"
        ]):
            final_department = "Orthopedics"

        elif any(word in disease_text for word in [
            "child", "baby", "pediatric"
        ]):
            final_department = "Pediatrics"

        elif any(word in disease_text for word in [
            "ear", "nose", "throat", "sinus", "tonsil", "ent"
        ]):
            final_department = "ENT"

        elif any(word in disease_text for word in [
            "anxiety", "depression", "stress", "mental", "sleep disorder"
        ]):
            final_department = "Psychiatry"

        else:
            # Viral infection, fever, flu, cough, stomach issue, weakness etc.
            final_department = "General Physician"

        print(f"[DEBUG] Disease: {disease}")
        print(f"[DEBUG] Model disease: {model_disease}")
        print(f"[DEBUG] Final department: {final_department}")

        return final_department

    except Exception as e:
        print(f"[ERROR] Railway model failed: {e}")
        return "General Physician"
    

    
# ============================================================
# FIREBASE DOCTOR / PHYSICAL OPD QUERY
# ============================================================
def get_slot_start(slot: dict):
    return (
        slot.get("start")
        or slot.get("slotStart")
        or slot.get("from")
        or slot.get("timeStart")
    )


def get_slot_end(slot: dict):
    return (
        slot.get("end")
        or slot.get("slotEnd")
        or slot.get("to")
        or slot.get("timeEnd")
    )


def get_physical_doctors_by_department(department: str):
    normalized_dept = normalize_department(department)

    print(f"[DEBUG] Searching physical OPDs for department: {normalized_dept}")

    doctors_ref = db.collection("doctors")
    available_doctors = []

    for doctor_doc in doctors_ref.stream():
        doctor_id = doctor_doc.id
        doctor_info = doctor_doc.to_dict() or {}

        doctor_name = (
            doctor_info.get("name")
            or doctor_info.get("doctorName")
            or doctor_info.get("fullName")
            or "Doctor"
        )

        physical_opds_ref = (
            db.collection("doctors")
            .document(doctor_id)
            .collection("physical_opds")
        )

        for opd_doc in physical_opds_ref.stream():
            opd_id = opd_doc.id
            opd_data = opd_doc.to_dict() or {}

            opd_department = normalize_department(opd_data.get("department", ""))

            print(
                f"[DEBUG] Doctor: {doctor_name} | "
                f"OPD Dept: {opd_department} | Needed: {normalized_dept}"
            )

            if opd_department != normalized_dept:
                continue

            slots_raw = opd_data.get("slots", [])

            if isinstance(slots_raw, dict):
                slots = list(slots_raw.values())
            elif isinstance(slots_raw, list):
                slots = slots_raw
            else:
                slots = []

            available_slots = []

            appointments_ref = (
                db.collection("doctors")
                .document(doctor_id)
                .collection("physical_opds")
                .document(opd_id)
                .collection("appointments")
            )

            for slot in slots:
                if not isinstance(slot, dict):
                    continue

                slot_start = get_slot_start(slot)
                slot_end = get_slot_end(slot)

                if not slot_start or not slot_end:
                    continue

                existing_appointments = (
                    appointments_ref
                    .where("start", "==", slot_start)
                    .where(
                        "status",
                        "in",
                        ["pending", "accepted", "confirmed", "in_progress"]
                    )
                    .limit(1)
                    .stream()
                )

                already_booked = any(True for _ in existing_appointments)

                if not already_booked:
                    available_slots.append({
                        **slot,
                        "start": slot_start,
                        "end": slot_end,
                    })

            if available_slots:
                available_doctors.append({
                    "name": doctor_name,
                    "department": normalized_dept,
                    "slots": available_slots,
                    "fees": opd_data.get("fees") or opd_data.get("fee") or 0,
                    "doctor_id": doctor_id,
                    "clinic_id": opd_id,
                    "clinic_name": opd_data.get("clinicName", "Physical OPD"),
                    "opd_data": opd_data,
                })

                print(f"[DEBUG] ✅ Matched physical doctor: {doctor_name}")
            else:
                print(f"[DEBUG] ⚠️ No available slots for {doctor_name}")

    return available_doctors


# ============================================================
# REPLY GENERATORS
# ============================================================
def generate_greeting():
    return (
        "👋 Welcome to ClickDoc!\n\n"
        "I can help you book a physical appointment with the right doctor.\n\n"
        "How are you feeling today? Please describe your symptoms.\n\n"
        "Examples:\n"
        "- Fever and headache\n"
        "- Chest pain\n"
        "- Skin rash\n"
        "- Stomach pain\n\n"
        "If this is a serious emergency, please contact local emergency services immediately."
    )


def generate_doctor_reply(symptoms: str):
    suggested_department = suggest_department_from_railway(symptoms)
    available_doctors = get_physical_doctors_by_department(suggested_department)

    if not available_doctors:
        reply = (
            f"Sorry, no {suggested_department} doctor is available "
            f"for physical appointment at the moment.\n\n"
            f"You may describe another symptom or try again later."
        )

        print(f"[DEBUG] No physical doctors found for department: {suggested_department}")

        return reply, suggested_department, None

    if len(available_doctors) == 1:
        doc = available_doctors[0]

        slots_text = ""
        for i, slot in enumerate(doc["slots"], 1):
            slots_text += f"  {i}. {slot['start']} - {slot['end']}\n"

        reply = (
            f"🩺 Based on your symptoms, we suggest: {suggested_department}\n\n"
            f"Dr. {doc['name']} is available for physical appointment.\n"
            f"Fees: {doc['fees']} PKR\n\n"
            f"Available Time Slots:\n"
            f"{slots_text}\n"
            f"Reply with the slot number to select your preferred time."
        )

        return reply, suggested_department, doc

    doctor_list_text = ""

    for i, doc in enumerate(available_doctors, 1):
        doctor_list_text += (
            f"{i}. Dr. {doc['name']} - Fees: {doc['fees']} PKR\n"
        )

    reply = (
        f"🩺 Based on your symptoms, we suggest: {suggested_department}\n\n"
        f"Available physical doctors:\n"
        f"{doctor_list_text}\n"
        f"Please reply with the doctor number to select."
    )

    return reply, suggested_department, available_doctors


# ============================================================
# CREATE PHYSICAL APPOINTMENT IN FIREBASE
# ============================================================
def create_appointment(doctor_id, clinic_id, selected_slot, sender_phone, session):
    patient_id, patient_reference = ensure_sms_patient_profile(sender_phone)

    slot_start = selected_slot.get("start")
    slot_end = selected_slot.get("end")

    doctor_name = session.get("doctor_name", "")
    department = session.get("suggested_doctor", "")
    fees = session.get("fees", 0)

    appointment_data = {
        "createdAt": firestore.SERVER_TIMESTAMP,
        "updatedAt": firestore.SERVER_TIMESTAMP,

        # Slot fields
        "start": slot_start,
        "end": slot_end,
        "slotStart": slot_start,
        "slotEnd": slot_end,

        # Status fields
        "status": "pending",
        "notified": False,
        "reminder_sent": False,
        "vitalsEntered": False,

        # Patient fields
        "patientId": patient_id,
        "patientPhone": normalize_phone(sender_phone),
        "patientName": f"SMS Patient {patient_reference}",
        "patientEmail": "",
        "patientReference": patient_reference,
        "referenceNumber": patient_reference,
        "isSmsPatient": True,

        # Doctor / clinic fields
        "doctorId": doctor_id,
        "clinicId": clinic_id,
        "doctorName": doctor_name,
        "department": department,
        "fees": fees,

        # Appointment source
        "appointmentType": "physical",
        "source": "sms_bot",
        "bookingChannel": "sms",
    }

    appointments_ref = (
        db.collection("doctors")
        .document(doctor_id)
        .collection("physical_opds")
        .document(clinic_id)
        .collection("appointments")
    )

    appt_ref = appointments_ref.add(appointment_data)
    appointment_id = appt_ref[1].id

    appointment_path = (
        f"doctors/{doctor_id}/physical_opds/{clinic_id}/appointments/{appointment_id}"
    )

    # Optional mirror collection for easy SMS bot tracking/reporting
    db.collection("sms_appointments").document(appointment_id).set({
        **appointment_data,
        "appointmentId": appointment_id,
        "appointmentPath": appointment_path,
    }, merge=True)

    print(f"[DEBUG] ✅ Physical appointment created: {appointment_id}")
    print(f"[DEBUG] Appointment path: {appointment_path}")

    return appointment_id


# ============================================================
# CHECK ACCEPTED / REJECTED PHYSICAL APPOINTMENTS
# ============================================================
def check_accepted_appointments():
    print(f"[{datetime.now()}] 🔍 Checking SMS physical appointment updates...")

    doctors_ref = db.collection("doctors")

    for doctor_doc in doctors_ref.stream():
        doctor_id = doctor_doc.id
        doctor_info = doctor_doc.to_dict() or {}
        doctor_name = doctor_info.get("name", "Doctor")

        physical_opds_ref = (
            db.collection("doctors")
            .document(doctor_id)
            .collection("physical_opds")
        )

        for opd_doc in physical_opds_ref.stream():
            clinic_id = opd_doc.id

            appointments_ref = (
                db.collection("doctors")
                .document(doctor_id)
                .collection("physical_opds")
                .document(clinic_id)
                .collection("appointments")
            )

            appointments = (
                appointments_ref
                .where("isSmsPatient", "==", True)
                .where("notified", "==", False)
                .where("status", "in", ["accepted", "rejected", "completed"])
                .stream()
            )

            for appt in appointments:
                appt_id = appt.id
                appt_data = appt.to_dict() or {}

                patient_phone = (
                    appt_data.get("patientPhone")
                    or appt_data.get("patientId")
                )

                if not patient_phone:
                    continue

                status = appt_data.get("status")

                if status == "accepted":
                    message = (
                        f"✅ Your physical appointment has been ACCEPTED!\n\n"
                        f"Doctor: Dr. {doctor_name}\n"
                        f"Time: {appt_data.get('start')} - {appt_data.get('end')}\n"
                        f"Reference: {appt_data.get('patientReference', '')}\n\n"
                        f"Please visit the clinic at your scheduled time. 🏥"
                    )

                elif status == "rejected":
                    message = (
                        f"❌ Your physical appointment request was rejected.\n\n"
                        f"Doctor: Dr. {doctor_name}\n"
                        f"Reference: {appt_data.get('patientReference', '')}\n\n"
                        f"You can message again to book another available doctor."
                    )

                elif status == "completed":
                    message = (
                        f"✅ Your appointment has been completed.\n\n"
                        f"Doctor: Dr. {doctor_name}\n"
                        f"Reference: {appt_data.get('patientReference', '')}\n\n"
                        f"Thank you for using ClickDoc. 🏥"
                    )

                else:
                    continue

                result = send_sms(patient_phone, message)

                if sms_sent_successfully(result):
                    print(f"✅ SMS update sent to {patient_phone} for status: {status}")

                    appointments_ref.document(appt_id).update({
                        "notified": True,
                        "smsStatusNotificationSentAt": firestore.SERVER_TIMESTAMP,
                    })

                    db.collection("sms_appointments").document(appt_id).set({
                        "status": status,
                        "notified": True,
                        "smsStatusNotificationSentAt": firestore.SERVER_TIMESTAMP,
                    }, merge=True)

                else:
                    print(f"❌ Failed to notify {patient_phone}: {result}")


# ============================================================
# MAIN BOT LOOP
# ============================================================
def run_chat_bot(poll_interval_seconds=10):
    print(f"[{datetime.now()}] ClickDoc SMS Physical Appointment Bot starting...")

    seen_guids = set()

    existing_messages = get_all_sms()

    for sms in existing_messages:
        guid = sms.get("guid")
        if guid:
            seen_guids.add(guid)

    print(f"[{datetime.now()}] Ignoring {len(seen_guids)} old messages.")
    print(f"[{datetime.now()}] ✅ Ready! Listening for new SMS messages...\n")

    while True:
        try:
            check_accepted_appointments()

            all_messages = get_all_sms()

            new_messages = [
                sms for sms in all_messages
                if sms.get("guid") not in seen_guids
            ]

            for sms in new_messages:
                sender = sms.get("number", "")
                text = (sms.get("message") or "").strip()
                guid = sms.get("guid")
                date = sms.get("date", "N/A")
                hour = sms.get("hour", "N/A")

                if guid:
                    seen_guids.add(guid)

                if normalize_phone(sender) in {normalize_phone(n) for n in IGNORE_NUMBERS}:
                    print(f"[{datetime.now()}] ⚠️ Skipping ignored number: {sender}")
                    mark_as_read(guid)
                    continue

                print("\n============================================================")
                print(f"📩 From : {sender} | 🕐 {date} {hour}")
                print(f"💬 Msg  : {text}")
                print("============================================================")

                if not text:
                    send_sms(sender, "⚠️ Empty message received. Please describe your symptoms.")
                    mark_as_read(guid)
                    continue

                session = get_session(sender)
                state = session.get("state", "new")
                text_lower = text.strip().lower()

                # ------------------------------------------------------------
                # NEW USER / GREETING
                # ------------------------------------------------------------
                if state == "new":
                    reply = generate_greeting()
                    result = send_sms(sender, reply)

                    if sms_sent_successfully(result):
                        print(f"✅ Greeting sent to {sender}")
                        save_session(sender, {"state": "waiting_for_symptoms"})
                    else:
                        print(f"❌ Failed to send greeting: {result}")

                # ------------------------------------------------------------
                # WAITING FOR SYMPTOMS
                # ------------------------------------------------------------
                elif state == "waiting_for_symptoms":
                    if text_lower in ("hi", "hello", "hey", "start", "restart"):
                        reply = generate_greeting()
                        send_sms(sender, reply)
                        save_session(sender, {"state": "waiting_for_symptoms"})
                        print(f"[DEBUG] Greeting resent to {sender}")
                        mark_as_read(guid)
                        continue

                    if text_lower in ("cancel", "stop"):
                        send_sms(sender, "Session cancelled. Send HI anytime to start again.")
                        reset_session(sender)
                        mark_as_read(guid)
                        continue

                    if not is_valid_symptom_input(text_lower):
                        reply = (
                            "⚠️ Please enter valid symptoms so we can suggest the right doctor.\n\n"
                            "Examples:\n"
                            "- Fever and headache\n"
                            "- Chest pain\n"
                            "- Skin rash\n"
                            "- Stomach pain"
                        )

                        send_sms(sender, reply)
                        print(f"⚠️ Invalid symptom input from {sender}")
                        mark_as_read(guid)
                        continue

                    reply, suggested_doctor, doctor_data = generate_doctor_reply(text_lower)
                    send_sms(sender, reply)

                    if doctor_data:
                        if isinstance(doctor_data, list):
                            save_session(sender, {
                                "state": "waiting_for_doctor_selection",
                                "symptoms": text_lower,
                                "suggested_doctor": suggested_doctor,
                                "available_doctors": doctor_data,
                            })
                        else:
                            save_session(sender, {
                                "state": "waiting_for_slot_selection",
                                "symptoms": text_lower,
                                "suggested_doctor": suggested_doctor,
                                "doctor_name": doctor_data["name"],
                                "doctor_id": doctor_data["doctor_id"],
                                "clinic_id": doctor_data["clinic_id"],
                                "slots": doctor_data["slots"],
                                "fees": doctor_data.get("fees", 0),
                            })
                    else:
                        save_session(sender, {
                            "state": "waiting_for_symptoms",
                            "symptoms": text_lower,
                            "suggested_doctor": suggested_doctor,
                        })

                # ------------------------------------------------------------
                # WAITING FOR DOCTOR SELECTION
                # ------------------------------------------------------------
                elif state == "waiting_for_doctor_selection":
                    if text_lower in ("cancel", "stop"):
                        send_sms(sender, "Appointment booking cancelled. Send HI to start again.")
                        reset_session(sender)
                        mark_as_read(guid)
                        continue

                    available_doctors = session.get("available_doctors", [])

                    try:
                        doctor_index = int(text_lower) - 1

                        if 0 <= doctor_index < len(available_doctors):
                            doc = available_doctors[doctor_index]

                            slots_text = ""

                            for i, slot in enumerate(doc["slots"], 1):
                                slots_text += f"  {i}. {slot['start']} - {slot['end']}\n"

                            reply = (
                                f"🩺 You selected Dr. {doc['name']}.\n"
                                f"Fees: {doc['fees']} PKR\n\n"
                                f"Available Time Slots:\n"
                                f"{slots_text}\n"
                                f"Reply with the slot number to select your preferred time."
                            )

                            send_sms(sender, reply)

                            save_session(sender, {
                                "state": "waiting_for_slot_selection",
                                "symptoms": session.get("symptoms", ""),
                                "suggested_doctor": session.get("suggested_doctor", ""),
                                "doctor_name": doc["name"],
                                "doctor_id": doc["doctor_id"],
                                "clinic_id": doc["clinic_id"],
                                "slots": doc["slots"],
                                "fees": doc.get("fees", 0),
                            })

                        else:
                            send_sms(
                                sender,
                                f"⚠️ Invalid choice. Please reply with a number between 1 and {len(available_doctors)}."
                            )

                    except ValueError:
                        send_sms(sender, "⚠️ Please reply with a valid doctor number, for example 1 or 2.")

                # ------------------------------------------------------------
                # WAITING FOR SLOT SELECTION
                # ------------------------------------------------------------
                elif state == "waiting_for_slot_selection":
                    if text_lower in ("cancel", "stop"):
                        send_sms(sender, "Appointment booking cancelled. Send HI to start again.")
                        reset_session(sender)
                        mark_as_read(guid)
                        continue

                    slots = session.get("slots", [])

                    try:
                        slot_index = int(text_lower) - 1

                        if 0 <= slot_index < len(slots):
                            selected_slot = slots[slot_index]

                            reply = (
                                f"✅ You selected: {selected_slot['start']} - {selected_slot['end']}\n\n"
                                f"Doctor: Dr. {session.get('doctor_name', '')}\n"
                                f"Fees: {session.get('fees', 0)} PKR\n\n"
                                f"Reply YES to confirm or NO to cancel."
                            )

                            send_sms(sender, reply)

                            save_session(sender, {
                                "state": "waiting_for_confirmation",
                                "symptoms": session.get("symptoms", ""),
                                "suggested_doctor": session.get("suggested_doctor", ""),
                                "doctor_name": session.get("doctor_name", ""),
                                "doctor_id": session.get("doctor_id", ""),
                                "clinic_id": session.get("clinic_id", ""),
                                "fees": session.get("fees", 0),
                                "selected_slot": selected_slot,
                            })

                        else:
                            send_sms(
                                sender,
                                f"⚠️ Invalid choice. Please reply with a number between 1 and {len(slots)}."
                            )

                    except ValueError:
                        send_sms(sender, "⚠️ Please reply with a valid slot number, for example 1 or 2.")

                # ------------------------------------------------------------
                # WAITING FOR CONFIRMATION
                # ------------------------------------------------------------
                elif state == "waiting_for_confirmation":
                    if text_lower in ("yes", "y"):
                        doctor_id = session.get("doctor_id")
                        clinic_id = session.get("clinic_id")
                        selected_slot = session.get("selected_slot")
                        doctor_name = session.get("doctor_name")

                        if doctor_id and clinic_id and selected_slot:
                            appointment_id = create_appointment(
                                doctor_id=doctor_id,
                                clinic_id=clinic_id,
                                selected_slot=selected_slot,
                                sender_phone=sender,
                                session=session,
                            )

                            send_sms(sender, (
                                f"✅ Physical Appointment Request Sent!\n\n"
                                f"Doctor: Dr. {doctor_name}\n"
                                f"Time: {selected_slot['start']} - {selected_slot['end']}\n"
                                f"Reference: {get_patient_reference(sender)}\n\n"
                                f"The doctor will review your request shortly. 🏥"
                            ))

                            save_session(sender, {
                                "state": "completed",
                                "lastAppointmentId": appointment_id,
                            })

                            print(f"✅ Appointment {appointment_id} created for {sender}")

                        else:
                            send_sms(sender, "⚠️ Something went wrong. Please send HI to start again.")
                            reset_session(sender)

                    elif text_lower in ("no", "n"):
                        send_sms(
                            sender,
                            "❌ Appointment cancelled.\n\nSend your symptoms again to search for another doctor."
                        )

                        save_session(sender, {"state": "waiting_for_symptoms"})
                        print(f"❌ Appointment cancelled by {sender}")

                    else:
                        send_sms(sender, "Please reply YES to confirm or NO to cancel.")

                # ------------------------------------------------------------
                # COMPLETED
                # ------------------------------------------------------------
                elif state == "completed":
                    if text_lower in ("hi", "hello", "hey", "start", "restart"):
                        reply = generate_greeting()
                        send_sms(sender, reply)
                        save_session(sender, {"state": "waiting_for_symptoms"})
                        print(f"✅ Restarted session for {sender}")
                    else:
                        send_sms(
                            sender,
                            "Your previous appointment request has already been submitted.\n\n"
                            "Send HI if you want to book another physical appointment."
                        )

                # ------------------------------------------------------------
                # UNKNOWN STATE
                # ------------------------------------------------------------
                else:
                    send_sms(sender, "⚠️ Unknown session state. Restarting. Please send HI again.")
                    reset_session(sender)

                mark_as_read(guid)

            time.sleep(poll_interval_seconds)

        except Exception as e:
            print(f"[ERROR] Bot loop error: {e}")
            time.sleep(poll_interval_seconds)


# ============================================================
# RUN BOT
# ============================================================
if __name__ == "__main__":
    run_chat_bot()