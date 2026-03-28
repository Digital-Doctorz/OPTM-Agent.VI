import argparse
import asyncio
import os
import random
import json
from dotenv import load_dotenv
from livekit import api
from livekit.protocol import sip

load_dotenv(".env")


async def main():
    parser = argparse.ArgumentParser(
        description="Make an outbound call via LiveKit Agent."
    )
    parser.add_argument(
        "--to", required=True, help="The phone number to call (e.g., +91...)"
    )
    args = parser.parse_args()

    phone_number = args.to.strip()
    if not phone_number.startswith("+"):
        print("Error: Phone number must start with '+' and country code.")
        return

    url = os.getenv("LIVEKIT_URL")
    api_key = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")
    outbound_trunk_id = os.getenv("OUTBOUND_TRUNK_ID") or os.getenv(
        "SIP_OUTBOUND_TRUNK_ID"
    )

    if not (url and api_key and api_secret):
        print("Error: LiveKit credentials missing in .env")
        return

    if not outbound_trunk_id:
        print("Error: OUTBOUND_TRUNK_ID not set in .env")
        return

    lk_api = api.LiveKitAPI(url=url, api_key=api_key, api_secret=api_secret)
    room_name = f"call-{phone_number.replace('+', '')}-{random.randint(1000, 9999)}"

    print(f"Initiating call to {phone_number}...")
    print(f"Session Room: {room_name}")

    try:
        dispatch_request = api.CreateAgentDispatchRequest(
            agent_name="outbound-caller",
            room=room_name,
            metadata=json.dumps({"phone_number": phone_number}),
        )
        dispatch = await lk_api.agent_dispatch.create_dispatch(dispatch_request)
        print(f"Agent dispatched: {dispatch.id}")

        sip_participant = await lk_api.sip.create_sip_participant(
            sip.CreateSIPParticipantRequest(
                sip_trunk_id=outbound_trunk_id,
                sip_call_to=phone_number,
                room_name=room_name,
                participant_identity=f"sip_{phone_number.replace('+', '')}",
                participant_name="Outbound Caller",
            )
        )
        print(f"SIP participant created: {sip_participant.sip_call_id}")
        print("\nCall is being connected...")

    except Exception as e:
        print(f"\nError: {e}")
        import traceback

        traceback.print_exc()

    finally:
        await lk_api.aclose()


if __name__ == "__main__":
    asyncio.run(main())
