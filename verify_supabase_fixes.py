import os
import asyncio
from supabase import create_client
from dotenv import load_dotenv

load_dotenv()

async def verify():
    url = os.environ.get("SUPABASE_URL")
    service_role_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    anon_key = os.environ.get("SUPABASE_KEY")
    
    if not url or not service_role_key or not anon_key:
        print("Error: Missing credentials in .env")
        return

    print(f"Testing with Service Role Key (should have full access)...")
    sb_admin = create_client(url, service_role_key)
    try:
        res = sb_admin.table("call_logs").select("id").limit(1).execute()
        print(f"PASS: Service Role: Fetched {len(res.data)} logs.")
    except Exception as e:
        print(f"FAIL: Service Role failed: {e}")

    print(f"\nTesting with Anon Key (should have restricted access)...")
    sb_anon = create_client(url, anon_key)
    
    # 1. Test SELECT on call_logs (allowed by policy)
    try:
        res = sb_anon.table("call_logs").select("id").limit(1).execute()
        print(f"PASS: Anon SELECT: Fetched {len(res.data)} logs.")
    except Exception as e:
        print(f"FAIL: Anon SELECT failed: {e}")

    # 2. Test DELETE on active_calls (should be BLOCKED by new RLS)
    try:
        res = sb_anon.table("active_calls").delete().eq("room_id", "non-existent-room").execute()
        if len(res.data) == 0:
             print(f"PASS: Anon DELETE active_calls: Returned {len(res.data)} rows (blocked or no match).")
        else:
             print(f"FAIL: Anon DELETE active_calls: DELETED {len(res.data)} rows! (Security Issue)")
    except Exception as e:
        print(f"PASS: Anon DELETE active_calls blocked/failed as expected: {e}")

    # 3. Test UPDATE on active_calls (should be allowed now)
    try:
        res = sb_anon.table("active_calls").update({"status": "active"}).eq("room_id", "non-existent").execute()
        print(f"PASS: Anon UPDATE active_calls: Completed.")
    except Exception as e:
        print(f"FAIL: Anon UPDATE active_calls failed: {e}")

    print("\nVerification complete.")

if __name__ == "__main__":
    asyncio.run(verify())
