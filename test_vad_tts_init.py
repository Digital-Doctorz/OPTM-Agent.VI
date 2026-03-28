import asyncio
import logging
from livekit.plugins import silero, sarvam
from dotenv import load_dotenv
import os

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test-vad")

async def test_vad():
    try:
        logger.info("Testing VAD initialization...")
        vad = silero.VAD(session=None, opts=None)
        logger.info("VAD initialized successfully.")
    except Exception as e:
        logger.error(f"VAD initialization failed: {e}")

async def test_tts():
    try:
        logger.info("Testing Sarvam TTS initialization...")
        tts = sarvam.TTS(
            target_language_code="hi-IN",
            model="bulbul:v3",
            speaker="kavya",
            speech_sample_rate=22050
        )
        logger.info("Sarvam TTS initialized successfully.")
    except Exception as e:
        logger.error(f"Sarvam TTS initialization failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_vad())
    asyncio.run(test_tts())
