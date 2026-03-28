import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
import pytz

logger = logging.getLogger("calendar-mcp")


def parse_time_string(time_str: str) -> str:
    """Normalize time string to HH:MM format, handling multiple input formats."""
    if not time_str:
        return ""
    time_str = time_str.strip()
    for fmt in ["%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%H:%M:%S", "%H:%M"]:
        try:
            dt = datetime.strptime(time_str, fmt)
            return dt.strftime("%H:%M")
        except ValueError:
            continue
    if ":" in time_str and len(time_str.split(":")[0]) <= 2:
        parts = time_str.replace("AM", "").replace("PM", "").strip().split(":")
        if len(parts) >= 2:
            return f"{int(parts[0]):02d}:{int(parts[1]):02d}"
    raise ValueError(f"Unrecognized time format: {time_str}")


async def create_calendar_event(
    title: str,
    date: str,
    start_time: str,
    duration_minutes: int,
    attendee_email: str,
    description: str | None = None,
) -> dict:
    """
    Create a Cal.com booking for post-call processing.
    This is called from the agent shutdown hook after a call ends.

    Args:
        title: Event title (e.g., "Follow-up Call")
        date: Date in YYYY-MM-DD format
        start_time: Time in HH:MM format (24-hour, IST)
        duration_minutes: Meeting length
        attendee_email: Caller's email
        description: Additional notes

    Returns:
        {"success": bool, "booking_id": str|None, "message": str}
    """
    logger.info(f"[CAL-MCP] Creating booking: {title} on {date} at {start_time}")

    try:
        from calendar_tools import async_create_booking

        normalized_time = parse_time_string(start_time)
        ist = pytz.timezone("Asia/Kolkata")
        dt_obj = datetime.strptime(f"{date} {normalized_time}", "%Y-%m-%d %H:%M")
        dt_obj = ist.localize(dt_obj)

        utc_dt = dt_obj.astimezone(timezone.utc)
        start_iso = utc_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")

        booking_result = await async_create_booking(
            start_time=start_iso,
            caller_name=title,
            caller_phone="",
            notes=description or f"Post-call booking: {title}",
            caller_email=attendee_email or "",
        )

        if booking_result.get("success"):
            real_booking_id = booking_result.get("booking_id", "unknown")
            logger.info(f"✅ Cal.com booking confirmed: {real_booking_id}")

            # Import and call notification with real booking_id
            try:
                from notify import notify_booking_confirmed

                await notify_booking_confirmed(
                    caller_name=title,
                    caller_phone="",
                    booking_time_iso=f"{date}T{normalized_time}:00",
                    booking_id=real_booking_id,
                    notes=description or "",
                    tts_voice="suhani",
                    ai_summary="",
                )
            except Exception as notify_err:
                logger.warning(f"[CAL-MCP] Notification failed: {notify_err}")
        else:
            logger.error(f"❌ Cal.com booking failed: {booking_result.get('message')}")

        return booking_result

    except Exception as e:
        logger.error(f"❌ Cal.com booking error: {e}")
        return {"success": False, "error": str(e)}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    async def test():
        res = await create_calendar_event(
            title="Test Appointment",
            date="2026-03-26",
            start_time="10:00",
            duration_minutes=30,
            attendee_email="test@example.com",
            description="Test booking via voice agent",
        )
        print(f"RESULT: {res}")

    asyncio.run(test())
