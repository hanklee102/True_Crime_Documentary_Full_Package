import json

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

for ov in tl.get('overlays', []):
    s = ov['startSec']
    e = ov['endSec']
    trk = ov['trackIndex']
    for (w_s, w_e, name) in [(370, 386, 'HUD1'), (466, 480, 'HUD2'), (874, 890, 'HUD3')]:
        if not (e <= w_s or s >= w_e):
            fname = ov['src'].replace('\\', '/').split('/')[-1]
            print(f"{name} window: {ov['id']} [{s} - {e}] Trk{trk} -> {fname}")

