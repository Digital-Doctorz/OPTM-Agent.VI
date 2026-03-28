import os
import json
import logging
import aiohttp
import asyncio
import pytz
from datetime import datetime, timezone, timedelta
from http_utils import get_http_session
import db

logger = logging.getLogger("calendar-tools")
CAL_BASE = "https://api.cal.com/v2"


def get_cal_creds() -> dict:
    """Get Cal.com API credentials from environment."""
    return {
        "api_key": os.environ.get("CAL_API_KEY", ""),
        "event_id": int(os.environ.get("CAL_EVENT_TYPE_ID", "0") or "0"),
    }


async def get_available_slots(date_str: str) -> list:
    """
    Fetch available slots from Cal.com for a given date.
    date_str: "YYYY-MM-DD"
    Returns list of slots with UTC times and human-readable labels.
    """
    # 1. Pre-check: only work on Mon-Sat
    if not is_working_day(date_str):
        logger.info(f"[CAL] Skipping availability check for {date_str} (Closed)")
        return []
    
    return await _get_slots_calcom(date_str)


def is_working_day(date_str: str) -> bool:
    """Check if date is Mon-Sat (OPTM working days)."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.weekday() < 6  # 0-5 is Mon-Sat, 6 is Sun
    except Exception:
        return True  # Fallback to true if parse fails


async def _get_slots_calcom(date_str: str) -> list:
    """Internal: Fetch slots from Cal.com API with fallback."""
    creds = get_cal_creds()

    if not creds["api_key"] or creds["event_id"] == 0:
        logger.warning("[CAL] Missing API key or event ID, generating defaults")
        return _generate_default_slots(date_str)

    try:
        async with get_http_session() as session:
            async with session.get(
                f"{CAL_BASE}/slots/available",
                params={
                    "eventTypeId": creds["event_id"],
                    "startTime": f"{date_str}T00:00:00Z",
                    "endTime": f"{date_str}T23:59:59Z",
                    "timeZone": "Asia/Kolkata",
                },
                headers={
                    "Authorization": f"Bearer {creds['api_key']}",
                    "cal-api-version": "2024-08-13",
                },
                timeout=aiohttp.ClientTimeout(total=8, connect=2),
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.error(
                        f"[CAL] Slots failed {resp.status}: {error_text[:200]}"
                    )
                    return _generate_default_slots(date_str)

                data = await resp.json()
                slots_data = data.get("data", {}).get("slots", {})
                raw_slots = slots_data.get(date_str, [])

                if not raw_slots:
                    logger.info(f"[CAL] No real slots available for {date_str}")
                    return []  # Return empty if API specifically says no slots

                # Convert slots to IST labels for user-friendly display
                # API returns times in IST (+05:30) or UTC (Z)
                slots = []
                ist = pytz.timezone("Asia/Kolkata")
                for s in raw_slots[:5]:  # Limit to first 5 slots for brevity
                    try:
                        time_val = s["time"]
                        # Parse the time - handle both Z (UTC) and +05:30 (IST) formats
                        if time_val.endswith("Z"):
                            dt = datetime.fromisoformat(time_val.replace("Z", "+00:00"))
                            dt = dt.astimezone(ist)
                        else:
                            # Already has timezone offset (e.g., +05:30)
                            dt = datetime.fromisoformat(time_val)
                            if dt.tzinfo is None:
                                dt = ist.localize(dt)
                            elif str(dt.tzinfo) != "Asia/Kolkata":
                                dt = dt.astimezone(ist)

                        # Format as 12-hour time
                        hour = dt.hour
                        ampm = "AM" if hour < 12 else "PM"
                        hour_12 = hour if hour <= 12 else hour - 12
                        hour_12 = 12 if hour_12 == 0 else hour_12
                        label = f"{hour_12}:{dt.strftime('%M')} {ampm}"

                        slots.append(
                            {
                                "time": s["time"],
                                "label": label,
                                "ist_time": dt.strftime("%H:%M"),
                            }
                        )
                    except Exception as e:
                        logger.debug(f"[CAL] Slot parse error: {e}")
                        continue

                logger.info(f"[CAL] Found {len(slots)} slots for {date_str}")
                return slots

    except asyncio.TimeoutError:
        logger.error("[CAL] Slots request timed out")
        return _generate_default_slots(date_str)
    except Exception as e:
        logger.error(f"[CAL] get_available_slots error: {e}")
        return _generate_default_slots(date_str)


def _generate_default_slots(date_str: str) -> list:
    """Generate fallback business hours slots ONLY when API fails."""
    # Ensure it's a working day before generating defaults
    if not is_working_day(date_str):
        return []

    ist = pytz.timezone("Asia/Kolkata")
    slots = []
    
    # Preferred slots: 11 AM, 12 PM, 2 PM, 3 PM, 4 PM
    # Note: Saturday closes early at 5 PM, so 4 PM is the last slot
    dt_check = datetime.strptime(date_str, "%Y-%m-%d")
    is_saturday = dt_check.weekday() == 5
    preferred_hours = [11, 12, 14, 15, 16] if not is_saturday else [10, 11, 12, 14, 15]
    
    for hour in preferred_hours:
        time_str = f"{hour:02d}:00"
        dt = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
        dt = ist.localize(dt)
        utc_dt = dt.astimezone(timezone.utc)
        slots.append(
            {
                "time": utc_dt.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                "label": f"{hour:02d}:00",
                "ist_time": time_str,
            }
        )
    logger.info(f"[CAL] Generated {len(slots)} fallback slots for {date_str}")
    return slots


async def async_create_booking(
    start_time: str,  # ISO UTC format: "2026-03-25T09:30:00.000Z"
    caller_name: str,
    caller_phone: str,
    notes: str = "",
    caller_email: str = "",
    city: str = "",
    consultation_type: str = "video",  # "in-person" or "video"
    max_retries: int = 3,
) -> dict:
    """
    Book a slot via Cal.com v2 API with duplicate check and retry logic.

    Returns: {"success": bool, "booking_id": str|None, "message": str}
    """
    creds = get_cal_creds()

    if not creds["api_key"] or creds["event_id"] == 0:
        return {
            "success": False,
            "reason": "config_error",
            "message": "Calendar not configured",
        }

    for attempt in range(max_retries):
        try:
            # 1. Prevent duplicate bookings (database check)
            # Skip duplicate check on retries to avoid unnecessary DB calls
            if attempt == 0 and db.check_existing_booking(caller_phone, start_time):
                logger.info(
                    f"Duplicate booking attempt for {caller_phone} at {start_time}"
                )
                return {
                    "success": False,
                    "reason": "already_booked",
                    "message": "That slot is already confirmed for you.",
                }

            # 2. Build Cal.com payload - use phone-based email (passes Cal.com validation)
            phone_for_email = (
                caller_phone.replace("+", "").replace("-", "").replace(" ", "")
            )
            payload = {
                "eventTypeId": creds["event_id"],
                "start": start_time,
                "attendee": {
                    "name": caller_name,
                    "email": f"{phone_for_email}@phone.local",
                    "phoneNumber": caller_phone,
                    "timeZone": "Asia/Kolkata",
                    "language": "en",
                },
                "metadata": {
                    "source": "ai_voice_agent",
                    "consultation_type": consultation_type,
                    "city": city,
                },
            }

            logger.info(
                f"[CAL] Booking payload: {json.dumps({k: v for k, v in payload.items() if k != 'attendee'}, indent=2)[:500]}..."
            )

            # 4. Call Cal.com API
            async with get_http_session() as session:
                async with session.post(
                    f"{CAL_BASE}/bookings",
                    headers={
                        "Authorization": f"Bearer {creds['api_key']}",
                        "cal-api-version": "2024-08-13",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=10, connect=2),
                ) as resp:
                    response_text = await resp.text()

                    if resp.status not in (200, 201):
                        # Handle common error cases
                        if (
                            resp.status == 400
                            and "already has booking" in response_text
                        ):
                            if attempt < max_retries - 1:
                                logger.warning(
                                    f"Slot conflict, retrying ({attempt + 1}/{max_retries})"
                                )
                                await asyncio.sleep(0.5)
                                continue
                            return {
                                "success": False,
                                "reason": "slot_taken",
                                "message": "That slot just got taken. How about an alternative?",
                            }

                        logger.error(
                            f"[CAL] Booking failed {resp.status}: {response_text[:300]}"
                        )
                        return {
                            "success": False,
                            "booking_id": None,
                            "message": response_text[:200],
                        }

                    # 5. Parse successful response
                    response_data = await resp.json()
                    uid = response_data.get("data", {}).get("uid", "unknown")
                    logger.info(f"[CAL] ✅ Booking created: uid={uid}")

                    return {
                        "success": True,
                        "booking_id": uid,
                        "message": "Booking confirmed",
                    }

        except asyncio.TimeoutError:
            logger.error(f"[CAL] Booking attempt {attempt + 1} timed out")
            if attempt < max_retries - 1:
                await asyncio.sleep(0.5)
                continue
            return {
                "success": False,
                "reason": "timeout",
                "message": "Booking timed out. Please try again.",
            }

        except Exception as e:
            logger.error(f"[CAL] Booking attempt {attempt + 1} failed: {e}")
            if attempt < max_retries - 1:
                await asyncio.sleep(0.5)
                continue
            return {
                "success": False,
                "reason": "unknown_error",
                "message": str(e)[:200],
            }

    return {
        "success": False,
        "reason": "max_retries_exceeded",
        "message": "Max retries exceeded",
    }


def create_booking_sync(
    start_time: str,
    caller_name: str,
    caller_phone: str,
    notes: str = "",
    caller_email: str = "",
    city: str = "",
    consultation_type: str = "video",
) -> dict:
    """Synchronous wrapper for async_create_booking."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # If loop is already running, schedule in background
            asyncio.create_task(
                async_create_booking(
                    start_time,
                    caller_name,
                    caller_phone,
                    notes,
                    caller_email,
                    city,
                    consultation_type,
                )
            )
            return {"success": True, "message": "Booking in progress"}
        else:
            return loop.run_until_complete(
                async_create_booking(
                    start_time,
                    caller_name,
                    caller_phone,
                    notes,
                    caller_email,
                    city,
                    consultation_type,
                )
            )
    except RuntimeError:
        return asyncio.run(
            async_create_booking(
                start_time,
                caller_name,
                caller_phone,
                notes,
                caller_email,
                city,
                consultation_type,
            )
        )


async def cancel_booking(booking_id: str, reason: str = "Cancelled by caller") -> dict:
    """Cancel a Cal.com booking."""
    creds = get_cal_creds()

    if not creds["api_key"]:
        return {"success": False, "message": "API key missing"}

    try:
        async with get_http_session() as session:
            async with session.post(
                f"{CAL_BASE}/bookings/{booking_id}/cancel",
                headers={
                    "Authorization": f"Bearer {creds['api_key']}",
                    "Content-Type": "application/json",
                    "cal-api-version": "2024-08-13",
                },
                json={"cancellationReason": reason},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status not in (200, 201):
                    error_text = await resp.text()
                    logger.error(
                        f"[CAL] Cancellation failed {resp.status}: {error_text[:200]}"
                    )
                    return {"success": False, "message": error_text[:200]}

                logger.info(f"[CAL] \u2705 Booking cancelled: {booking_id}")
                return {"success": True, "message": "Cancelled successfully"}

    except Exception as e:
        logger.error(f"[CAL] cancel_booking error: {e}")
        return {"success": False, "message": str(e)[:200]}


# Alias for compatibility with old imports
create_booking = async_create_booking
