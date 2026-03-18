"""
Caller Info Collection Tool
=============================
Collects and stores caller information during the call.
"""

import json
import logging
import os
from datetime import datetime
from typing import Optional

logger = logging.getLogger("optm-receptionist.caller_info")

CALLERS_FILE = "data/callers.json"


def _load_callers() -> list:
    """Load existing caller records."""
    if os.path.exists(CALLERS_FILE):
        with open(CALLERS_FILE, "r") as f:
            return json.load(f)
    return []


def _save_callers(callers: list):
    """Save caller records."""
    os.makedirs(os.path.dirname(CALLERS_FILE), exist_ok=True)
    with open(CALLERS_FILE, "w") as f:
        json.dump(callers, f, indent=2, ensure_ascii=False)


async def collect_caller_info(
    name: str,
    phone_number: str,
    reason_for_calling: str,
    pain_area: Optional[str] = None,
    pain_duration: Optional[str] = None,
    preferred_language: Optional[str] = None,
    existing_patient: bool = False,
) -> str:
    """
    Collect and store caller's information.

    Args:
        name: Caller's full name
        phone_number: Caller's phone number
        reason_for_calling: Why they are calling (e.g., "book appointment", "enquiry about treatment")
        pain_area: Where they have pain (e.g., "lower back", "knee", "shoulder")
        pain_duration: How long they've had the pain (e.g., "2 months", "1 year")
        preferred_language: Their preferred language (e.g., "Hindi", "Bengali", "English")
        existing_patient: Whether they have visited the clinic before

    Returns:
        Confirmation that info has been recorded.
    """
    caller_record = {
        "name": name,
        "phone": phone_number,
        "reason": reason_for_calling,
        "pain_area": pain_area,
        "pain_duration": pain_duration,
        "preferred_language": preferred_language,
        "existing_patient": existing_patient,
        "call_timestamp": datetime.now().isoformat(),
        "status": "new_lead" if not existing_patient else "returning_patient",
    }

    callers = _load_callers()
    callers.append(caller_record)
    _save_callers(callers)

    logger.info(f"Caller info collected: {name} ({phone_number}) - {reason_for_calling}")

    return (
        f"Thank you {name}. I have noted your details. "
        f"You are calling about {reason_for_calling}. "
        f"How can I help you further?"
    )


async def get_caller_summary(phone_number: str) -> str:
    """
    Look up if we have previous records for this caller.

    Args:
        phone_number: The caller's phone number to look up.

    Returns:
        Summary of previous interactions if found.
    """
    callers = _load_callers()

    # Find matching records
    matches = [c for c in callers if c.get("phone") == phone_number]

    if not matches:
        return "This appears to be a new caller. No previous records found."

    latest = matches[-1]
    visit_count = len(matches)

    return (
        f"Returning caller: {latest['name']}. "
        f"They have called {visit_count} time(s) before. "
        f"Last call was about: {latest.get('reason', 'unknown')}. "
        f"Pain area: {latest.get('pain_area', 'not specified')}. "
        f"{'Existing patient.' if latest.get('existing_patient') else 'Not yet a patient.'}"
    )
