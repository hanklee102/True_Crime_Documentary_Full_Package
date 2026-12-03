with open('scripts/extracted_cmd_5121.py', 'r', encoding='utf-8') as f:
    raw = f.read()

# raw is a python repr string like "@'\nimport ...
# let's decode escape sequences
import ast
try:
    decoded = ast.literal_eval(raw)
except Exception:
    decoded = raw.replace('\\n', '\n').replace('\\"', '"').replace('\\\\', '\\')

with open('scripts/render_v4_upgraded_hook_ref.py', 'w', encoding='utf-8') as f:
    f.write(decoded)

print('Written scripts/render_v4_upgraded_hook_ref.py')
