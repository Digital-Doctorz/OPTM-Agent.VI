"""
OPTM Healthcare Clinic Information
====================================
Edit this file with your actual clinic details.
The voice agent uses this data to answer FAQs.
"""

CLINIC_INFO = {
    "name": "OPTM Healthcare",
    "full_name": "OPTM Healthcare - Ayurvedic Pain Management Clinic",
    "tagline": "40+ years of trusted Ayurvedic pain management",

    # ── Timings ──────────────────────────────────────
    "working_hours": {
        "monday_to_saturday": "10:00 AM to 7:00 PM",
        "sunday": "Closed",
        "lunch_break": "1:00 PM to 2:00 PM",
    },

    # ── Location ─────────────────────────────────────
    "address": "OPTM Healthcare, West Bengal, India",  # UPDATE with full address
    "city": "Kolkata",  # UPDATE if different
    "state": "West Bengal",
    "landmark": "",  # UPDATE: Add nearby landmark

    # ── Contact ──────────────────────────────────────
    "phone": "+91XXXXXXXXXX",  # UPDATE with actual phone
    "email": "info@optmhealthcare.com",  # UPDATE
    "website": "https://optmhealthcare.com",  # UPDATE

    # ── Services ─────────────────────────────────────
    "services": [
        "Ayurvedic pain management therapy",
        "Chronic back pain treatment",
        "Joint pain and arthritis management",
        "Cervical and spinal pain therapy",
        "Knee pain treatment without surgery",
        "Sciatica pain relief",
        "Frozen shoulder treatment",
        "Sports injury rehabilitation",
        "General Ayurvedic consultation",
    ],

    # ── Appointment Details ──────────────────────────
    "appointment": {
        "consultation_duration": "30 minutes",
        "first_visit_duration": "45 minutes",
        "consultation_fee": "Rs. 500",  # UPDATE with actual fee
        "follow_up_fee": "Rs. 300",  # UPDATE
        "booking_advance_days": 7,  # How many days in advance can book
    },

    # ── FAQs ─────────────────────────────────────────
    "faqs": {
        "What types of pain do you treat?": (
            "We specialize in chronic pain management including back pain, "
            "joint pain, arthritis, cervical pain, sciatica, frozen shoulder, "
            "knee pain, and sports injuries. Our treatments are 100% Ayurvedic "
            "and non-surgical."
        ),
        "Do you accept insurance?": (
            "Currently, we accept direct payment. Some insurance providers "
            "may reimburse Ayurvedic treatments. Please check with your "
            "insurance provider."
        ),
        "How long does treatment take?": (
            "Treatment duration varies by condition. A typical course is "
            "8 to 12 sessions over 4 to 6 weeks. Your doctor will create "
            "a personalized treatment plan after the first consultation."
        ),
        "Are treatments painful?": (
            "Our Ayurvedic treatments are gentle and non-invasive. Most "
            "patients find them relaxing. There may be mild discomfort "
            "initially which reduces as treatment progresses."
        ),
        "Do I need to bring anything for my first visit?": (
            "Please bring any previous medical reports, X-rays, or MRI "
            "scans related to your condition. Also bring a list of any "
            "current medications you are taking."
        ),
        "Is parking available?": (
            "Yes, we have parking facilities available for patients."
        ),
    },
}


def get_clinic_context() -> str:
    """Generate a context string for the LLM from clinic info."""
    info = CLINIC_INFO
    hours = info["working_hours"]
    appt = info["appointment"]

    services_list = "\n".join(f"  - {s}" for s in info["services"])
    faqs_list = "\n".join(
        f"  Q: {q}\n  A: {a}" for q, a in info["faqs"].items()
    )

    return f"""
CLINIC INFORMATION:
Name: {info['full_name']}
Experience: {info['tagline']}
Address: {info['address']}
Phone: {info['phone']}
Email: {info['email']}
Website: {info['website']}

WORKING HOURS:
Monday to Saturday: {hours['monday_to_saturday']}
Sunday: {hours['sunday']}
Lunch Break: {hours['lunch_break']}

SERVICES OFFERED:
{services_list}

APPOINTMENT DETAILS:
First Visit: {appt['first_visit_duration']} | Fee: {appt['consultation_fee']}
Follow-up: {appt['consultation_duration']} | Fee: {appt['follow_up_fee']}
Can book up to {appt['booking_advance_days']} days in advance.

FREQUENTLY ASKED QUESTIONS:
{faqs_list}
"""
