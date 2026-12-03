import json

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

by_id = {ov['id']: ov for ov in tl.get('overlays', [])}

target_ids = [
    'slot-040',
    'slot-052', 'slot-053', 'slot-059', 'slot-071', 'slot-072', 'slot-088', 'slot-089',
    'slot-100', 'slot-113', 'slot-115', 'slot-121', 'slot-141', 'slot-152', 'slot-153',
    'slot-160', 'slot-175', 'slot-188', 'slot-200', 'slot-205', 'slot-212', 'slot-213',
    'slot-217', 'slot-219', 'slot-221', 'slot-222', 'slot-223', 'slot-231', 'slot-237',
    'slot-239', 'slot-244', 'slot-245', 'slot-247', 'slot-248', 'slot-250', 'slot-251'
]

slots = [by_id[tid] for tid in target_ids if tid in by_id]
slots.sort(key=lambda x: x['startSec'])
print(f"Total offending slots to replace: {len(slots)}")
for s in slots:
    dur = s['endSec'] - s['startSec']
    fname = s.get('src', '').replace('\\', '/').split('/')[-1]
    print(f"{s['id']}: [{s['startSec']:.1f} - {s['endSec']:.1f}] ({dur:.1f}s) T{s['trackIndex']} {s.get('type')} -> {fname}")
