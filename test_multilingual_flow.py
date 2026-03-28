import json
import os
import sys

# Mocking LiveKit and other dependencies for unit testing the logic
from unittest.mock import MagicMock, patch

# Adjust path to import agent
sys.path.append(os.getcwd())

def test_config_loading():
    with open("config.json", "r") as f:
        config = json.load(f)
    print(f"Temperature: {config.get('llm_temperature')}")
    print(f"Latency: {config.get('latency')}")
    assert config.get('llm_temperature') == 0.1
    assert config.get('latency') == 100
    print("✅ Config loading verified.")

def test_prompt_generation():
    # We'll mock the get_live_config and check the resulting instructions in OutboundAssistant
    from agent import OutboundAssistant, BookingStore, AgentTools
    
    mock_tools = MagicMock(spec=AgentTools)
    mock_store = BookingStore()
    
    live_config = {
        "agent_instructions": "Custom instructions",
        "lang_preset": "multilingual"
    }
    
    with patch('agent.llm.find_function_tools', return_value=[]):
        assistant = OutboundAssistant(
            agent_tools=mock_tools,
            store=mock_store,
            live_config=live_config
        )
    
    print("Generated instructions preview:")
    print(assistant._instructions[:200] + "...")
    
    assert "Custom instructions" in assistant._instructions
    assert "LANGUAGE DIRECTIVE" in assistant._instructions
    assert "Detect the caller's language" in assistant._instructions
    print("✅ Prompt generation verified (Custom + Language Preset).")

def test_booking_store_suffering():
    from agent import BookingStore
    store = BookingStore()
    store.suffering = "Back pain"
    store.city = "Delhi"
    store.caller_name = "John"
    
    summary = store.summary()
    print(f"Store summary: {summary}")
    assert "Suffering: Back pain" in summary
    print("✅ BookingStore updated with suffering field.")

if __name__ == "__main__":
    try:
        test_config_loading()
        test_prompt_generation()
        test_booking_store_suffering()
        print("\n🎉 ALL TESTS PASSED!")
    except Exception as e:
        print(f"\n❌ TEST FAILED: {e}")
        sys.exit(1)
