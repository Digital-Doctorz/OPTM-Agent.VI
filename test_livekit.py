import os
import asyncio
from livekit import api
from dotenv import load_dotenv

load_dotenv()

async def test_livekit():
    url = os.environ.get("LIVEKIT_URL")
    api_key = os.environ.get("LIVEKIT_API_KEY")
    api_secret = os.environ.get("LIVEKIT_API_SECRET")
    
    print(f"URL: {url}")
    print(f"API Key: {api_key[:5]}...")
    
    if not url or not api_key or not api_secret:
        print("FAIL: Missing LiveKit credentials in .env")
        return

    try:
        # Try to list rooms as a connectivity test
        lkapi = api.LiveKitAPI(url, api_key, api_secret)
        rooms = await lkapi.room.list_rooms(api.ListRoomsRequest())
        print(f"PASS: Connected to LiveKit. Found {len(rooms.rooms)} rooms.")
        await lkapi.aclose()
    except Exception as e:
        print(f"FAIL: LiveKit connection failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_livekit())
