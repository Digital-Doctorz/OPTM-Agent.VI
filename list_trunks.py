import asyncio
import os
from dotenv import load_dotenv
from livekit import api

load_dotenv(".env")


async def main():
    lk = api.LiveKitAPI(
        url=os.getenv("LIVEKIT_URL"),
        api_key=os.getenv("LIVEKIT_API_KEY"),
        api_secret=os.getenv("LIVEKIT_API_SECRET"),
    )

    try:
        from livekit.protocol import sip as sip_proto

        request = sip_proto.ListSIPOutboundTrunkRequest()
        result = await lk.sip.list_outbound_trunk(request)
        print("=== OUTBOUND TRUNKS ===")
        print(f"Result type: {type(result)}")
        print(f"Result: {result}")
        if hasattr(result, "outbound_trunks"):
            for t in result.outbound_trunks:
                print(f"ID: {t.sip_trunk_id}")
                print(f"  Name: {t.name}")
                print(f"  Address: {t.outbound_address}")
                print(f"  Outbound number: {t.outbound_number}")
                print()
    except Exception as e:
        import traceback

        print(f"Error: {e}")
        traceback.print_exc()

    await lk.aclose()


if __name__ == "__main__":
    asyncio.run(main())
