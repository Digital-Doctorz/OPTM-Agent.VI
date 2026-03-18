"""
Human Transfer Tool
====================
Transfers the call to a human staff member when needed.
Uses LiveKit SIP to perform a warm transfer.
"""

import logging
import os
from typing import Optional

logger = logging.getLogger("optm-receptionist.transfer")


async def transfer_to_human(
    reason: str,
    caller_name: str = "the caller",
    urgency: str = "normal",
) -> str:
    """
    Transfer the current call to a human staff member.
    Use this when:
    - The caller specifically asks to speak with a human / doctor
    - The query is too complex for the AI to handle
    - There is a medical emergency
    - The caller is upset or frustrated

    Args:
        reason: Why the call is being transferred (e.g., "caller wants to speak with doctor",
                "complex medical query", "emergency")
        caller_name: Name of the caller if collected
        urgency: "normal", "high", or "emergency"

    Returns:
        A message to say to the caller before the transfer happens.
    """
    transfer_number = os.getenv("HUMAN_TRANSFER_NUMBER", "")

    if not transfer_number:
        logger.warning("HUMAN_TRANSFER_NUMBER not configured. Cannot transfer.")
        return (
            "I apologize, but I am unable to transfer your call right now. "
            "Please call our direct number for immediate assistance. "
            "Our team will get back to you shortly."
        )

    logger.info(
        f"Initiating transfer for {caller_name} to {transfer_number}. "
        f"Reason: {reason}. Urgency: {urgency}"
    )

    # The actual SIP transfer is handled in the agent via LiveKit's
    # transfer_participant API. This tool returns the message to speak
    # before initiating the transfer.

    if urgency == "emergency":
        return (
            f"I understand this is urgent, {caller_name}. "
            f"I am connecting you to our medical staff right away. "
            f"Please stay on the line."
        )
    else:
        return (
            f"Of course, {caller_name}. "
            f"Let me connect you to our team. "
            f"I am transferring your call now. Please hold for a moment."
        )
