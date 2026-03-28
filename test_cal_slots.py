import os
import asyncio
import aiohttp
import json
from dotenv import load_dotenv

load_dotenv()

CAL_API_KEY_CONFIG = "cal_live_8d3dd1fbf6ebfd847f96a72a45657c29"
CAL_EVENT_TYPE_ID = os.environ.get("CAL_EVENT_TYPE_ID", "5088926")
DATE_START = "2026-03-26T00:00:00Z"
DATE_END = "2026-03-26T23:59:59Z"

async def test_endpoint(session, url, params, key, name, version="2024-08-13"):
    headers = {
        "Authorization": f"Bearer {key}",
        "cal-api-version": version
    }
    result = {"name": name, "url": url, "version": version, "params": params}
    try:
        async with session.get(url, params=params, headers=headers, timeout=10) as resp:
            result["status"] = resp.status
            text = await resp.text()
            try:
                result["response"] = json.loads(text)
            except:
                result["response_text"] = text
    except Exception as e:
        result["error"] = str(e)
    return result

async def test_all():
    results = []
    async with aiohttp.ClientSession() as session:
        # 1. Test /v2/slots/available with startTime/endTime
        params1 = {
            "eventTypeId": CAL_EVENT_TYPE_ID,
            "startTime": DATE_START,
            "endTime": DATE_END,
            "timeZone": "Asia/Kolkata"
        }
        results.append(await test_endpoint(session, "https://api.cal.com/v2/slots/available", params1, CAL_API_KEY_CONFIG, "/v2/slots/available"))

        # 2. Test /v2/slots with startTime/endTime
        results.append(await test_endpoint(session, "https://api.cal.com/v2/slots", params1, CAL_API_KEY_CONFIG, "/v2/slots (startTime/endTime)"))

        # 3. Test /v2/slots/available with start/end
        params2 = {
            "eventTypeId": CAL_EVENT_TYPE_ID,
            "start": "2026-03-26",
            "end": "2026-03-26",
            "timeZone": "Asia/Kolkata"
        }
        results.append(await test_endpoint(session, "https://api.cal.com/v2/slots/available", params2, CAL_API_KEY_CONFIG, "/v2/slots/available (start/end)"))

    with open("test_results_v3.json", "w") as f:
        json.dump(results, f, indent=2)
    print("Results saved to test_results_v3.json")

if __name__ == "__main__":
    asyncio.run(test_all())
