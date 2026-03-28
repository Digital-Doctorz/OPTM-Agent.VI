import os
import time
import logging
from supabase import create_client, Client
from dotenv import load_dotenv
load_dotenv()

logger = logging.getLogger("db")

# ─── Columns added by supabase_migration_v2.sql ───────────────────────────────
# If the migration hasn't been run yet, these columns won't exist.
# We detect PGRST204 (schema cache miss) and retry with just base columns.
# ─── Columns added by migrations ─────────────────────────────────────────────
_ANALYTICS_COLUMNS = {
    "sentiment",
    "was_booked",
    "interrupt_count",
    "estimated_cost_usd",
    "call_date",
    "call_hour",
    "call_day_of_week",
    "appointment_date",
    "appointment_time",
    "audio_codec",
    "tts_voice",
    "caller_email",
    "user_id",
}
_BASE_COLUMNS = {
    "phone_number",
    "duration_seconds",
    "transcript",
    "summary",
    "recording_url",
    "caller_name",
}

# ─── Retry helper ─────────────────────────────────────────────────────────────
_MAX_RETRIES = 3
_RETRY_DELAYS = [1.0, 2.0, 4.0]  # seconds — covers transient SSL 525 errors


def _is_retryable(err_str: str) -> bool:
    """True if the error is a transient network or SSL failure worth retrying."""
    transient = ("525", "ssl", "timeout", "connection", "network", "502", "503", "504")
    el = err_str.lower()
    return any(k in el for k in transient)


def _is_schema_error(err_str: str) -> bool:
    """True if Supabase returned PGRST204 — column not found in schema cache."""
    return "PGRST204" in err_str or "schema cache" in err_str.lower()


# ─── Client ───────────────────────────────────────────────────────────────────
_supabase_client: Client | None = None


def reset_supabase():
    """Clear the cached Supabase client so it can be re-initialized with new keys."""
    global _supabase_client
    _supabase_client = None
    logger.info("[DB] Supabase client reset (will re-initialize on next call)")


def get_supabase() -> Client | None:
    global _supabase_client
    
    # Reload environment to pick up any changes in .env
    load_dotenv(override=True)
    
    url = os.environ.get("SUPABASE_URL", "")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    anon_key = os.environ.get("SUPABASE_KEY", "")

    # If the client exists but the keys in environment have changed, reset it
    # (Simple check: compare URL and a prefix of the key)
    # For now, we'll just respect the singleton unless reset_supabase() is called.

    if _supabase_client is not None:
        return _supabase_client

    # ── Fallback to config.json if environment is missing ─────────────────────
    if not url or (not service_role_key and not anon_key):
        config_path = "config.json"
        if os.path.exists(config_path):
            try:
                import json
                with open(config_path, "r") as f:
                    cfg = json.load(f)
                    url = url or cfg.get("supabase_url", "")
                    service_role_key = service_role_key or cfg.get("supabase_service_role_key", "")
                    anon_key = anon_key or cfg.get("supabase_key", "")
                    if url:
                        logger.info(f"[DB] Config fallback loaded from {config_path}")
            except Exception as e:
                logger.error(f"[DB] Failed to read fallback {config_path}: {e}")

    key = service_role_key or anon_key
    if not url or not key:
        logger.error(
            f"[DB] Supabase credentials MISSING! URL={bool(url)}, Key={bool(key)}"
        )
        return None

    try:
        # Debug logging (masked keys)
        key_prefix = key[:10] + "..." if len(key) > 10 else "N/A"
        _supabase_client = create_client(url, key)
        key_type = "service_role" if service_role_key else "anon"
        logger.info(f"[DB] Supabase client created. Type={key_type}, URL={url}, KeyPrefix={key_prefix}")
        return _supabase_client
    except Exception as e:
        logger.error(f"[DB] Failed to create Supabase client: {e}")
        _supabase_client = None
        return None


async def close_supabase():
    """Close the Supabase client and release resources asynchronously."""
    global _supabase_client
    if _supabase_client is not None:
        try:
            # Most modern Supabase clients have aclose() or work via aiohttp
            if hasattr(_supabase_client, "aclose"):
                await _supabase_client.aclose()
            elif hasattr(_supabase_client, "close"):
                if asyncio.iscoroutinefunction(_supabase_client.close):
                    await _supabase_client.close()
                else:
                    _supabase_client.close()
            logger.info("[DB] Supabase client closed")
        except Exception as e:
            logger.debug(f"[DB] Error closing Supabase client: {e}")
        finally:
            _supabase_client = None


