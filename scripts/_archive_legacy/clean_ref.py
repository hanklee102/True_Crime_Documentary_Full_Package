with open('scripts/full_hook_renderer_ref.py', 'r', encoding='utf-8') as f:
    text = f.read()

# remove leading @" or @'
import re
m = re.search(r"@['\"](.*?)['\"]@", text, re.DOTALL)
if m:
    code = m.group(1).strip()
else:
    code = text

with open('scripts/full_hook_renderer_clean.py', 'w', encoding='utf-8') as f:
    f.write(code)

print('Cleaned script written, length:', len(code))
