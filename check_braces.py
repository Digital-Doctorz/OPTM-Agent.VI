import re
import os

filepath = r"e:\work 2026\Antigravity builds\InboundAIVoice-main - Copy\ui_server.py"
if not os.path.exists(filepath):
    print(f"File not found: {filepath}")
else:
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    # Find the html f-string starting at line 585
    # The block is very large, let's just find everything between html = f""" and the final """
    match = re.search(r'html = f"""(.*?)"""', content, re.DOTALL)
    
    if match:
        html_block = match.group(1)
        # Find single { or } that are NOT preceded/followed by another of the same
        # AND are NOT escaped by being part of {config.get(...)} or {sel(...)}
        
        # We'll just look for all single braces and print them for manual inspection
        print("Checking single braces in HTML f-string...")
        
        # Single {
        for m in re.finditer(r'(?<!\{)\{(?!\{)', html_block):
            context = html_block[max(0, m.start()-20):min(len(html_block), m.end()+50)]
            # Filter out expected ones
            if re.match(r'\{(config\.get|sel|config\.update)', m.group(0) + html_block[m.end():]):
                pass
            else:
                print(f"Potential unescaped {{ at {m.start()}: ...{context}...")

        # Single }
        for m in re.finditer(r'(?<!\})\}(?!\})', html_block):
            # This is harder to filter, let's just print
            context = html_block[max(0, m.start()-50):min(len(html_block), m.end()+20)]
            print(f"Potential unescaped }} at {m.start()}: ...{context}...")
    else:
        print("Could not find html f-string block")
