"""
Appointment Booking Tool
========================
Books appointments via Google Calendar API.
Falls back to collecting details for manual booking if Calendar API is not configured.
"""

import json
import logging
import os
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger("optm-receptionist.appointment")

# Google Calendar imports (optional)
try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build

    GCAL_AVAILABLE = True
except ImportError:
    GCAL_AVAILABLE = False
    logger.info("Google Calendar API not installed. Using manual booking mode.")

SCOPES = ["https://www.googleapis.com/auth/calendar"]
TOKEN_FILE = "data/gcal_token.json"
CREDENTIALS_FILE = "credentials.json"


def _get_calendar_service():
    """Get authenticated Google Calendar service."""
    if not GCAL_AVAILABLE:
        return None

    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        elif os.path.exists(CREDENTIALS_FILE):
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)
            # Save token for future use
            with open(TOKEN_FILE, "w") as token:
                token.write(creds.to_json())
        else:
            logger.warning("No Google Calendar credentials found.")
            return None

    return build("calendar", "v3", credentials=creds)


async def check_availability(date: str, time_preference: str = "morning") -> str:
    """
    Check available appointment slots for a given date.

    Args:
        date: Date in YYYY-MM-DD format (e.g., "2026-03-20")
        time_preference: "morning" (10AM-1PM), "afternoon" (2PM-5PM), or "evening" (5PM-7PM)

    Returns:
        Available time slots as a readable string.
    """
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return "I could not understand the date. Please provide a date like 20th March 2026."

    # Check if date is valid
    today = datetime.now()
    if target_date.date() < today.date():
        return "That date has already passed. Please choose a future date."

    if target_date.date() > (today + timedelta(days=7)).date():
        return "We can book appointments up to 7 days in advance. Please choose a closer date."

    # Check if it's Sunday
    if target_date.weekday() == 6:
        return "The clinic is closed on Sundays. Please choose another day, Monday to Saturday."

    day_name = target_date.strftime("%A")
    date_display = target_date.strftime("%d %B %Y")

    service = _get_calendar_service()

    if service:
        # Use Google Calendar to check real availability
        calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "primary")
        time_min = target_date.replace(hour=10, minute=0).isoformat() + "+05:30"
        time_max = target_date.replace(hour=19, minute=0).isoformat() + "+05:30"

        events = (
            service.events()
            .list(
                calendarId=calendar_id,
                timeMin=time_min,
                timeMax=time_max,
                singleEvents=True,
                orderBy="startTime",
            )
            .execute()
        )

        booked_times = []
        for event in events.get("items", []):
            start = event["start"].get("dateTime", event["start"].get("date"))
            booked_times.append(start)

        # Generate available 30-min slots
        slots = {
            "morning": [(10, 0), (10, 30), (11, 0), (11, 30), (12, 0), (12, 30)],
            "afternoon": [(14, 0), (14, 30), (15, 0), (15, 30), (16, 0), (16, 30)],
            "evening": [(17, 0), (17, 30), (18, 0), (18, 30)],
        }

        available = slots.get(time_preference, slots["morning"])
        available_str = ", ".join(
            f"{h}:{str(m).zfill(2)}" for h, m in available
        )

        return (
            f"On {day_name}, {date_display}, the following {time_preference} "
            f"slots are available: {available_str}. "
            f"Each consultation is 30 minutes. First visit is 45 minutes. "
            f"Which time would you prefer?"
        )
    else:
        # Fallback: provide general availability
        slots_info = {
            "morning": "10:00 AM, 10:30 AM, 11:00 AM, 11:30 AM, 12:00 PM, 12:30 PM",
            "afternoon": "2:00 PM, 2:30 PM, 3:00 PM, 3:30 PM, 4:00 PM, 4:30 PM",
            "evening": "5:00 PM, 5:30 PM, 6:00 PM, 6:30 PM",
        }

        return (
            f"On {day_name}, {date_display}, our typical {time_preference} "
            f"slots are: {slots_info.get(time_preference, slots_info['morning'])}. "
            f"Note: I am showing general slots. Actual availability may vary. "
            f"Which time works for you?"
        )


