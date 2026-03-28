import asyncio
import os
import logging
from calendar_tools import async_create_booking
from db import check_existing_booking, get_supabase
from agent import validate_api_keys

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("verification")

async def test_duplicate_booking():
    logger.info("--- Testing Duplicate Booking Logic ---")
    phone = "+919999999999"
    time = "2026-04-01T10:00:00.000Z"
    name = "Test User"
    
    # 1. Check if exists (should be False unless run before)
    exists = check_existing_booking(phone, time)
    logger.info(f"Initial check: {exists}")
    
    # 2. Try to book (will fail if Cal.com credentials are not valid for this test, but we want to see the DB check)
    # We can mock the DB check if we want, but let's try a real check.
    # To truly test the DB check, we'd need an entry in the call_logs table.
    
    # Let's simulate by manually inserting if not exists (shaky, but okay for validation)
    sb = get_supabase()
    if sb:
        # Check again
        if not check_existing_booking(phone, time):
            logger.info("Inserting mock call log for duplicate check...")
            sb.table("call_logs").insert({
                "phone_number": phone,
                "appointment_time": time,
                "caller_name": name,
                "duration_seconds": 0,
                "transcript": "Test transcript"
            }).execute()
        
        # Now check_existing_booking should return True
        exists_now = check_existing_booking(phone, time)
        logger.info(f"Check after insertion: {exists_now}")
        
        if exists_now:
            logger.info("✅ Database duplicate check working.")
            
            # Now try async_create_booking
            result = await async_create_booking(time, name, phone)
            logger.info(f"Booking result (expecting already_booked): {result}")
            if result.get("reason") == "already_booked":
                logger.info("✅ async_create_booking correctly blocked duplicate.")
            else:
                logger.warning("❌ async_create_booking did not block duplicate as expected.")
        else:
            logger.error("❌ Failed to insert/verify mock record.")
    else:
        logger.error("❌ Supabase not connected.")

async def test_api_validation():
    logger.info("--- Testing API Validation ---")
    valid = validate_api_keys()
    logger.info(f"API Validation Result: {valid}")
    if valid:
        logger.info("✅ API keys validated successfully.")
    else:
        logger.warning("❌ API validation failed. Check .env if this was expected.")

async def main():
    await test_api_validation()
    await test_duplicate_booking()

if __name__ == "__main__":
    asyncio.run(main())