def save_call_log(
    phone: str,
    duration: int,
    transcript: str,
    summary: str = "",
    recording_url: str = "",
    caller_name: str = "",
    sentiment: str = "unknown",
    estimated_cost_usd: float | None = None,
    call_date: str | None = None,
    call_hour: int | None = None,
    call_day_of_week: str | None = None,
    was_booked: bool = False,
    interrupt_count: int = 0,
    appointment_date: str | None = None,
    appointment_time: str | None = None,
    audio_codec: str | None = None,
    tts_voice: str | None = None,
    caller_email: str | None = None,
    user_id: str | None = None,
) -> dict:
    """
    Insert a call log into Supabase.

    Strategy:
    1. Try with all columns (including analytics columns from migration_v2).
    2. If PGRST204 (column not in schema cache — migration not yet run),
       retry with only the base columns so the call is never silently lost.
    3. Retry up to 3× on transient SSL/network errors with exponential backoff.
    """
    url = os.environ.get("SUPABASE_URL", "")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    anon_key = os.environ.get("SUPABASE_KEY", "")

    if not url or (not service_role_key and not anon_key):
        logger.info(f"Supabase not configured. Local log → {phone} {duration}s")
        return {"success": False, "message": "Supabase not configured"}

    supabase = get_supabase()
    if not supabase:
        return {"success": False, "message": "Supabase client failed"}

    # Build full payload
    full_data: dict = {
        "phone_number": phone,
        "duration_seconds": duration,
        "transcript": transcript,
        "summary": summary,
        "sentiment": sentiment,
        "was_booked": was_booked,
        "interrupt_count": interrupt_count,
    }
    if recording_url:
        full_data["recording_url"] = recording_url
    if caller_name:
        full_data["caller_name"] = caller_name
    if estimated_cost_usd is not None:
        full_data["estimated_cost_usd"] = estimated_cost_usd
    if call_date:
        full_data["call_date"] = call_date
    if call_hour is not None:
        full_data["call_hour"] = call_hour
    if call_day_of_week:
        full_data["call_day_of_week"] = call_day_of_week
    if appointment_date:
        full_data["appointment_date"] = appointment_date
    if appointment_time:
        full_data["appointment_time"] = appointment_time
    if audio_codec:
        full_data["audio_codec"] = audio_codec
    if tts_voice:
        full_data["tts_voice"] = tts_voice
    if caller_email:
        full_data["caller_email"] = caller_email
    if user_id:
        full_data["user_id"] = user_id

    # Base-only payload (fallback if migration not run)
    base_data: dict = {
        k: v for k, v in full_data.items() if k not in _ANALYTICS_COLUMNS
    }

    def _try_insert(data: dict, label: str) -> dict:
        for attempt in range(_MAX_RETRIES):
            try:
                # Re-fetch client in case it was reset after a 401
                client = get_supabase()
                if not client:
                    raise RuntimeError("Supabase client not available")
                
                res = client.table("call_logs").insert(data).execute()
                logger.info(f"Saved call log for {phone} ({label})")
                return {"success": True, "data": res.data}
            except Exception as e:
                err = str(e)
                if "401" in err or "Auth failure" in err or "Invalid API key" in err:
                    logger.error(f"[DB] Auth failure (401) detected. Resetting client. Error: {err[:200]}")
                    reset_supabase()
                
                if _is_schema_error(err):
                    # Column missing — propagate so caller can retry with base
                    raise RuntimeError("SCHEMA_ERROR:" + err)
                if _is_retryable(err) and attempt < _MAX_RETRIES - 1:
                    delay = _RETRY_DELAYS[attempt]
                    logger.warning(
                        f"Transient error (attempt {attempt + 1}), retrying in {delay}s: {err[:80]}"
                    )
                    time.sleep(delay)
                    continue
                logger.error(f"Failed to save call log ({label}): {e}")
                return {"success": False, "message": err}
        return {"success": False, "message": "Max retries exceeded"}

    # Attempt 1: full payload
    try:
        return _try_insert(full_data, "full")
    except RuntimeError as e:
        err = str(e)
        if "SCHEMA_ERROR" in err:
            # Migration not run yet — fall back to base columns only
            logger.warning(
                "Analytics columns missing (run supabase_migration_v2.sql). "
                "Falling back to base columns for this call log."
            )
            return _try_insert(base_data, "base-fallback")
        raise


# ─── fetch_call_logs ──────────────────────────────────────────────────────────


