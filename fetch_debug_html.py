
import requests
import os
try:
    # Use the running server to get the rendered HTML
    r = requests.get('http://localhost:8000/')
    with open('e:/work 2026/Antigravity builds/InboundAIVoice-main - Copy/dashboard_debug.html', 'w', encoding='utf-8') as f:
        f.write(r.text)
    print("Successfully saved dashboard_debug.html")
except Exception as e:
    print(f"ERROR: {e}")
