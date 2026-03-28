import os
import asyncio
from dotenv import load_dotenv
import db

load_dotenv()

async def test_db():
    print("Testing Supabase connection...")
    
    # Force environment variables from .env for the test
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_KEY")
    print(f"URL: {url}")
    
    logs = db.fetch_call_logs(limit=5)
    print(f"Fetched {len(logs)} logs.")
    if logs:
        print("Success: Call logs fetched.")
    else:
        print("Warning: No call logs found (or error).")
        
    stats = db.fetch_stats()
    print(f"Stats: {stats}")
    if stats.get("total_calls", 0) > 0:
        print("Success: Stats fetched.")
    else:
        print("Warning: Stats empty.")

if __name__ == "__main__":
    asyncio.run(test_db())