def fetch_call_logs(limit: int = 50) -> list:
    supabase = get_supabase()
    if not supabase:
        return []
    for attempt in range(_MAX_RETRIES):
        try:
            res = (
                supabase.table("call_logs")
                .select("*")
                .order("created_at", desc=True)
                .limit(limit)
                .execute()
            )
            return res.data
        except Exception as e:
            if _is_retryable(str(e)) and attempt < _MAX_RETRIES - 1:
                time.sleep(_RETRY_DELAYS[attempt])
                continue
            logger.error(f"Failed to fetch call logs: {e}")
            return []
    return []


# ─── fetch_bookings ───────────────────────────────────────────────────────────


def fetch_bookings() -> list:
    supabase = get_supabase()
    if not supabase:
        return []
    try:
        res = (
            supabase.table("call_logs")
            .select(
                "id, phone_number, caller_name, summary, created_at, appointment_date, appointment_time, was_booked, sentiment, interrupt_count"
            )
            .not_.is_("appointment_date", "null")
            .order("appointment_date", desc=True)
            .limit(200)
            .execute()
        )
        return res.data
    except Exception as e:
        logger.error(f"Failed to fetch bookings: {e}")
        return []


# ─── fetch_stats ──────────────────────────────────────────────────────────────


def fetch_stats() -> dict:
    _empty = {
        "total_calls": 0,
        "total_bookings": 0,
        "avg_duration": 0,
        "booking_rate": 0,
    }
    supabase = get_supabase()
    if not supabase:
        return _empty
    try:
        rows = (
            supabase.table("call_logs")
            .select("duration_seconds, summary, was_booked")
            .execute()
        ).data or []
        total = len(rows)
        bookings = sum(
            1
            for r in rows
            if r.get("was_booked") or "Confirmed" in (r.get("summary") or "")
        )
        durations = [r["duration_seconds"] for r in rows if r.get("duration_seconds")]
        avg_dur = round(sum(durations) / len(durations)) if durations else 0
        rate = round((bookings / total) * 100) if total else 0
        return {
            "total_calls": total,
            "total_bookings": bookings,
            "avg_duration": avg_dur,
            "booking_rate": rate,
        }
    except Exception as e:
        logger.error(f"Failed to fetch stats: {e}")
        return _empty


def fetch_contacts() -> list:
    """Fetch unique contacts grouped by phone number with call stats."""
    supabase = get_supabase()
    if not supabase:
        return []
    try:
        res = (
            supabase.table("call_logs")
            .select("phone_number, caller_name, created_at, was_booked, summary")
            .order("created_at", desc=True)
            .execute()
        )
        rows = res.data or []
        contacts = {}
        for r in rows:
            phone = r["phone_number"]
            if phone not in contacts:
                contacts[phone] = {
                    "id": str(r.get("id") or phone),  # Use first record's ID or phone
                    "phone_number": phone,
                    "caller_name": r.get("caller_name") or "Anonymous",
                    "total_calls": 0,
                    "last_seen": r["created_at"],
                    "is_booked": False,
                }
            contacts[phone]["total_calls"] += 1
            if r.get("was_booked") or "Confirmed" in (r.get("summary") or ""):
                contacts[phone]["is_booked"] = True
        return sorted(
            list(contacts.values()), key=lambda x: x["last_seen"], reverse=True
        )
    except Exception as e:
        logger.error(f"Failed to fetch contacts: {e}")
        return []


def fetch_active_calls() -> list:
    """Fetch calls currently in progress."""
    supabase = get_supabase()
    if not supabase:
        return []
    try:
        res = (
            supabase.table("active_calls")
            .select("*")
            .eq("status", "active")
            .order("last_updated", desc=True)
            .execute()
        )
        return res.data or []
    except Exception as e:
        logger.error(f"Failed to fetch active calls: {e}")
        return []


def check_existing_booking(phone: str, appointment_time: str) -> bool:
    """
    Check if a booking already exists for this phone number and time.
    appointment_time: ISO format string or YYYY-MM-DDTHH:MM
    """
    supabase = get_supabase()
    if not supabase:
        return False
    try:
        # Normalize phone and time for comparison
        clean_phone = phone.replace(" ", "").replace("-", "")
        res = (
            supabase.table("call_logs")
            .select("id")
            .eq("phone_number", clean_phone)
            .eq("appointment_time", appointment_time)
            .limit(1)
            .execute()
        )
        return len(res.data) > 0
    except Exception as e:
        logger.error(f"Error checking existing booking: {e}")
        return False

