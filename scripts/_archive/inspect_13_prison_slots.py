import json

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

by_id = {ov['id']: ov for ov in tl.get('overlays', [])}
slots_13 = ['slot-126', 'slot-142', 'slot-143', 'slot-144', 'slot-149', 'slot-150', 'slot-156', 'slot-158', 'slot-191', 'slot-195', 'slot-203', 'slot-206', 'slot-225']

for sid in slots_13:
    s = by_id.get(sid)
    dur = s['endSec'] - s['startSec']
    src_base = s['src'].replace('\\', '/').split('/')[-1]
    print(f"{sid}: [{s['startSec']:.1f} - {s['endSec']:.1f}] ({dur:.1f}s) T{s['trackIndex']} {s.get('type')} -> {src_base}")
