import os
import json

eps = ['S13E12', 'S14E07', 'S13E44', 'S14E01', 'S14E21', 'S13E42', 'S11E27', 'S05E01', 'S13E21']

for ep in eps:
    p = f'episodes/{ep}/ho_so_tai_lieu/case_dossier.json'
    if os.path.exists(p):
        d = json.load(open(p, encoding='utf-8'))
        title = d.get('broadcast_episode_title') or d.get('case_name')
        print(f"\n=== [{ep}] {title} ===")
        v = d.get('victim')
        s = d.get('suspect')
        print(f"Victim: {v}")
        print(f"Suspect: {s}")
