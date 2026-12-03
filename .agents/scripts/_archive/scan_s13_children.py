import os
import json
import re

s13_eps = [f"S13E{i:02d}" for i in range(1, 51)]

print("Scanning all 50 episodes of Season 13...")

child_terms = re.compile(r'\b(child|children|daughter|son|infant|baby|boy|girl|kid|teen|teenager|student|school|year-old|years-old)\b', re.I)

for ep in s13_eps:
    dossier_file = f"episodes/{ep}/ho_so_tai_lieu/case_dossier.json"
    if os.path.exists(dossier_file):
        d = json.load(open(dossier_file, encoding='utf-8'))
        title = d.get('broadcast_episode_title') or d.get('case_name')
        v = d.get('victim', {})
        v_str = json.dumps(v, ensure_ascii=False)
        m = child_terms.findall(v_str)
        if m:
            print(f"[{ep}] {title}")
            print(f"   Victim: {v}")
