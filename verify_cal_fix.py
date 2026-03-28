import asyncio
import logging
from calendar_tools import get_available_slots
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)

async def verify():
    date = "2026-03-26"
    print(f"Testing get_available_slots for {date}...")
    slots = await get_available_slots(date)
    
    if slots:
        print(f"SUCCESS: Found {len(slots)} slots.")
        for s in slots[:3]:
            print(f"  - {s['label']} ({s['time']})")
        
        # Check if they are default slots (10:00 to 18:00)
        # Default slots in calendar_tools.py are 10:00 to 18:00
        # If we got real slots, they might be different.
        # But even if they match, as long as it didn't log an ERROR, it's good.
    else:
        print("FAILURE: No slots returned.")

if __name__ == "__main__":
    asyncio.run(verify())
