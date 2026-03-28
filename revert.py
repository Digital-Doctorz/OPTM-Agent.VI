import json

with open('config.json', 'r', encoding='utf-8') as f:
    config = json.load(f)

# Revert speed updates
config['stt_min_endpointing_delay'] = 0.2
if 'stt_provider' in config:
    del config['stt_provider']
if 'llm_provider' in config:
    del config['llm_provider']
config['llm_model'] = "gpt-4o-mini"
config['lang_preset'] = "multilingual"

# Revert prompt back to normal OPTM
if "Speak quickly and energetically." in config.get('agent_instructions', ''):
    config['agent_instructions'] = config['agent_instructions'].replace(
        "SPEECH STYLE\n- Speak quickly and energetically.\n- Ensure rapid-fire pacing.\n- Max 1-2 short sentences", 
        "SPEECH STYLE\n- Max 1-2 short sentences per response. Live phone call.\n- Use natural fillers: \"Hmm...\", \"Acha so...\", \"Right, so...\". Sound human, not robotic."
    )

with open('config.json', 'w', encoding='utf-8') as f:
    json.dump(config, f, indent=4)
