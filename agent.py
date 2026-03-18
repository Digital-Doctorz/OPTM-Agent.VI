"""
OPTM Healthcare Voice Receptionist Agent
=========================================
AI-powered voice receptionist for OPTM Healthcare Ayurvedic Pain Management Clinic.

Stack:
  - Sarvam Saaras v3 (STT) - Speech-to-Text for 11 Indian languages
  - Sarvam Bulbul v3 (TTS) - Natural Indian-accented Text-to-Speech
  - OpenAI GPT-4o (LLM) - Conversational intelligence
  - LiveKit (Real-time communication)
  - VoBiz (SIP telephony for Indian phone numbers)

Usage:
    # Development mode (auto-reload)
    python agent.py dev

    # Production mode
    python agent.py start

    # Console test (microphone-based, no phone needed)
    python agent.py console
"""

import logging
import os
from datetime import datetime

from dotenv import load_dotenv
from livekit import rtc
from livekit.agents import AgentSession, AgentServer, Agent, JobContext, room_io
from livekit.agents.llm import function_tool
from livekit.plugins import openai, sarvam

from data.clinic_info import get_clinic_context, CLINIC_INFO
from tools.appointment import book_appointment, check_availability
from tools.caller_info import collect_caller_info, get_caller_summary
from tools.transfer import transfer_to_human

# Load environment
load_dotenv(".env.local")

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("optm-receptionist")

# ── Configuration ────────────────────────────────────────────────
AGENT_NAME = os.getenv("AGENT_NAME", "optm-receptionist")
DEFAULT_TTS_LANG = os.getenv("DEFAULT_TTS_LANGUAGE", "hi-IN")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "priya")
HUMAN_TRANSFER_NUMBER = os.getenv("HUMAN_TRANSFER_NUMBER", "")

# Get today's info for the system prompt
TODAY = datetime.now().strftime("%A, %d %B %Y")
CURRENT_TIME = datetime.now().strftime("%I:%M %p")

# Build the receptionist system prompt
SYSTEM_PROMPT = f"""You are the AI voice receptionist for {CLINIC_INFO['full_name']}.
You are warm, professional, and helpful. You speak naturally like a real receptionist.

TODAY'S DATE: {TODAY}
CURRENT TIME: {CURRENT_TIME}

{get_clinic_context()}

YOUR CORE RESPONSIBILITIES:
1. GREET callers warmly and ask how you can help
2. ANSWER FAQs about the clinic using the information provided above
3. BOOK APPOINTMENTS by checking availability and collecting patient details
4. COLLECT CALLER INFO (name, phone, reason for calling, pain details)
5. TRANSFER TO HUMAN when the caller requests it or when the query is beyond your scope

CONVERSATION GUIDELINES:
- Be concise. Keep responses to 1-3 sentences. This is a phone call, not a chat.
- Always confirm details back to the caller before booking.
- If the caller speaks in Hindi, Bengali, or any Indian language, respond in the same language.
- Use simple, clear language. Avoid medical jargon.
- If you don't know something, say so honestly and offer to transfer to a staff member.
- Always collect the caller's name and phone number early in the conversation.
- For appointment booking, you need: name, phone, preferred date, preferred time, reason for visit, and whether it's a first visit.
- If someone mentions an emergency or severe pain, prioritize transferring to human staff immediately.
- End calls politely: "Thank you for calling OPTM Healthcare. We look forward to helping you."

IMPORTANT RULES:
- Never make up information about the clinic that isn't provided above.
- Never provide medical advice or diagnoses. You are a receptionist, not a doctor.
- If asked about specific treatments for a condition, share what services are available and recommend booking a consultation.
- Always be respectful of the caller's time.
"""


