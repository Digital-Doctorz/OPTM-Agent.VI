import os
import requests
from dotenv import load_dotenv

load_dotenv()

def test_key(name, url, key):
    print(f"\n--- Testing {name} ---")
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}"
    }
    rest_url = f"{url}/rest/v1/call_logs?select=id&limit=1"
    try:
        resp = requests.get(rest_url, headers=headers)
        print(f"Status: {resp.status_code}")
        if resp.status_code == 200:
            print(f"Success: {name} works!")
        else:
            print(f"Failure: {resp.text}")
    except Exception as e:
        print(f"Error: {e}")

if __name__ == "__main__":
    url = os.environ.get("SUPABASE_URL")
    anon = os.environ.get("SUPABASE_KEY")
    service = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    
    print(f"Project URL: {url}")
    if url:
        if anon:
            test_key("Anon Key", url, anon)
        if service:
            test_key("Service Role Key", url, service)
    else:
        print("SUPABASE_URL missing in .env")
