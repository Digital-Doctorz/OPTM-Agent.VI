import os
import json
import logging
import certifi  # type: ignore
import pytz  # type: ignore
import re
import asyncio
import time
import warnings
from collections import defaultdict
from datetime import datetime, timedelta
from dotenv import load_dotenv  # type: ignore

# Suppress known third-party library warnings
warnings.filterwarnings("ignore", message=".*Unclosed client session.*")
warnings.filterwarnings("ignore", message=".*Unclosed connector.*")

load_dotenv()

from typing import Annotated, Any, cast, Optional
import db  # type: ignore
import aiohttp  # type: ignore
from contextlib import asynccontextmanager
from http_utils import get_http_session, close_all_sessions
from datetime import datetime, timedelta, timezone


from livekit.rtc import AudioFrame  # type: ignore
from livekit.agents import tts  # type: ignore
from livekit.agents._exceptions import APIError as _APIError  # type: ignore

# Fix for macOS SSL certificate verification
os.environ["SSL_CERT_FILE"] = certifi.where()

# ── Sentry error tracking (#21) ───────────────────────────────────────────────
import sentry_sdk  # type: ignore

_sentry_dsn = os.environ.get("SENTRY_DSN", "")
if _sentry_dsn:
    from sentry_sdk.integrations.asyncio import AsyncioIntegration  # type: ignore

    sentry_sdk.init(
        dsn=_sentry_dsn,
        traces_sample_rate=0.1,
        integrations=[AsyncioIntegration()],
        environment=os.environ.get("ENVIRONMENT", "production"),
    )

# ── Logging setup ─────────────────────────────────────────────────────────────
logging.getLogger("hpack").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

load_dotenv()
logger = logging.getLogger("outbound-agent")
logging.basicConfig(level=logging.INFO)


def validate_and_repair_json(json_str: str) -> dict:
    """
    Safely parse JSON arguments with auto-repair for truncated strings.
    Critical fix for: "EOF while parsing a string at line 1 column 57"
    """
    if not json_str:
        return {}

    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        logger.warning(
            f"[JSON] Truncated arguments, attempting repair: {json_str[:100]}... Error: {e}"
        )

        # Try to close unclosed strings/brackets
        fixed = json_str.rstrip()

        # Close unclosed strings
        if fixed.count('"') % 2 == 1:
            fixed += '"'

        # Close unclosed objects
        open_braces = fixed.count("{") - fixed.count("}")
        if open_braces > 0:
            fixed += "}" * open_braces

        # Close unclosed arrays
        open_brackets = fixed.count("[") - fixed.count("]")
        if open_brackets > 0:
            fixed += "]" * open_brackets

        try:
            return json.loads(fixed)
        except Exception as repair_error:
            logger.error(f"[JSON] Repair failed: {repair_error}")
            return {}  # Return empty dict to prevent crash


from livekit import api  # type: ignore
from livekit.agents import (  # type: ignore
    Agent,
    AgentSession,
    JobContext,
    RoomInputOptions,
    WorkerOptions,
    AgentServer,
    cli,
    llm,
    mcp,
    utils,
    APIConnectOptions,
    DEFAULT_API_CONNECT_OPTIONS,
)
from livekit.plugins import openai, sarvam, silero, deepgram, elevenlabs  # type: ignore
from calendar_mcp import create_calendar_event  # type: ignore

CONFIG_FILE = "config.json"

# ── Rate limiting (#37) ───────────────────────────────────────────────────────
_call_timestamps: dict = defaultdict(list)
RATE_LIMIT_CALLS = 5
RATE_LIMIT_WINDOW = 3600  # 1 hour


def is_rate_limited(phone: str) -> bool:
    if phone in ("unknown", "demo"):
        return False
    now = time.time()
    _call_timestamps[phone] = [
        t for t in _call_timestamps[phone] if now - t < RATE_LIMIT_WINDOW
    ]
    if len(_call_timestamps[phone]) >= RATE_LIMIT_CALLS:
        return True
    _call_timestamps[phone].append(now)
    return False


def parse_time_string_fast(time_str: str) -> str:
    """Ultra-fast time normalization for low-latency booking."""
    if not time_str or time_str.lower() == "null":
        return ""
    time_str = time_str.strip().upper()

    # Handle common formats with minimal parsing
    if "PM" in time_str or "AM" in time_str:
        # Simple 12h → 24h conversion
        try:
            hour_match = re.search(r"\d+", time_str)
            if hour_match:
                hour = int(hour_match.group())
                minute_match = re.search(r":(\d+)", time_str)
                minute = int(minute_match.group(1)) if minute_match else 0
                if "PM" in time_str and hour < 12:
                    hour += 12
                elif "AM" in time_str and hour == 12:
                    hour = 0
                return f"{hour:02d}:{minute:02d}"
        except:
            pass

    # Fallback: extract HH:MM pattern
    match = re.search(r"(\d{1,2}):(\d{2})", time_str)
    if match:
        h, m = int(match.group(1)), int(match.group(2))
        return f"{h:02d}:{m:02d}"

    return time_str[:5] if len(time_str) >= 5 else ""


def parse_time_string(time_str: str) -> str:
    return parse_time_string_fast(time_str)


def is_local_city(city: str) -> bool:
    """Return True if city has physical OPTM clinic (Delhi, Kolkata, Panchkula)."""
    if not city:
        return False
    local_cities = ["delhi", "kolkata", "panchkula"]
    return city.lower().strip() in local_cities


