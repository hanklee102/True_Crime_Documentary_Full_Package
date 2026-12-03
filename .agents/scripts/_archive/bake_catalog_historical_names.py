import re

catalog_path = "Forensic_Files_iOS27_App/scripts/s13_episodes_catalog.py"
with open(catalog_path, "r", encoding="utf-8") as f:
    content = f.read()

# Load the historical overrides dictionary from the file
import sys
sys.path.insert(0, "Forensic_Files_iOS27_App/scripts")
from s13_episodes_catalog import _HISTORICAL_S13_OVERRIDES

for ep_num, ovr in _HISTORICAL_S13_OVERRIDES.items():
    victim = ovr["victim"]
    suspect = ovr["suspect"]
    jurisdiction = ovr["jurisdiction"]
    case_name = f"The Case of {victim} ({jurisdiction})"

    # Find the section for this episode: \n    {ep_num}: \{\n ... \n    \},
    # Replace any "name": ".*Mercer.*" within that episode block
    ep_pattern = re.compile(rf"(\n\s+{ep_num}:\s*\{{)(.*?)(\n\s+\}},)", re.DOTALL)
    m = ep_pattern.search(content)
    if m:
        block = m.group(2)
        # Update case_name
        block = re.sub(r'("case_name":\s*")[^"]*(")', rf'\g<1>{case_name}\g<2>', block)
        # Update jurisdiction
        block = re.sub(r'("jurisdiction":\s*")[^"]*(")', rf'\g<1>{jurisdiction}\g<2>', block)
        # Update victim name
        block = re.sub(r'("victim":\s*\{"name":\s*")[^"]*(")', rf'\g<1>{victim}\g<2>', block)
        # Update suspect name
        block = re.sub(r'("suspect":\s*\{"name":\s*")[^"]*(")', rf'\g<1>{suspect}\g<2>', block)
        # Replace in content
        content = content[:m.start(2)] + block + content[m.end(2):]

with open(catalog_path, "w", encoding="utf-8") as f:
    f.write(content)

# Re-check count
rem = len(re.findall(r"mercer", content, re.IGNORECASE))
print(f"Bake complete. Remaining Mercer in s13_episodes_catalog.py: {rem}")
