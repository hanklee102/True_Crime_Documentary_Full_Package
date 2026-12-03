import json

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

# 1. Act 3 hold violations
for ov in tl.get('overlays', []):
    s = float(ov.get('startSec', 0))
    e = float(ov.get('endSec', 0))
    dur = e - s
    if s >= 750.0 and dur < 3.78 and ov.get('enabled', True):
        src_name = ov.get('src', '').replace('\\', '/').split('/')[-1]
        print(f"Act 3 hold violation: {ov['id']} [{s:.2f} - {e:.2f}] dur={dur:.2f}s -> {src_name}")

# 2. Witness duration violations (gaps)
# In adversarial_audit_service.py, gaps are computed between non-disabled overlays
enabled_ovs = [o for o in tl.get('overlays', []) if o.get('enabled', True) and o.get('trackIndex', 2) in (2, 3)]
enabled_ovs.sort(key=lambda x: x['startSec'])

# Merge intervals
merged = []
for o in enabled_ovs:
    s = float(o['startSec'])
    e = float(o['endSec'])
    if not merged or s > merged[-1][1]:
        merged.append([s, e])
    else:
        merged[-1][1] = max(merged[-1][1], e)

gaps = []
for i in range(len(merged) - 1):
    g_s = round(merged[i][1], 2)
    g_e = round(merged[i+1][0], 2)
    g_dur = round(g_e - g_s, 2)
    if g_dur > 0.05:
        gaps.append((g_s, g_e, g_dur))

for i, (g_s, g_e, g_dur) in enumerate(gaps, 1):
    if g_s >= 20.0:
        if g_dur < 1.95 or g_dur > 4.05:
            print(f"Witness gap violation: Gap {i} [{g_s} - {g_e}] dur={g_dur}s (must be in [2.0, 4.0])")
