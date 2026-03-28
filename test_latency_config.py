import os
import json
import asyncio
from dotenv import load_dotenv
import logging

# Mock logger for the test
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test-latency")

load_dotenv()

def count_tokens(text: str) -> int:
    try:
        import tiktoken
        enc = tiktoken.encoding_for_model("gpt-4o")
        return len(enc.encode(text))
    except Exception:
        return len(text.split())

def get_live_config():
    with open("config.json", "r") as f:
        return json.load(f)

async def test_tokens():
    config = get_live_config()
    print(f"STT Provider: {config.get('stt_provider')}")
    print(f"LLM Provider: {config.get('llm_provider')}")
    print(f"Endpointing Delay: {config.get('stt_min_endpointing_delay')}")
    
    # Simulate current prompt length
    instr = config.get("agent_instructions", "")
    # Add localized context (simplified mock of get_ist_time_context)
    ist_context = "\n\n[CONTEXT] Monday, Mar 23, 2026 01:45 PM IST\nDates:\n  Today: 2026-03-23\n  Tomorrow: 2026-03-24\n  Wednesday: 2026-03-25\nUse ISO dates for booking. IST (+05:30).]"
    lang_instr = "\n\n[LANGUAGE DIRECTIVE]\nDetect the caller's language from their first message and reply in that SAME language for the entire call. Supported: Hindi, Hinglish, English, Tamil, Telugu, Gujarati, Bengali, Marathi, Kannada, Malayalam. Switch if caller switches."
    
    final = instr + ist_context + lang_instr
    tokens = count_tokens(final)
    print(f"Total tokens in prompt: {tokens}")
    if tokens < 600:
        print("Success: Prompt is within low-latency bounds (< 600 tokens).")
    else:
        print(f"Warning: Prompt still long ({tokens} tokens). Recommend further trimming.")

if __name__ == "__main__":
    asyncio.run(test_tokens())