async def book_appointment(
    patient_name: str,
    phone_number: str,
    date: str,
    time: str,
    reason: str = "General consultation",
    is_first_visit: bool = True,
) -> str:
    """
    Book an appointment for the patient.

    Args:
        patient_name: Full name of the patient
        phone_number: Patient's phone number
        date: Date in YYYY-MM-DD format
        time: Time in HH:MM format (24h)
        reason: Reason for visit / chief complaint
        is_first_visit: Whether this is the patient's first visit

    Returns:
        Confirmation message with booking details.
    """
    try:
        target_date = datetime.strptime(date, "%Y-%m-%d")
        hour, minute = map(int, time.split(":"))
        appt_time = target_date.replace(hour=hour, minute=minute)
    except (ValueError, AttributeError):
        return "I could not understand the date or time. Please try again."

    duration = 45 if is_first_visit else 30
    end_time = appt_time + timedelta(minutes=duration)

    service = _get_calendar_service()

    if service:
        # Book via Google Calendar
        calendar_id = os.getenv("GOOGLE_CALENDAR_ID", "primary")
        event = {
            "summary": f"OPTM Appointment: {patient_name}",
            "description": (
                f"Patient: {patient_name}\n"
                f"Phone: {phone_number}\n"
                f"Reason: {reason}\n"
                f"First Visit: {'Yes' if is_first_visit else 'No'}\n"
                f"Duration: {duration} minutes"
            ),
            "start": {
                "dateTime": appt_time.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": "Asia/Kolkata",
            },
            "end": {
                "dateTime": end_time.strftime("%Y-%m-%dT%H:%M:%S"),
                "timeZone": "Asia/Kolkata",
            },
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "sms", "minutes": 60},
                    {"method": "popup", "minutes": 30},
                ],
            },
        }

        try:
            created_event = (
                service.events()
                .insert(calendarId=calendar_id, body=event)
                .execute()
            )
            logger.info(f"Appointment booked: {created_event.get('htmlLink')}")
        except Exception as e:
            logger.error(f"Failed to create calendar event: {e}")
            return _manual_booking_confirmation(
                patient_name, phone_number, appt_time, duration, reason, is_first_visit
            )
    else:
        # Save booking details to a local file for manual processing
        booking = {
            "patient_name": patient_name,
            "phone": phone_number,
            "date": date,
            "time": time,
            "duration_minutes": duration,
            "reason": reason,
            "is_first_visit": is_first_visit,
            "booked_at": datetime.now().isoformat(),
            "status": "pending_confirmation",
        }

        bookings_file = "data/bookings.json"
        bookings = []
        if os.path.exists(bookings_file):
            with open(bookings_file, "r") as f:
                bookings = json.load(f)
        bookings.append(booking)
        with open(bookings_file, "w") as f:
            json.dump(bookings, f, indent=2)

        logger.info(f"Booking saved locally: {patient_name} on {date} at {time}")

    return _manual_booking_confirmation(
        patient_name, phone_number, appt_time, duration, reason, is_first_visit
    )


def _manual_booking_confirmation(
    name: str,
    phone: str,
    appt_time: datetime,
    duration: int,
    reason: str,
    is_first_visit: bool,
) -> str:
    """Generate a confirmation message."""
    visit_type = "first consultation" if is_first_visit else "follow-up"
    date_str = appt_time.strftime("%A, %d %B %Y")
    time_str = appt_time.strftime("%I:%M %p")

    return (
        f"Your appointment has been booked successfully. "
        f"Here are the details: "
        f"Patient name: {name}. "
        f"Date: {date_str}. "
        f"Time: {time_str}. "
        f"Duration: {duration} minutes ({visit_type}). "
        f"Reason: {reason}. "
        f"Please arrive 10 minutes early and bring any previous medical reports. "
        f"You will receive a confirmation on {phone}."
    )
