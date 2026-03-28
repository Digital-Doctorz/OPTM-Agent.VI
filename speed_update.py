import json

with open('config.json', 'r', encoding='utf-8') as f:
    config = json.load(f)

# Hard limit latency and maximize speed
config['stt_min_endpointing_delay'] = 0.05
config['stt_provider'] = "deepgram"
config['llm_provider'] = "groq"
config['llm_model'] = "llama-3.3-70b-versatile"
config['lang_preset'] = "multilingual"

# Force fast speech via prompt constraints
instructions = config.get('agent_instructions', '')
if "Speak quickly and energetically" not in instructions:
    instructions = instructions.replace(
        "SPEECH STYLE", 
        "SPEECH STYLE\n- Speak quickly and energetically.\n- Ensure rapid-fire pacing."
    )
    config['agent_instructions'] = instructions

with open('config.json', 'w', encoding='utf-8') as f:
    json.dump(config, f, indent=4)