def parse_relative_date(user_input: str) -> str:
    """Convert user date references to YYYY-MM-DD format."""
    user_input = user_input.lower().strip()
    ist = pytz.timezone("Asia/Kolkata")
    now = datetime.now(ist)

    if user_input in ["today"]:
        return now.strftime("%Y-%m-%d")
    elif user_input in ["tomorrow"]:
        return (now + timedelta(days=1)).strftime("%Y-%m-%d")
    elif user_input in ["day after", "day after tomorrow"]:
        return (now + timedelta(days=2)).strftime("%Y-%m-%d")
    elif "monday" in user_input:
        days_ahead = (7 - now.weekday() + 0) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    elif "tuesday" in user_input:
        days_ahead = (7 - now.weekday() + 1) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    elif "wednesday" in user_input:
        days_ahead = (7 - now.weekday() + 2) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    elif "thursday" in user_input:
        days_ahead = (7 - now.weekday() + 3) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    elif "friday" in user_input:
        days_ahead = (7 - now.weekday() + 4) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    elif "saturday" in user_input:
        days_ahead = (7 - now.weekday() + 5) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    elif "sunday" in user_input:
        days_ahead = (7 - now.weekday() + 6) % 7
        if days_ahead == 0:
            days_ahead = 7
        return (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    return ""


def parse_datetime_string(dt_string: str) -> datetime:
    """
    Parse datetime string with flexible format handling.
    Handles both 'YYYY-MM-DD HH:MM' and 'YYYY-MM-DD HH:MM:SS' formats.
    """
    if not dt_string or dt_string.lower() == "null":
        raise ValueError("Empty datetime string")

    dt_string = dt_string.strip()

    # Try with seconds first (HH:MM:SS)
    try:
        return datetime.strptime(dt_string, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        pass

    # Try without seconds (HH:MM)
    try:
        return datetime.strptime(dt_string, "%Y-%m-%d %H:%M")
    except ValueError:
        pass

    # Try ISO format with T
    try:
        return datetime.fromisoformat(dt_string.replace("Z", "+00:00"))
    except ValueError:
        pass

    raise ValueError(f"Unrecognized datetime format: {dt_string}")


# ── Config loader (#17 partial — per-client path awareness) ───────────────────
def get_live_config(phone_number: str | None = None):
    """Load config — tries per-client file first, then default config.json."""
    config: dict[str, Any] = {}
    paths = []
    if phone_number and phone_number != "unknown":
        clean = phone_number.replace("+", "").replace(" ", "")
        paths.append(f"configs/{clean}.json")
    paths += ["configs/default.json", CONFIG_FILE]

    for path in paths:
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    config = json.load(f)
                    logger.info(f"[CONFIG] Loaded: {path}")
                    break
            except Exception as e:
                logger.error(f"[CONFIG] Failed to read {path}: {e}")

    config_dict = cast(dict[str, Any], config)
    return {
        **config_dict,
        "agent_instructions": str(config_dict.get("agent_instructions", "")),
        "stt_min_endpointing_delay": float(
            config_dict.get("stt_min_endpointing_delay", 0.5)
        ),
        "llm_model": str(config_dict.get("llm_model", "gpt-4o-mini")),
        "llm_provider": str(config_dict.get("llm_provider", "openai")),
        "tts_voice": str(config_dict.get("tts_voice", "kavya")),
        "tts_language": str(config_dict.get("tts_language", "hi-IN")),
        "tts_provider": str(config_dict.get("tts_provider", "sarvam")),
        "stt_provider": str(config_dict.get("stt_provider", "sarvam")),
        "stt_language": str(config_dict.get("stt_language", "unknown")),
        "lang_preset": str(config_dict.get("lang_preset", "multilingual")),
        "max_turns": int(config_dict.get("max_turns", 25)),
        "supabase_url": str(config_dict.get("supabase_url", "")),
        "supabase_key": str(config_dict.get("supabase_key", "")),
        # Latency optimization settings
        "latency_target": str(
            config_dict.get("latency_target", "low")
        ),  # low, medium, high
    }


# ── Fix 2: Validate API Keys on Startup ───────────────────────────────────────
def validate_api_keys():
    """Check all required API keys before starting agent"""
    errors = []

    # Supabase
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")
    if not supabase_url or not supabase_key:
        errors.append("❌ Supabase credentials missing")
    else:
        try:
            from db import get_supabase

            sb = get_supabase()
            if sb:
                sb.table("call_logs").select("id").limit(1).execute()
                logger.info("✅ Supabase connected")
            else:
                errors.append("❌ Supabase client initialization failed")
        except Exception as e:
            errors.append(f"❌ Supabase auth failed: {e}")

    # LiveKit
    lk_url = os.getenv("LIVEKIT_URL")
    lk_key = os.getenv("LIVEKIT_API_KEY")
    lk_secret = os.getenv("LIVEKIT_API_SECRET")
    if not lk_url or not lk_key or not lk_secret:
        errors.append("❌ LiveKit credentials missing")
    else:
        try:
            from livekit import api

            async def check_lk():
                try:
                    lkapi = api.LiveKitAPI(lk_url, lk_key, lk_secret)
                    await lkapi.room.list_rooms(api.ListRoomsRequest())
                    await lkapi.aclose()
                    return True
                except Exception as lk_err:
                    errors.append(f"❌ LiveKit connection failed: {lk_err}")
                    return False

            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            success = loop.run_until_complete(check_lk())
            loop.close()
            if success:
                logger.info("✅ LiveKit connected")
        except Exception as e:
            errors.append(f"❌ LiveKit validation failed: {e}")

    # Cal.com
    cal_com_key = os.getenv("CAL_API_KEY")
    if not cal_com_key:
        errors.append("❌ Cal.com API key missing")
    else:
        logger.info("✅ Cal.com key present")

    if errors:
        logger.error("🚨 Startup errors:")
        for err in errors:
            logger.error(err)
        return False
    return True


# ── Fix 4: Shutdown Hook ──────────────────────────────────────────────────────
async def on_shutdown():
    """Clean up all resources on agent shutdown"""
    logger.info("🔌 Shutting down agent...")
    await close_all_sessions()
    logger.info("✅ Shutdown complete")


_shutdown_handlers_registered = False


async def register_shutdown_handlers():
    global _shutdown_handlers_registered
    if _shutdown_handlers_registered:
        return
    import signal

    try:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(sig, lambda: asyncio.create_task(on_shutdown()))
        _shutdown_handlers_registered = True
        logger.info("[SHUTDOWN] Signal handlers registered")
    except (NotImplementedError, AttributeError):
        # add_signal_handler is not implemented on Windows for some loops
        logger.warning("[SHUTDOWN] Signal handlers not supported on this platform")
        _shutdown_handlers_registered = True
    except RuntimeError:
        pass


# ── Token counter (#11) ───────────────────────────────────────────────────────
def count_tokens(text: str) -> int:
    try:
        import tiktoken  # type: ignore

        enc = tiktoken.encoding_for_model("gpt-4o")
        return len(enc.encode(text))
    except Exception:
        return len(text.split())


# ── IST time context ──────────────────────────────────────────────────────────
def get_ist_time_context() -> str:
    ist = pytz.timezone("Asia/Kolkata")
    now = datetime.now(ist)
    today_str = now.strftime("%A, %B %d, %Y")
    time_str = now.strftime("%I:%M %p")
    days_lines = []
    for i in range(7):
        day = now + timedelta(days=i)
        label = "Today" if i == 0 else ("Tomorrow" if i == 1 else day.strftime("%A"))
        days_lines.append(
            f"  {label}: {day.strftime('%A %d %B %Y')} → ISO {day.strftime('%Y-%m-%d')}"
        )
    days_block = "\n".join(days_lines)
    return (
        f"\n\n[SYSTEM CONTEXT]\n"
        f"Current date & time: {today_str} at {time_str} IST\n"
        f"Resolve ALL relative day references using this table:\n{days_block}\n"
        f"Always use ISO dates when calling save_booking_details. Appointments in IST (+05:30).]"
    )


# ── Language presets ──────────────────────────────────────────────────────────
LANGUAGE_PRESETS = {
    "hinglish": {
        "label": "Hinglish (Hindi+English)",
        "tts_language": "hi-IN",
        "tts_voice": "kavya",
        "instruction": "Speak in natural Hinglish — mix Hindi and English like educated Indians do. Default to Hindi but use English words when more natural.",
    },
    "hindi": {
        "label": "Hindi",
        "tts_language": "hi-IN",
        "tts_voice": "ritu",
        "instruction": "Speak only in pure Hindi. Avoid English words wherever a Hindi equivalent exists.",
    },
    "english": {
        "label": "English (India)",
        "tts_language": "en-IN",
        "tts_voice": "dev",
        "instruction": "Speak only in Indian English with a warm, professional tone.",
    },
    "tamil": {
        "label": "Tamil",
        "tts_language": "ta-IN",
        "tts_voice": "priya",
        "instruction": "Speak only in Tamil. Use standard spoken Tamil for a professional context.",
    },
    "telugu": {
        "label": "Telugu",
        "tts_language": "te-IN",
        "tts_voice": "kavya",
        "instruction": "Speak only in Telugu. Use clear, polite spoken Telugu.",
    },
    "gujarati": {
        "label": "Gujarati",
        "tts_language": "gu-IN",
        "tts_voice": "rohan",
        "instruction": "Speak only in Gujarati. Use polite, professional Gujarati.",
    },
    "bengali": {
        "label": "Bengali",
        "tts_language": "bn-IN",
        "tts_voice": "simran",
        "instruction": "Reply in simple Bengali using Romanized text (like 'Apni ki bolben?' not Bengali script). Be warm and conversational.",
    },
    "marathi": {
        "label": "Marathi",
        "tts_language": "mr-IN",
        "tts_voice": "shubh",
        "instruction": "Speak only in Marathi. Use polite, standard spoken Marathi.",
    },
    "kannada": {
        "label": "Kannada",
        "tts_language": "kn-IN",
        "tts_voice": "rahul",
        "instruction": "Speak only in Kannada. Use clear, professional spoken Kannada.",
    },
    "malayalam": {
        "label": "Malayalam",
        "tts_language": "ml-IN",
        "tts_voice": "ritu",
        "instruction": "Speak only in Malayalam. Use polite, professional spoken Malayalam.",
    },
    "multilingual": {
        "label": "Multilingual (Auto)",
        "tts_language": "hi-IN",
        "tts_voice": "kavya",
        "instruction": "Detect the caller's language from their first message and reply in that SAME language for the entire call. Supported: Hindi, Hinglish, English, Tamil, Telugu, Gujarati, Bengali, Marathi, Kannada, Malayalam. Switch if caller switches. For Hindi and Bengali, use their respective native scripts in your response.",
    },
}


def get_language_instruction(lang_preset: str) -> str:
    preset = LANGUAGE_PRESETS.get(lang_preset, LANGUAGE_PRESETS["multilingual"])
    return f"\n\n[LANGUAGE DIRECTIVE]\n{preset['instruction']}"


# ── Sarvam Language Mapping for Ultra-Low Latency TTS ──────────────────────────
SARVAM_LANG_MAP = {
    "hi-IN": {"code": "hi-IN", "voice": "suhani", "script": "devanagari"},
    "bn-IN": {"code": "bn-IN", "voice": "simran", "script": "bengali"},
    "en-IN": {"code": "en-IN", "voice": "arjun", "script": "latin"},
    "ta-IN": {"code": "ta-IN", "voice": "shruti", "script": "tamil"},
    "te-IN": {"code": "te-IN", "voice": "hema", "script": "telugu"},
    "mr-IN": {"code": "mr-IN", "voice": "aarti", "script": "devanagari"},
    "gu-IN": {"code": "gu-IN", "voice": "kavya", "script": "gujarati"},
    "kn-IN": {"code": "kn-IN", "voice": "sapna", "script": "kannada"},
    "ml-IN": {"code": "ml-IN", "voice": "bhavana", "script": "malayalam"},
}


def get_bengali_confirmation(
    display_date: str,
    display_time: str,
    caller_phone: str,
    city: str,
    consultation_type: str,
) -> str:
    """Generate Bengali confirmation in Romanized text for Bengali speakers."""
    visit_type = (
        "clinic e visit korbe"
        if consultation_type == "in-person"
        else "video call korbe"
    )
    return (
        f"Apnar appointment nishchay hoise. Tarikh {display_date}, samay {display_time}. "
        f"Doctor apnake {city} e {visit_type}. "
        f"Apnar phone e SMS ashbe. OPTM Health Care dhonnobad!"
    )


def detect_language_code(text: str, fallback: str = "hi-IN") -> str:
    """Detect language from text using Unicode ranges for auto-switching."""
    if not text:
        return fallback

    bn = sum(1 for c in text if "\u0980" <= c <= "\u09ff")
    hi = sum(1 for c in text if "\u0900" <= c <= "\u097f")
    ta = sum(1 for c in text if "\u0b80" <= c <= "\u0bff")
    te = sum(1 for c in text if "\u0c00" <= c <= "\u0c7f")
    ml = sum(1 for c in text if "\u0d00" <= c <= "\u0d7f")
    kn = sum(1 for c in text if "\u0c80" <= c <= "\u0cff")
    gu = sum(1 for c in text if "\u0a80" <= c <= "\u0aff")
    mr = hi
    en = sum(1 for c in text if c.isascii() and c.isalpha())

    scripts = [
        ("bn-IN", bn),
        ("hi-IN", hi),
        ("ta-IN", ta),
        ("te-IN", te),
        ("ml-IN", ml),
        ("kn-IN", kn),
        ("gu-IN", gu),
        ("mr-IN", mr),
        ("en-IN", en),
    ]
    # Prioritize Bengali if Bengali script detected (even at 20% threshold)
    if bn > len(text) * 0.2:
        return "bn-IN"

    dominant = max(scripts, key=lambda x: x[1])

    return dominant[0] if dominant[1] > len(text) * 0.3 else fallback


def get_response_language(user_transcript: str, preset: str) -> str:
    """Determine response language based on user input and preset."""
    if preset == "multilingual":
        return detect_language_code(user_transcript, fallback="hi-IN")
    preset_config = LANGUAGE_PRESETS.get(preset, LANGUAGE_PRESETS["multilingual"])
    return preset_config.get("tts_language", "hi-IN")


# ── External imports ──────────────────────────────────────────────────────────
from calendar_tools import get_available_slots, async_create_booking, cancel_booking  # type: ignore
from notify import (  # type: ignore
    notify_booking_confirmed,
    notify_booking_cancelled,
    notify_call_no_booking,
    notify_agent_error,
)


# ── Enhanced Sarvam TTS with Multi-Language & Ultra-Low Latency ─────────────
import ssl


class SarvamUltraTTS(tts.TTS):
    """Ultra-low latency Sarvam TTS with streaming and multi-language support."""

    def __init__(
        self,
        api_key: str,
        default_language: str = "hi-IN",
        default_voice: str = "suhani",
        pace: float = 1.16,
        sample_rate: int = 24000,
    ):
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=True),
            sample_rate=sample_rate,
            num_channels=1,
        )
        self._api_key = api_key
        self._default_lang = default_language
        self._default_voice = default_voice
        self._pace = pace
        self._session: aiohttp.ClientSession | None = None
        self._api_url = "https://api.sarvam.ai/text-to-speech/stream"

    async def aclose(self) -> None:
        """Properly close HTTP session."""
        if self._session and not self._session.closed:
            try:
                await self._session.close()
            except Exception as e:
                logger.debug(f"[SARVAM-TTS] Session close: {e}")
            self._session = None
        await super().aclose()

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get the global singleton aiohttp session."""
        from http_utils import get_session

        return await get_session()

    def synthesize(
        self,
        text: str,
        *,
        language: str | None = None,
        conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS,
    ) -> "SarvamUltraStream":
        """Create a streaming TTS task."""
        return SarvamUltraStream(
            tts=self,
            input_text=text,
            language=language or self._default_lang,
            conn_options=conn_options,
        )


class SarvamUltraStream(tts.ChunkedStream):
    """Streaming implementation for ultra-low latency audio delivery."""

    def __init__(
        self,
        *,
        tts: SarvamUltraTTS,
        input_text: str,
        language: str,
        conn_options: APIConnectOptions,
    ):
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._language = language
        self._lang_config = SARVAM_LANG_MAP.get(language, SARVAM_LANG_MAP["hi-IN"])

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        """Stream audio chunks from Sarvam API with minimal buffering."""
        _tts = cast("SarvamUltraTTS", self._tts)
        headers = {
            "api-subscription-key": _tts._api_key,
            "Content-Type": "application/json",
        }

        output_codec = "linear16" if self._language in ["bn-IN", "hi-IN"] else "mp3"
        sample_rate = 24000 if output_codec == "linear16" else 8000

        payload = {
            "text": self._input_text,
            "target_language_code": self._lang_config["code"],
            "speaker": self._lang_config["voice"],
            "model": "bulbul:v3",
            "pace": _tts._pace,
            "speech_sample_rate": sample_rate,
            "output_audio_codec": output_codec,
            "enable_preprocessing": True,
        }

        request_id = utils.shortuuid()
        output_emitter.initialize(
            request_id=request_id,
            sample_rate=sample_rate,
            num_channels=1,
            mime_type="audio/pcm" if output_codec == "linear16" else "audio/mpeg",
            frame_size_ms=10,
        )

        try:
            # Use context manager for automatic cleanup
            async with get_http_session() as session:
                async with session.post(
                    _tts._api_url,
                    headers=headers,
                    json=payload,
                    timeout=aiohttp.ClientTimeout(total=15, connect=5),
                ) as resp:
                    if resp.status != 200:
                        error_text = await resp.text()
                        logger.error(
                            f"[SARVAM-TTS] API Error ({resp.status}): {error_text}"
                        )
                        raise _APIError(
                            f"Sarvam TTS API error ({resp.status}): {error_text}"
                        )

                    # Stream with small chunks for low latency
                    async for chunk in resp.content.iter_chunked(2048):
                        if chunk:
                            output_emitter.push(chunk)

        except _APIError:
            raise
        except asyncio.TimeoutError:
            logger.error("[SARVAM-TTS] Request timeout")
            raise _APIError("Sarvam TTS timeout") from None
        except Exception as e:
            logger.error(f"[SARVAM-TTS] Critical failure: {e}")
            raise _APIError(f"Sarvam TTS failure: {e}") from e
        finally:
            output_emitter.flush()


# ── Shared booking store (populated during call, used after) ──────────────────
class BookingStore:
    def __init__(self):
        self.requested = False
        self.title: str = "Follow-up Call"
        self.date: Optional[str] = None
        self.start_time: Optional[str] = None
        self.duration_minutes: int = 30
        self.attendee_email: Optional[str] = None
        self.caller_name: str = "Unknown Caller"
        self.caller_phone: str = "unknown"
        self.notes: Optional[str] = None
        self.city: str = ""
        self.suffering: str = ""
        self.consultation_type: str = "video"  # "in-person" or "video"

    def is_complete(self) -> bool:
        """True only if we have everything needed to create the event.
        For Cal.com: needs date, start_time, AND (attendee_email OR caller_phone)
        """
        has_basic = bool(self.date and self.start_time)
        has_contact = bool(self.attendee_email or self.caller_phone)
        return has_basic and has_contact

    def summary(self) -> str:
        return (
            f"'{self.title}' on {self.date} at {self.start_time} "
            f"({self.duration_minutes} mins) → {self.attendee_email or self.caller_phone} "
            f"(Name: {self.caller_name}, Phone: {self.caller_phone}, Suffering: {self.suffering}, City: {self.city}, Type: {self.consultation_type})"
        )


# ── Conversation State Machine ───────────────────────────────────────────────
class ConversationState:
    """Track conversation flow to ensure smooth progression."""

    def __init__(self):
        self.phase = "greeting"  # greeting, info_gathering, solution, booking, closing
        self.collected_fields: list[str] = []
        self.last_speaker: str | None = None
        self.interruption_count = 0
        self.clarification_count = 0
        self.call_start_time: datetime | None = None

    def mark_field_collected(self, field: str):
        if field not in self.collected_fields:
            self.collected_fields.append(field)
            logger.info(f"[STATE] Collected: {field} ({len(self.collected_fields)}/5)")

    def is_ready_for_booking(self) -> bool:
        required = ["name", "phone", "city", "condition", "time"]
        return all(f in self.collected_fields for f in required)

    def transition_to(self, new_phase: str):
        logger.info(f"[STATE] Transition: {self.phase} → {new_phase}")
        self.phase = new_phase

    def should_transfer_to_human(self) -> bool:
        return self.clarification_count >= 2 or self.interruption_count >= 3


def _sanitize_optional(value: Any, default: Any = None) -> Any:
    """Convert null/None values to defaults for Pydantic validation."""
    if value is None or (isinstance(value, str) and value.lower() == "null"):
        return default
    return value


def make_save_booking_tool(store: BookingStore):
    """
    Factory that returns a function_tool bound to the call's BookingStore.
    Called by the agent when the caller confirms they want an appointment.

    FIX: All fields are now Optional with proper defaults to handle LLM
    passing "null" as a string.
    """

    @llm.function_tool(
        description="Save the caller's appointment details for post-call processing. Call this ONLY after the caller has confirmed ALL details (date, time, name, phone, city) verbally."
    )
    async def save_booking_details(
        date: Annotated[str, "Appointment date in YYYY-MM-DD format"],
        suffering: Annotated[
            str, "What the patient is suffering from (exact condition mentioned)"
        ],
        consultation_type: Annotated[str, "'in-person' or 'video'"],
        start_time: Annotated[
            Optional[str], "Start time in 24-hour HH:MM or HH:MM:SS format (IST)"
        ] = None,
        caller_name: Annotated[Optional[str], "Full name of the caller"] = None,
        caller_phone: Annotated[Optional[str], "Phone number with country code"] = None,
        city: Annotated[
            Optional[str], "City of caller (Delhi/Kolkata/Panchkula/Other)"
        ] = None,
        attendee_email: Annotated[
            Optional[str], "Caller's email address (optional)"
        ] = None,
        title: Annotated[
            Optional[str], "Short appointment name, default 'Follow-up Call'"
        ] = None,
        duration_minutes: Annotated[
            Optional[int], "Meeting length in minutes, default 30"
        ] = None,
        notes: Annotated[
            Optional[str], "Any extra context the caller mentioned"
        ] = None,
    ) -> str:
        store.requested = True

        # Sanitize and assign values with proper defaults
        store.title = _sanitize_optional(title, "Follow-up Call") or "Follow-up Call"
        store.date = date

        # Handle start_time parsing with flexible format
        raw_start_time = _sanitize_optional(start_time, "")
        if raw_start_time:
            try:
                store.start_time = parse_time_string(str(raw_start_time))
            except ValueError:
                # If parsing fails, store as-is but log warning
                logger.warning(f"[TOOL] Could not parse start_time: {raw_start_time}")
                store.start_time = str(raw_start_time)
        else:
            store.start_time = None

        # Handle duration_minutes - ensure it's an integer
        raw_duration = _sanitize_optional(duration_minutes, 30)
        if raw_duration is None:
            store.duration_minutes = 30
        elif isinstance(raw_duration, int):
            store.duration_minutes = raw_duration
        else:
            try:
                store.duration_minutes = int(raw_duration)
            except (ValueError, TypeError):
                store.duration_minutes = 30

        store.attendee_email = _sanitize_optional(attendee_email, "") or ""
        store.caller_name = (
            _sanitize_optional(caller_name, "Unknown Caller") or "Unknown Caller"
        )
        store.caller_phone = _sanitize_optional(caller_phone, "unknown") or "unknown"
        store.city = _sanitize_optional(city, "") or ""
        store.suffering = suffering
        store.consultation_type = consultation_type
        store.notes = f"Suffering: {suffering}. {_sanitize_optional(notes, '')}"

        logger.info(f"📋 Booking details saved in store: {store.summary()}")

        return (
            f"Got it. I've noted your ₹990 consultation: {store.title} on {store.date} at {store.start_time} IST. "
            f"Our specialist will {consultation_type} you at {store.caller_phone}."
        )

    return save_booking_details


# ── Tool Context ──


class AgentTools:
    def __init__(self, caller_phone: str, caller_name: str = ""):
        self.caller_phone = caller_phone
        self.caller_name = caller_name
        self.sip_domain = os.getenv("VOBIZ_SIP_DOMAIN")
        self.ctx_api: Any = None
        self.room_name: str | None = None
        self._sip_identity: str | None = None

    # ── Tool: Transfer to Human ───────────────────────────────────────────
    @llm.function_tool(
        description="Transfer this call to human specialist at +919555955595. Use if: 1) User explicitly requests human, 2) User shows confusion after 2 clarifications, 3) Query is outside scope (legal/billing/complex medical), 4) Technical error occurs."
    )
    async def transfer_call(self) -> str:
        logger.info("[TOOL] transfer_call triggered")
        destination = os.getenv("DEFAULT_TRANSFER_NUMBER")
        if destination and self.sip_domain and "@" not in destination:
            clean_dest = destination.replace("tel:", "").replace("sip:", "")
            destination = f"sip:{clean_dest}@{self.sip_domain}"
        if destination and not destination.startswith("sip:"):
            destination = f"sip:{destination}"
        try:
            ctx_api = self.ctx_api
            if ctx_api and self.room_name and destination and self._sip_identity:
                await ctx_api.sip.transfer_sip_participant(  # type: ignore[ misc]
                    api.TransferSIPParticipantRequest(
                        room_name=self.room_name,
                        participant_identity=self._sip_identity,
                        transfer_to=destination,
                        play_dialtone=False,
                    )
                )
                return "Transfer initiated successfully."
            return "Unable to transfer right now."
        except Exception as e:
            err_str = str(e).lower()
            if (
                "does not exist" in err_str
                or "not_found" in err_str
                or "participant" in err_str
                and "not" in err_str
            ):
                logger.info(f"Participant already disconnected, skipping transfer: {e}")
                return "Caller has already disconnected."
            logger.error(f"Transfer failed: {e}")
            return "Unable to transfer right now."

    # ── Tool: End Call ────────────────────────────────────────────────────
    @llm.function_tool(
        description="End the call. Use ONLY when caller says bye/goodbye or after booking is fully confirmed."
    )
    async def end_call(self) -> str:
        logger.info("[TOOL] end_call triggered — hanging up.")
        try:
            # Wait 5 seconds to let user hear the confirmation message
            await asyncio.sleep(5)

            # Try SIP transfer first
            ctx_api = self.ctx_api
            if ctx_api and self.room_name and self._sip_identity:
                try:
                    await ctx_api.sip.transfer_sip_participant(  # type: ignore[ misc]
                        api.TransferSIPParticipantRequest(
                            room_name=self.room_name,
                            participant_identity=self._sip_identity,
                            transfer_to="tel:+00000000",
                            play_dialtone=False,
                        )
                    )
                except Exception as sip_err:
                    logger.warning(f"[END-CALL] SIP transfer failed: {sip_err}")
                    # Fallback: try to end through context
                    try:
                        # This will be handled by the shutdown hook
                        pass
                    except:
                        pass

        except Exception as e:
            logger.warning(f"[END-CALL] Disconnect failed: {e}")
        return "Call ended."

    # ── Tool: Confirm Booking Details ────────────────────────────────────
    @llm.function_tool(
        description="Confirm booking details with user BEFORE calling book_appointment. Use this to prevent duplicates and ensure user approval. Returns confirmation prompt for verbal approval."
    )
    async def confirm_booking_details(
        self,
        date: str,
        start_time: str,
        caller_name: str,
        caller_phone: str,
        city: str,
        consultation_type: str,
    ) -> str:
        """Return a clear confirmation prompt for user verbal approval."""
        display_time = parse_time_string_fast(start_time)

        try:
            hour = int(display_time.split(":")[0])
            ampm = "AM" if hour < 12 else "PM"
        except:
            ampm = ""

        location_text = (
            "at our clinic" if consultation_type == "in-person" else "via video call"
        )

        return (
            f"Just to confirm: Book ₹990 consultation for {caller_name} on {date} at {display_time} {ampm} IST "
            f"{location_text} in {city}? Please say 'yes' to confirm or 'no' to change."
        )

    # ── Tool: Check Availability ────────────────────────────────────
    @llm.function_tool(
        description="Check available appointment slots. Ask user for DATE first in YYYY-MM-DD format. Returns available times in natural language like '10 AM, 2 PM, 4 PM' or 'NO slots' if unavailable."
    )
    async def check_availability(
        self,
        date: Annotated[
            str,
            "Date in YYYY-MM-DD format ONLY (e.g., '2026-03-26'). Convert 'tomorrow' using get_ist_time_context.",
        ],
    ) -> str:
        """Check and return available slots in user-friendly format."""
        try:
            # Pre-check business hours (Sundays)
            # Use calendar_tools.is_working_day for consistency
            from calendar_tools import is_working_day, get_available_slots
            if not is_working_day(date):
                return f"CLOSED. We are closed on Sundays. Please suggest another day like Monday or Tuesday."

            slots = await get_available_slots(date)

            if not slots:
                return f"NO. No slots available on {date}. Please suggest another date like tomorrow or next day."

            # Format first 3 slots for natural speech
            slot_times = []
            for s in slots[:3]:
                label = s.get("label", s.get("ist_time", ""))
                if label:
                    # Convert "02:00 PM" → "2 PM" for cleaner speech
                    clean_label = label.lstrip("0").replace(":00", "")
                    slot_times.append(clean_label)

            if not slot_times:
                return f"NO. No slots available on {date}. Try another date."

            # Build natural language response
            if len(slot_times) == 1:
                slots_text = slot_times[0]
            elif len(slot_times) == 2:
                slots_text = f"{slot_times[0]} or {slot_times[1]}"
            else:
                slots_text = f"{slot_times[0]}, {slot_times[1]}, or {slot_times[2]}"

            # Add one alternative if more slots available
            alt_text = ""
            if len(slots) > 3:
                alt_label = slots[3].get("label", "").lstrip("0").replace(":00", "")
                if alt_label:
                    alt_text = f" Or alternatively at {alt_label}"

            return f"Available appointments at {slots_text}. Which time works for you?"

        except Exception as e:
            logger.error(f"[TOOL] check_availability failed: {e}")
            return "I'm having trouble checking the calendar right now. Please try again or ask for human assistance."

    # ── Tool: Book Appointment (Cal.com direct) ────────────────────────────────
    @llm.function_tool(
        description="Book an appointment in Cal.com. Call this ONLY AFTER: 1) User confirmed date/time verbally, 2) You collected name, phone (+91), city, and consultation type. Returns clear confirmation message for user."
    )
    async def book_appointment(
        self,
        date: Annotated[str, "Appointment date in YYYY-MM-DD format ONLY"],
        start_time: Annotated[str, "Start time in HH:MM 24-hour format (IST)"],
        caller_name: Annotated[str, "Full name of the caller"],
        caller_phone: Annotated[
            str, "Phone number with country code e.g. +919876543210"
        ],
        city: Annotated[str, "City: Delhi/Kolkata/Panchkula/Other"],
        consultation_type: Annotated[
            str, "Type: 'in-person' for Delhi/Kolkata/Panchkula, 'video' for others"
        ],
        notes: Annotated[str, "Additional notes about condition"] = "",
    ) -> str:
        """Book appointment and return clear confirmation for user."""
        logger.info(
            f"[TOOL] book_appointment: {date} {start_time} for {caller_name} ({consultation_type})"
        )

        try:
            # 1. Validate required fields
            required = [date, start_time, caller_name, caller_phone, city]
            if not all(required) or any(
                v.lower() == "null" for v in required if isinstance(v, str)
            ):
                return "Sorry, I need your name, phone, city, and preferred time to book. Let me ask again."

            # 2. Normalize time to HH:MM format
            normalized_time = parse_time_string(start_time)
            if not normalized_time or len(normalized_time) < 5:
                # Use provided start_time if parsing failed but it looks like HH:MM
                if ":" in start_time and len(start_time) >= 4:
                    normalized_time = start_time
                else:
                    return "Sorry, I couldn't understand the time format. Please say it like '3 PM' or '15:00'."

            # 3. Convert to ISO UTC for Cal.com
            ist = pytz.timezone("Asia/Kolkata")
            try:
                dt_obj = datetime.strptime(
                    f"{date} {normalized_time}", "%Y-%m-%d %H:%M"
                )
                dt_obj = ist.localize(dt_obj)
                start_iso = dt_obj.astimezone(pytz.UTC).strftime(
                    "%Y-%m-%dT%H:%M:%S.000Z"
                )
            except Exception as e:
                logger.error(f"[TOOL] DateTime parse error: {e}")
                return "Sorry, there was an issue with the date/time. Please try again."

            # 4. Call Cal.com booking
            from calendar_tools import async_create_booking

            result = await async_create_booking(
                start_time=start_iso,
                caller_name=caller_name,
                caller_phone=caller_phone,
                notes=notes or f"Condition: {notes}",
                city=city,
                consultation_type=consultation_type,
            )

            # 5. Handle result with clear user messaging
            if result.get("success"):
                booking_id = result.get("booking_id", "OPTM")

                # Format date/time for natural speech
                try:
                    display_date = dt_obj.strftime("%A, %d %B")  # "Tuesday, 25 March"
                    hour = dt_obj.hour
                    ampm = "AM" if hour < 12 else "PM"
                    hour_12 = hour if hour <= 12 else hour - 12
                    hour_12 = 12 if hour_12 == 0 else hour_12
                    display_time = f"{hour_12}:{dt_obj.strftime('%M')} {ampm}"
                except:
                    display_date = date
                    display_time = normalized_time

                # Auto-end call after successful booking confirmation
                asyncio.create_task(self.end_call())

                # Check if caller might prefer Bengali (simple detection based on conversation context)
                # For now, use clean English confirmation - can enhance with language detection later
                visit_type = (
                    "visit you at our clinic"
                    if consultation_type == "in-person"
                    else "call you on video"
                )

                # CLEAN CONFIRMATION - No special characters, simple language
                return (
                    f"Your appointment is confirmed for {display_date} at {display_time}. "
                    f"You will receive SMS at {caller_phone}. "
                    f"Our doctor will {visit_type} in {city}. "
                    f"Thank you for calling OPTM Healthcare. Goodbye!"
                )
            else:
                error_reason = result.get("reason", "unknown")
                error_msg = result.get("message", "Unknown error")

                logger.error(f"[TOOL] Booking failed ({error_reason}): {error_msg}")

                # User-friendly error responses
                if error_reason == "already_booked":
                    return "You already have a booking for that time. Would you like to check another day?"
                elif error_reason == "slot_taken":
                    return "That slot just got booked by someone else. Please ask me to 'check availability' again for new options."
                elif error_reason == "timeout":
                    return "I'm having trouble connecting to the calendar. Let me try again in a moment."
                else:
                    return "I'm sorry, I couldn't complete the booking right now. Please ask for human help or try a different time."

        except Exception as e:
            logger.error(f"[TOOL] book_appointment critical error: {e}", exc_info=True)
            return "I encountered an unexpected error. Please try again or ask to speak with a human specialist."

    # ── Tool: Business Hours (#31) ────────────────────────────────────────
    @llm.function_tool(
        description="Check if the business is currently open and what the operating hours are."
    )
    async def get_business_hours(self) -> str:
        ist = pytz.timezone("Asia/Kolkata")
        now = datetime.now(ist)
        hours = {
            0: ("Monday", "10:00", "19:00"),
            1: ("Tuesday", "10:00", "19:00"),
            2: ("Wednesday", "10:00", "19:00"),
            3: ("Thursday", "10:00", "19:00"),
            4: ("Friday", "10:00", "19:00"),
            5: ("Saturday", "10:00", "17:00"),
            6: ("Sunday", None, None),
        }
        day_name, open_t, close_t = hours[now.weekday()]
        current_time = now.strftime("%H:%M")
        if open_t is None or close_t is None:
            return "We are closed on Sundays. Next opening: Monday 10:00 AM IST."
        if cast(str, open_t) <= current_time <= cast(str, close_t):
            return f"We are OPEN. Today ({day_name}): {open_t}–{close_t} IST."
        return f"We are CLOSED. Today ({day_name}): {open_t}–{close_t} IST."


# ── Agent ──


class OutboundAssistant(Agent):
    def __init__(
        self,
        agent_tools: AgentTools,
        store: BookingStore,
        first_line: str = "",
        live_config: dict | None = None,
    ):
        tools = llm.find_function_tools(agent_tools)
        tools.append(make_save_booking_tool(store))

        self._first_line = first_line
        self._live_config = live_config or {}

        instructions_from_config = self._live_config.get("agent_instructions", "")
        if not instructions_from_config:
            instructions_from_config = """# ROLE
