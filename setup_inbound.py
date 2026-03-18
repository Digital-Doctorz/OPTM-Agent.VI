"""
OPTM Healthcare Voice Receptionist - LiveKit Inbound Trunk & Dispatch Rule Setup
=================================================================================
Run this ONCE to configure LiveKit Cloud to accept inbound calls from VoBiz SIP.

Usage:
    python setup_inbound.py

Prerequisites:
    - LiveKit Cloud account with project created
    - VoBiz SIP trunk configured with a phone number
    - .env.local file with all credentials filled in
"""

import asyncio
import os
import sys

from dotenv import load_dotenv

load_dotenv(".env.local")


async def main():
    # Lazy import to avoid issues if livekit-api isn't installed yet
    from livekit import api

    # Validate required env vars
    required_vars = [
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "VOBIZ_INBOUND_NUMBER",
    ]
    missing = [v for v in required_vars if not os.getenv(v)]
    if missing:
        print(f"ERROR: Missing environment variables: {', '.join(missing)}")
        print("Please fill in your .env.local file first.")
        sys.exit(1)

    agent_name = os.getenv("AGENT_NAME", "optm-receptionist")
    inbound_number = os.getenv("VOBIZ_INBOUND_NUMBER")

    print("=" * 60)
    print("OPTM Healthcare - LiveKit SIP Inbound Setup")
    print("=" * 60)

    livekit_api = api.LiveKitAPI()

    # ── Step 1: Create Inbound SIP Trunk ──────────────────────────
    print("\n[1/2] Creating inbound SIP trunk...")
    print(f"      Phone number: {inbound_number}")

    trunk = api.SIPInboundTrunkInfo(
        name="OPTM Healthcare VoBiz Inbound",
        numbers=[inbound_number],
        # Enable Krisp noise cancellation for cleaner audio
        krisp_enabled=True,
    )

    request = api.CreateSIPInboundTrunkRequest(trunk=trunk)

    try:
        created_trunk = await livekit_api.sip.create_sip_inbound_trunk(request)
        trunk_id = created_trunk.sip_trunk_id
        print(f"      ✓ Inbound trunk created: {trunk_id}")
    except Exception as e:
        print(f"      ✗ Error creating trunk: {e}")
        await livekit_api.aclose()
        sys.exit(1)

    # ── Step 2: Create Dispatch Rule ──────────────────────────────
    print("\n[2/2] Creating dispatch rule...")
    print(f"      Agent name: {agent_name}")
    print(f"      Room prefix: call-")

    # The dispatch rule tells LiveKit:
    # - Create a new room for each call (with prefix "call-")
    # - Dispatch agent named 'optm-receptionist' to that room
    dispatch_rule = api.SIPDispatchRule(
        name="OPTM Receptionist Dispatch",
        trunk_ids=[trunk_id],
        rule=api.SIPDispatchRuleIndividual(
            room_prefix="call-",
        ),
        # Metadata passed to the agent about the call
        metadata="optm-healthcare-inbound",
    )

    try:
        created_rule = await livekit_api.sip.create_sip_dispatch_rule(
            api.CreateSIPDispatchRuleRequest(rule=dispatch_rule)
        )
        print(f"      ✓ Dispatch rule created: {created_rule.sip_dispatch_rule_id}")
    except Exception as e:
        print(f"      ✗ Error creating dispatch rule: {e}")
        await livekit_api.aclose()
        sys.exit(1)

    await livekit_api.aclose()

    # ── Summary ───────────────────────────────────────────────────
    livekit_url = os.getenv("LIVEKIT_URL", "")
    # Extract SIP endpoint from WebSocket URL
    # wss://xxx.livekit.cloud -> xxx.sip.livekit.cloud
    sip_host = livekit_url.replace("wss://", "").replace("ws://", "")
    sip_endpoint = f"sip:{sip_host.replace('.livekit.cloud', '.sip.livekit.cloud')}"

    print("\n" + "=" * 60)
    print("SETUP COMPLETE!")
    print("=" * 60)
    print(f"\nInbound Trunk ID : {trunk_id}")
    print(f"Dispatch Rule ID : {created_rule.sip_dispatch_rule_id}")
    print(f"Phone Number     : {inbound_number}")
    print(f"Agent Name       : {agent_name}")
    print(f"LiveKit SIP URI  : {sip_endpoint}")

    print("\n── Next Steps ──")
    print("1. Go to VoBiz Dashboard → SIP Trunks → Your Trunk")
    print(f"2. Set Primary URI to: {sip_endpoint}")
    print(f"3. Link phone number: {inbound_number}")
    print("4. Start the agent:  python agent.py dev")
    print("5. Call your number to test!")
    print()


if __name__ == "__main__":
    asyncio.run(main())