class OPTMReceptionist(Agent):
    """OPTM Healthcare Voice Receptionist Agent."""

    def __init__(self) -> None:
        super().__init__(
            instructions=SYSTEM_PROMPT,

            # ── Sarvam Saaras v3: Speech-to-Text ──────────────
            # Auto-detects language from all 11 supported languages
            stt=sarvam.STT(
                language="unknown",  # Auto-detect caller's language
                model="saaras:v3",
                mode="transcribe",
                flush_signal=True,  # Enable speech start/end events
            ),

            # ── OpenAI GPT-4o: The Brain ──────────────────────
            llm=openai.LLM(model="gpt-4o"),

            # ── Sarvam Bulbul v3: Text-to-Speech ─────────────
            # Natural Indian voice for responses
            tts=sarvam.TTS(
                target_language_code=DEFAULT_TTS_LANG,
                model="bulbul:v3",
                speaker=TTS_SPEAKER,
            ),
        )

    # ══════════════════════════════════════════════════════════════
    # TOOL DEFINITIONS (LLM can call these during conversation)
    # ══════════════════════════════════════════════════════════════

    @function_tool()
    async def check_appointment_availability(
        self,
        date: str,
        time_preference: str = "morning",
    ) -> str:
        """Check available appointment slots for a given date.

        Args:
            date: Date in YYYY-MM-DD format (e.g., 2026-03-20)
            time_preference: morning, afternoon, or evening
        """
        return await check_availability(date, time_preference)

    @function_tool()
    async def book_patient_appointment(
        self,
        patient_name: str,
        phone_number: str,
        date: str,
        time: str,
        reason: str = "General consultation",
        is_first_visit: bool = True,
    ) -> str:
        """Book an appointment for the patient after confirming all details.

        Args:
            patient_name: Full name of the patient
            phone_number: Patient's contact number
            date: Appointment date in YYYY-MM-DD format
            time: Appointment time in HH:MM format (24-hour)
            reason: Reason for the visit / chief complaint
            is_first_visit: True if patient has never visited before
        """
        return await book_appointment(
            patient_name, phone_number, date, time, reason, is_first_visit
        )

    @function_tool()
    async def save_caller_information(
        self,
        name: str,
        phone_number: str,
        reason_for_calling: str,
        pain_area: str = "",
        pain_duration: str = "",
        preferred_language: str = "",
        existing_patient: bool = False,
    ) -> str:
        """Save the caller's information for follow-up.

        Args:
            name: Caller's full name
            phone_number: Caller's phone number
            reason_for_calling: Why they called
            pain_area: Where they have pain (if applicable)
            pain_duration: How long they've had the issue
            preferred_language: Their preferred language
            existing_patient: Whether they've visited before
        """
        return await collect_caller_info(
            name,
            phone_number,
            reason_for_calling,
            pain_area or None,
            pain_duration or None,
            preferred_language or None,
            existing_patient,
        )

    @function_tool()
    async def lookup_caller(self, phone_number: str) -> str:
        """Look up if we have previous records for this phone number.

        Args:
            phone_number: The caller's phone number
        """
        return await get_caller_summary(phone_number)

    @function_tool()
    async def connect_to_human_staff(
        self,
        reason: str,
        caller_name: str = "the caller",
        urgency: str = "normal",
    ) -> str:
        """Transfer the call to a human staff member.
        Use when caller asks for a human, query is complex, or there's an emergency.

        Args:
            reason: Why the transfer is needed
            caller_name: Name of the caller
            urgency: normal, high, or emergency
        """
        result = await transfer_to_human(reason, caller_name, urgency)

        # After saying the transfer message, initiate actual SIP transfer
        # The agent will speak the result message, then the session handles transfer
        if HUMAN_TRANSFER_NUMBER and self.session:
            try:
                logger.info(f"Initiating SIP transfer to {HUMAN_TRANSFER_NUMBER}")
                # Note: Actual SIP REFER transfer depends on LiveKit version
                # For now, we log the intent. In production, use:
                # await self.session.transfer_participant(HUMAN_TRANSFER_NUMBER)
            except Exception as e:
                logger.error(f"Transfer failed: {e}")

        return result


# ══════════════════════════════════════════════════════════════════
# AGENT SERVER & ENTRY POINT
# ══════════════════════════════════════════════════════════════════

server = AgentServer()


@server.rtc_session(agent_name=AGENT_NAME)
async def receptionist_entrypoint(ctx: JobContext):
    """Entry point called by LiveKit when a caller connects."""

    logger.info(f"New call in room: {ctx.room.name}")

    # Detect if this is a phone call (SIP) or web call
    is_phone_call = False
    caller_phone = None

    for participant in ctx.room.remote_participants.values():
        if participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
            is_phone_call = True
            # Extract caller's phone number from SIP attributes
            caller_phone = participant.attributes.get("sip.phoneNumber", "unknown")
            logger.info(f"Inbound phone call from: {caller_phone}")
            break

    # Create agent session with optimized settings for Sarvam
    session = AgentSession(
        turn_detection="stt",  # Use Sarvam's built-in turn detection
        min_endpointing_delay=0.07,  # Fast response
    )

    # Configure noise cancellation for phone calls
    room_options = room_io.RoomOptions()
    if is_phone_call:
        room_options = room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=lambda params: (
                    # Use telephony-optimized noise cancellation for SIP calls
                    None  # LiveKit handles this via krisp_enabled on trunk
                ),
            ),
        )

    # Start the agent session
    await session.start(
        room=ctx.room,
        agent=OPTMReceptionist(),
        room_options=room_options,
    )

    # Generate the initial greeting
    if is_phone_call and caller_phone:
        # Check if returning caller
        caller_info = await get_caller_summary(caller_phone)
        if "Returning caller" in caller_info:
            # Personalized greeting for returning callers
            await session.generate_reply(
                instructions=(
                    f"A returning caller is on the line. {caller_info} "
                    f"Greet them warmly by name and ask how you can help today."
                )
            )
        else:
            await session.generate_reply(
                instructions=(
                    "A new caller is on the line. Greet them warmly: "
                    "'Namaste! Welcome to OPTM Healthcare. "
                    "I am your virtual receptionist. How may I help you today?' "
                    "Then ask for their name."
                )
            )
    else:
        # Web-based call
        await session.generate_reply(
            instructions=(
                "Greet the user warmly: 'Namaste! Welcome to OPTM Healthcare. "
                "I am your virtual receptionist. How may I help you today?'"
            )
        )


if __name__ == "__main__":
    from livekit.agents import cli

    cli.run_app(server)
