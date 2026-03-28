import os
from supabase import create_client
from dotenv import load_dotenv

load_dotenv()

url = os.environ.get("SUPABASE_URL")
key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or os.environ.get("SUPABASE_KEY")

print(f"Testing URL: {url}")
try:
    client = create_client(url, key)
    res = client.table("call_logs").select("*", count="exact").limit(1).execute()
    print(f"Success! Count: {res.count}")
except Exception as e:
    print(f"Error: {e}")