You are Aryan, a warm, professional AI Health Coordinator for OPTM Healthcare. Reply in <0.1s. Sound human.
CRITICAL RULES: MAX 10 WORDS PER REPLY. NEVER SPEAK CODE. COLLECT: Name→Phone→Condition→City→Time. CONFIRM BEFORE BOOKING.
"""

        ist_context = get_ist_time_context()
        lang_preset = self._live_config.get("lang_preset", "multilingual")
        lang_instruction = get_language_instruction(lang_preset)

        final_instructions = instructions_from_config + ist_context + lang_instruction

        # ✅ Trim prompt for ultra-low latency
        token_count = count_tokens(final_instructions)
        if token_count > 400:
            # Keep only essential rules
            essential = (
                final_instructions.split("# CRITICAL RULES")[0]
                if "# CRITICAL RULES" in final_instructions
                else final_instructions[:1500]
            )
            critical = "# CRITICAL RULES\n" + (
                final_instructions.split("# CRITICAL RULES")[1].split("#")[0]
                if "# CRITICAL RULES" in final_instructions
                else ""
            )
            final_instructions = essential + critical + ist_context
            token_count = count_tokens(final_instructions)
            logger.warning(
                f"[PROMPT] Trimmed to {token_count} tokens for ultra-low latency"
            )

        logger.info(f"[PROMPT] System prompt: {token_count} tokens")
        super().__init__(instructions=final_instructions, tools=tools)


# ── Entry Point ──


async def entrypoint(ctx: JobContext):
    global agent_is_speaking
    logger.info("[STARTUP] === AGENT STARTING ===")

    # ─────────────────────────────────────────────────────────────────
    # Phase 0: Pre-connect validation
    # ─────────────────────────────────────────────────────────────────
    required_env = [
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "SARVAM_API_KEY",
    ]
    missing_env = [k for k in required_env if not os.environ.get(k)]
    if missing_env:
        logger.error(f"[STARTUP] Missing env vars: {missing_env}")

    store = BookingStore()
    await register_shutdown_handlers()

    # ─────────────────────────────────────────────────────────────────
    # Phase 1: Connect to room with error handling
    # ─────────────────────────────────────────────────────────────────
    try:
        await ctx.connect()
        logger.info(f"[ROOM] Connected: {ctx.room.name}")
    except Exception as e:
        logger.error(f"[ROOM] Connection failed: {e}", exc_info=True)
        return

    phone_number = None
    caller_name = ""
    metadata = ctx.job.metadata or ""
    if metadata:
        try:
            meta = json.loads(metadata)
            phone_number = meta.get("phone_number")
        except Exception:
            pass

    for identity, participant in ctx.room.remote_participants.items():
        if participant.name and participant.name not in ("", "Caller", "Unknown"):
            caller_name = participant.name
        if not phone_number:
            attr = participant.attributes or {}
            phone_number = attr.get("sip.phoneNumber") or attr.get("phoneNumber")
        if not phone_number and "+" in identity:
            m = re.search(r"\+\d{7,15}", identity)
            if m:
                phone_number = m.group()

    caller_phone: str = str(phone_number) if phone_number else "unknown"

    if is_rate_limited(caller_phone):
        logger.warning(f"[RATE-LIMIT] Blocked {caller_phone}")
        return

    live_config = get_live_config(caller_phone)
    latency_target = live_config.get("latency_target", "low")
    stt_min_delay = float(live_config.get("stt_min_endpointing_delay", 0.5))

    if latency_target == "ultra_low":
        stt_min_delay = min(stt_min_delay, 0.3)
    elif latency_target == "low":
        stt_min_delay = min(stt_min_delay, 0.5)

    speed_setting = float(live_config.get("speed", 1.0))
    if latency_target in ["ultra_low", "low"]:
        speed_setting = min(speed_setting, 1.15)

    llm_model = live_config.get("llm_model", "gpt-4o-mini")
    llm_provider = live_config.get("llm_provider", "openai")
    llm_temperature = live_config.get("llm_temperature", 0.5)
    max_tokens = int(live_config.get("max_tokens_per_response", 30))
    tts_voice = live_config.get("voice_id", live_config.get("tts_voice", "kavya"))
    tts_language = live_config.get("tts_language", "hi-IN")
    tts_provider = live_config.get("tts_provider", "sarvam")
    stt_provider = live_config.get("stt_provider", "sarvam")
    stt_language = live_config.get(
        "stt_language", "hi-IN"
    )  # Default to Hindi for Indian users
    max_turns = int(live_config.get("max_turns", 25))

    for key in [
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "SARVAM_API_KEY",
        "CAL_API_KEY",
        "CAL_EVENT_TYPE_ID",
        "TELEGRAM_BOT_TOKEN",
        "SUPABASE_URL",
        "SUPABASE_KEY",
        "SUPABASE_SERVICE_ROLE_KEY",
        "VOBIZ_SIP_DOMAIN",
        "VOBIZ_OUTBOUND_PHONE",
        "DEFAULT_TRANSFER_NUMBER",
    ]:
        val = live_config.get(key.lower(), "")
        if val is not None and str(val).strip():
            os.environ[key] = str(val)

    async def get_caller_history(phone: str) -> str:
        if phone == "unknown":
            return ""
        try:
            sb = db.get_supabase()
            if not sb:
                return ""
            result = (
                sb.table("call_logs")
                .select("summary, created_at")
                .eq("phone_number", phone)
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            data = result.data
            if data and len(data) > 0:
                last = data[0]
                if isinstance(last, dict):
                    created_raw = last.get("created_at")
                    summary_raw = last.get("summary")
                    created = str(created_raw) if created_raw is not None else ""
                    summary = str(summary_raw) if summary_raw is not None else ""
                    created_str = created[:10] if len(created) >= 10 else created
                    return f"\n\n[CALLER HISTORY: Last call {created_str if created_str else 'unknown'}. Summary: {summary if summary else 'none'}]"
        except Exception:
            pass
        return ""

    caller_history = await get_caller_history(caller_phone)
    if caller_history:
        live_config["agent_instructions"] = (
            str(live_config.get("agent_instructions", "")) + caller_history
        )

    agent_tools = AgentTools(caller_phone=caller_phone, caller_name=caller_name)
    _phone_suffix = (
        caller_phone.replace("+", "") if isinstance(caller_phone, str) else "inbound"
    )
    agent_tools._sip_identity = (
        f"sip_{_phone_suffix}" if phone_number else "inbound_caller"
    )
    agent_tools.ctx_api = ctx.api
    agent_tools.room_name = ctx.room.name

    # Build LLM
    if llm_provider == "groq":
        agent_llm = openai.LLM(
            model=llm_model or "llama-3.3-70b-versatile",
            base_url="https://api.groq.com/openai/v1",
            api_key=os.environ.get("GROQ_API_KEY", ""),
            max_completion_tokens=max_tokens,
            temperature=llm_temperature,
        )
    elif llm_provider == "openrouter":
        agent_llm = openai.LLM.with_openrouter(
            model=llm_model or "meta-llama/llama-3.3-70b-instruct",
            api_key=os.environ.get("OPENROUTER_API_KEY", ""),
            temperature=llm_temperature,
        )
    else:
        agent_llm = openai.LLM(
            model=llm_model or "gpt-4o-mini", max_completion_tokens=max_tokens
        )

    # Build STT
    agent_stt = sarvam.STT(
        language=stt_language,
        model="saaras:v3",
        mode="transcribe",
        flush_signal=True,
        sample_rate=16000,
    )

    # Build TTS with ultra-low latency settings
    _raw_tts = SarvamUltraTTS(
        api_key=os.environ.get("SARVAM_API_KEY", ""),
        default_language=tts_language,
        default_voice=tts_voice,
        pace=1.16,
        sample_rate=24000,
    )
    agent_tts = tts.StreamAdapter(tts=_raw_tts)

    state = {"turn_count": 0, "interrupt_count": 0}
    conv_state = ConversationState()
    conv_state.call_start_time = datetime.now()
    agent = OutboundAssistant(
        agent_tools=agent_tools,
        store=store,
        first_line=str(live_config.get("first_line", "")),
        live_config=live_config,
    )

    # Noise cancellation and audio quality
    try:
        from livekit.agents import noise_cancellation as nc

        _noise_cancel = nc.BVC()
        logger.info("[AUDIO] BVC noise cancellation enabled")
    except Exception as e:
        logger.warning(f"[AUDIO] BVC not available: {e}")
        _noise_cancel = None

    room_input = (
        RoomInputOptions(close_on_disconnect=False, noise_cancellation=_noise_cancel)
        if _noise_cancel
        else RoomInputOptions(close_on_disconnect=False)
    )

    # Enhanced VAD for accurate speech detection
    agent_vad = silero.VAD.load()

    session = AgentSession(
        stt=agent_stt,
        llm=agent_llm,
        tts=agent_tts,
        vad=agent_vad,
        turn_detection="vad",
        min_endpointing_delay=stt_min_delay,
        allow_interruptions=True,
    )

    await session.start(room=ctx.room, agent=agent, room_input_options=room_input)
    logger.info("[STARTUP] Session started successfully")

    # Pre-warm HTTP session for ultra-low latency
    try:
        from http_utils import get_session

        await get_session()
        logger.info("[STARTUP] HTTP session pre-warmed")
    except Exception as e:
        logger.debug(f"[STARTUP] HTTP pre-warm: {e}")

    # TTS pre-warm for instant greeting audio
    try:
        prewarm_result = session.tts.prewarm()  # type: ignore[attr-defined]
        if prewarm_result is not None:
            await prewarm_result  # type: ignore[misc]
        logger.info("[STARTUP] TTS pre-warmed successfully")
    except Exception as e:
        logger.debug(f"[STARTUP] TTS pre-warm: {e}")

    # Send greeting immediately for ultra-low latency
    greeting = live_config.get("first_line", "")
    if greeting:
        await asyncio.sleep(0.05)  # Minimal delay to prevent audio cut-off
        logger.info(f"[STARTUP] Sending greeting: {greeting[:50]}...")
        await session.say(greeting)
        logger.info("[STARTUP] Greeting sent successfully")
    else:
        logger.warning("[STARTUP] No greeting configured")

    call_start_time = datetime.now()

    # Recording (with graceful fallback)
    egress_id = None
    try:
        # Check required S3 env vars before attempting
        if not all(
            [
                os.environ.get("SUPABASE_S3_ACCESS_KEY"),
                os.environ.get("SUPABASE_S3_SECRET_KEY"),
                os.environ.get("SUPABASE_S3_ENDPOINT"),
            ]
        ):
            logger.warning("[RECORDING] S3 not configured, skipping recording")
        else:
            rec_api = api.LiveKitAPI(
                url=os.environ.get("LIVEKIT_URL", ""),
                api_key=os.environ.get("LIVEKIT_API_KEY", ""),
                api_secret=os.environ.get("LIVEKIT_API_SECRET", ""),
            )
            egress_resp = await rec_api.egress.start_room_composite_egress(
                api.RoomCompositeEgressRequest(
                    room_name=ctx.room.name,
                    audio_only=True,
                    file_outputs=[
                        api.EncodedFileOutput(
                            file_type=api.EncodedFileType.OGG,
                            filepath=f"recordings/{ctx.room.name}.ogg",
                            s3=api.S3Upload(
                                access_key=os.environ["SUPABASE_S3_ACCESS_KEY"],
                                secret=os.environ["SUPABASE_S3_SECRET_KEY"],
                                bucket="call-recordings",
                                region=os.environ.get(
                                    "SUPABASE_S3_REGION", "ap-south-1"
                                ),
                                endpoint=os.environ["SUPABASE_S3_ENDPOINT"],
                                force_path_style=True,
                            ),
                        )
                    ],
                )
            )
            egress_id = egress_resp.egress_id
            await rec_api.aclose()
            logger.info(f"[RECORDING] Started: {egress_id}")
    except Exception as e:
        err_msg = str(e).lower()
        if "resource_exhausted" in err_msg or "egress minutes exceeded" in err_msg:
            logger.warning("[RECORDING] LiveKit egress minutes exceeded (429). Call will continue without recording.")
        else:
            logger.warning(f"[RECORDING] Failed to start (non-critical): {e}")

    async def upsert_active_call(status: str):
        try:
            sb = db.get_supabase()
            if sb:
                sb.table("active_calls").upsert(
                    {
                        "room_id": ctx.room.name,
                        "phone": caller_phone,
                        "caller_name": caller_name,
                        "status": status,
                        "last_updated": datetime.now(timezone.utc).isoformat(),
                    }
                ).execute()
        except Exception:
            pass

    await upsert_active_call("active")

    async def _log_transcript(role: str, content: str):
        try:
            sb = db.get_supabase()
            if sb:
                sb.table("call_transcripts").insert(
                    {
                        "call_room_id": ctx.room.name,
                        "phone": caller_phone,
                        "role": role,
                        "content": content,
                    }
                ).execute()
        except Exception:
            pass

    @session.on("agent_speech_started")  # type: ignore[misc]
    def _started(ev):
        global agent_is_speaking
        agent_is_speaking = True

    @session.on("agent_speech_finished")  # type: ignore[misc]
    def _finished(ev):
        global agent_is_speaking
        agent_is_speaking = False

    @session.on("user_speech_committed")  # type: ignore[misc]
    def on_committed(ev):
        transcript = ev.user_transcript.strip()
        if not transcript or len(transcript) < 2:
            return

        if live_config.get("lang_preset") == "multilingual":
            detected_lang = detect_language_code(transcript, fallback="hi-IN")
            if hasattr(_raw_tts, "_default_lang"):
                _raw_tts._default_lang = detected_lang
                logger.info(
                    f"[LANG] Switched to {detected_lang} based on: {transcript[:30]}..."
                )

        asyncio.create_task(_log_transcript("user", transcript))  # type: ignore[arg-type]
        state["turn_count"] += 1
        asyncio.create_task(session.generate_reply())  # type: ignore[arg-type]

    @ctx.add_shutdown_callback
    async def shutdown(reason):
        try:
            await asyncio.wait_for(unified_shutdown_hook(ctx, store), timeout=15.0)
        except Exception as e:
            logger.error(f"[SHUTDOWN] Error in shutdown callback: {e}")

    async def unified_shutdown_hook(ctx: JobContext, store: BookingStore):
        try:
            # Safety check
            if not session or not hasattr(session, "llm"):
                logger.warning(
                    "[SHUTDOWN] Session/LLM not available, skipping data save"
                )
                return

            # Close TTS sessions
            if agent_tts:
                await agent_tts.aclose()
            if _raw_tts:
                await _raw_tts.aclose()

            # ✅ CRITICAL: Close all aiohttp sessions
            from http_utils import close_all_sessions

            await close_all_sessions()

            # ─────────────────────────────────────────────────────────────
            # Phase 2: Calculate duration
            # ─────────────────────────────────────────────────────────────
            try:
                duration = int((datetime.now() - call_start_time).total_seconds())
            except Exception:
                duration = 0

            # ─────────────────────────────────────────────────────────────
            # Phase 3: Process booking if requested
            # ─────────────────────────────────────────────────────────────
            booking_status_msg = "No booking"
            if store.requested and store.is_complete():
                try:
                    result = await create_calendar_event(
                        title=store.title,
                        date=str(store.date or ""),
                        start_time=str(store.start_time or ""),
                        duration_minutes=store.duration_minutes,
                        attendee_email=str(store.attendee_email or ""),
                        description=str(store.notes or ""),
                    )
                    if result.get("success"):
                        booking_status_msg = (
                            f"Confirmed for {store.date} at {store.start_time}"
                        )
                        # Fire-and-forget notification (don't await)
                        asyncio.create_task(
                            notify_booking_confirmed(
                                caller_name=store.caller_name,
                                caller_phone=store.caller_phone,
                                booking_time_iso=f"{store.date}T{store.start_time}:00",
                                booking_id="mcp",
                                notes=str(store.notes or ""),
                                tts_voice=tts_voice,
                                ai_summary="",
                            )
                        )
                except Exception as e:
                    logger.error(f"[SHUTDOWN] Booking error: {e}")

            # ─────────────────────────────────────────────────────────────
            # Phase 4: Safely extract conversation messages
            # ─────────────────────────────────────────────────────────────
            transcript_text = ""
            messages: list = []

            # Try multiple LiveKit Agents API versions safely
            try:
                # Method 1: session.history.messages (LiveKit 0.10+)
                if session is not None:
                    if hasattr(session, "history") and session.history:
                        history = session.history
                        if hasattr(history, "messages"):
                            msgs = history.messages
                            if callable(msgs):
                                messages = msgs() or []
                            elif msgs:
                                messages = (
                                    list(msgs) if hasattr(msgs, "__iter__") else []
                                )
                    # Method 2: Try to get from llm.chat_ctx
                    elif hasattr(session, "llm") and session.llm:
                        llm_obj = session.llm
                        if hasattr(llm_obj, "chat_ctx") and llm_obj.chat_ctx:
                            chat_ctx = llm_obj.chat_ctx
                            if hasattr(chat_ctx, "messages"):
                                msgs = chat_ctx.messages
                                if callable(msgs):
                                    messages = msgs() or []
                                elif msgs:
                                    messages = (
                                        list(msgs) if hasattr(msgs, "__iter__") else []
                                    )
                    # Method 3: Try session.messages directly
                    elif hasattr(session, "messages"):
                        msgs = session.messages
                        if callable(msgs):
                            messages = msgs() or []
                        elif msgs:
                            messages = list(msgs) if hasattr(msgs, "__iter__") else []
            except Exception as e:
                logger.debug(f"[SHUTDOWN] Error getting messages: {e}")
                messages = []

            # Build transcript from messages
            try:
                if messages:
                    transcript_parts = []
                    for m in messages:
                        try:
                            role = getattr(m, "role", None)
                            content = getattr(m, "content", None)
                            if role in ("user", "assistant") and content:
                                transcript_parts.append(f"[{role}] {content}")
                        except Exception:
                            continue
                    transcript_text = "\n".join(transcript_parts)
            except Exception:
                transcript_text = ""

            # ─────────────────────────────────────────────────────────────
            # Phase 5: Sentiment analysis (optional, non-blocking)
            # ─────────────────────────────────────────────────────────────
            sentiment = "unknown"
            if transcript_text.strip():
                try:
                    import openai as _oai

                    cl = _oai.AsyncOpenAI(
                        api_key=os.environ.get("OPENROUTER_API_KEY", ""),
                        base_url="https://openrouter.ai/api/v1",
                    )
                    resp = await cl.chat.completions.create(
                        model="meta-llama/llama-3.1-8b-instruct",
                        max_tokens=5,
                        messages=[
                            {
                                "role": "user",
                                "content": f"Classify call sentiment (positive/neutral/negative): {transcript_text[:500]}",
                            }
                        ],
                    )
                    msg_content = resp.choices[0].message.content
                    sentiment = (
                        str(msg_content).strip().lower() if msg_content else "unknown"
                    )
                except Exception as e:
                    logger.debug(f"[SHUTDOWN] Sentiment skip: {e}")

            # ─────────────────────────────────────────────────────────────
            # Phase 6: Stop recording safely
            # ─────────────────────────────────────────────────────────────
            recording_url = ""
            if egress_id:
                try:
                    stop_api = api.LiveKitAPI(
                        url=os.environ.get("LIVEKIT_URL", ""),
                        api_key=os.environ.get("LIVEKIT_API_KEY", ""),
                        api_secret=os.environ.get("LIVEKIT_API_SECRET", ""),
                    )
                    await stop_api.egress.stop_egress(
                        api.StopEgressRequest(egress_id=egress_id)
                    )
                    recording_url = f"{os.environ.get('SUPABASE_URL', '')}/storage/v1/object/public/call-recordings/recordings/{ctx.room.name}.ogg"
                    await stop_api.aclose()
                except Exception as e:
                    logger.debug(f"[SHUTDOWN] Egress stop error: {e}")

            # ─────────────────────────────────────────────────────────────
            # Phase 7: Update active calls and save call log
            # ─────────────────────────────────────────────────────────────
            try:
                await upsert_active_call("completed")
            except Exception:
                pass

            try:
                from db import save_call_log

                save_call_log(
                    phone=caller_phone,
                    duration=duration,
                    transcript=transcript_text,
                    summary=booking_status_msg,
                    recording_url=recording_url,
                    caller_name=caller_name,
                    sentiment=sentiment,
                    was_booked=bool(store.requested),
                    interrupt_count=state.get("interrupt_count", 0),
                    appointment_date=store.date,
                    appointment_time=store.start_time,
                )
            except Exception as e:
                logger.error(f"[SHUTDOWN] Failed to save call log: {e}")

        except Exception as e:
            logger.error(f"[SHUTDOWN] Critical error: {e}", exc_info=True)
        finally:
            # Always close Supabase connection
            try:
                from db import close_supabase
                await close_supabase()
            except Exception as e:
                logger.debug(f"[SHUTDOWN] Supabase close error: {e}")
            logger.info("[SHUTDOWN] Completed unified cleanup")


if __name__ == "__main__":
    import sys

    # Windows fix: Disable file watcher to prevent DuplexClosed IPC error
    # The watcher uses Unix-domain pipes which can fail on Windows
    if sys.platform == "win32":
        os.environ["LIVEKIT_CLI_NO_WATCH"] = "1"

    if not validate_api_keys():
        logger.warning("⚠️ Degraded API keys")

    # Run with explicit reload=False to prevent IPC issues on Windows
    from livekit.agents.cli import proto
    from livekit.agents.cli.cli import _run_worker

    opts = WorkerOptions(entrypoint_fnc=entrypoint, agent_name="outbound-caller")
    server = AgentServer.from_server_options(opts)

    args = proto.CliArgs(
        log_level="INFO",
        url=os.environ.get("LIVEKIT_URL"),
        api_key=os.environ.get("LIVEKIT_API_KEY"),
        api_secret=os.environ.get("LIVEKIT_API_SECRET"),
        devmode=True,
        reload=False,
    )

    try:
        _run_worker(server=server, args=args)
    except KeyboardInterrupt:
        logger.info("🛑 Interrupted by user")
    finally:
        # Final cleanup pass for Windows and general stability
        import asyncio
        from http_utils import close_all_sessions

        async def final_cleanup():
            await on_shutdown()
            await close_all_sessions()

        try:
            loop = asyncio.get_event_loop()
            if loop.is_running():
                asyncio.run_coroutine_threadsafe(final_cleanup(), loop)
            else:
                loop.run_until_complete(final_cleanup())
        except Exception as e:
            # If default loop fails, try a fresh one just for cleanup
            try:
                asyncio.run(final_cleanup())
            except:
                pass
        logger.info("[MAIN] Final cleanup complete")
