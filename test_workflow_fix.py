import asyncio
import sys
import os
from datetime import datetime

# Add project root to path
sys.path.append(os.getcwd())

from calendar_tools import is_working_day, get_available_slots

async def test_calendar_logic():
    print("🧪 Testing Calendar Logic...")
    
    # 1. Test Sunday (March 29, 2026 is a Sunday)
    sunday = "2026-03-29"
    is_sun_working = is_working_day(sunday)
    print(f"📅 Date: {sunday} (Sunday) -> Working Day? {is_sun_working}")
    
    # 2. Test Monday (March 30, 2026 is a Monday)
    monday = "2026-03-30"
    is_mon_working = is_working_day(monday)
    print(f"📅 Date: {monday} (Monday) -> Working Day? {is_mon_working}")
    
    # 3. Test Slots for Sunday
    print(f"🔍 Fetching slots for Sunday {sunday}...")
    slots_sun = await get_available_slots(sunday)
    print(f"✅ Found {len(slots_sun)} slots for Sunday (Expected: 0)")
    
    if len(slots_sun) > 0:
        print("❌ FAILED: Found slots on a Sunday!")
    else:
        print("✅ PASSED: No slots on Sunday.")

    # 4. Test Slots for Monday
    print(f"🔍 Fetching slots for Monday {monday}...")
    slots_mon = await get_available_slots(monday)
    print(f"✅ Found {len(slots_mon)} slots for Monday")

    print("\n🚀 Tests Complete!")

if __name__ == "__main__":
    asyncio.run(test_calendar_logic())
