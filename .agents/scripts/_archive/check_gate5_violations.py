import json
import os
import sys

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

overlays = tl.get('overlays', [])

photo_uses = {}
photo_keyframe_violations = 0
video_keyframe_violations = 0
violations_detail = []

for ov in overlays:
    src = str(ov.get("src", "")).strip()
    dur = float(ov.get("endSec", 0.0)) - float(ov.get("startSec", 0.0))
    kb = str(ov.get("kenBurns", "none")).lower()
    is_photo = (
        ov.get("type") == "IMAGE"
        or src.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
        or "public_case_photos" in src
    )

    if is_photo:
        base = os.path.basename(src)
        photo_uses[base] = photo_uses.get(base, 0) + 1
        if kb not in ("zoom-in", "zoom-out"):
            photo_keyframe_violations += 1
            violations_detail.append((ov.get('id'), base, f"kb not in (zoom-in, zoom-out): {kb}"))
        else:
            zs = float(ov.get("zoomStart", 1.0))
            ze = float(ov.get("zoomEnd", 1.08 if kb == "zoom-in" else 0.92))
            delta_scale = abs(ze - zs) if abs(ze - zs) > 1e-4 else 0.08
            if "zoomStart" in ov and "zoomEnd" in ov and abs(float(ov["zoomStart"]) - float(ov["zoomEnd"])) <= 1e-4:
                delta_scale = 0.0
            speed_pct = (delta_scale * 100.0) / max(0.1, dur)
            if delta_scale < 0.055 or not (1.20 <= speed_pct <= 2.55):
                photo_keyframe_violations += 1
                violations_detail.append((ov.get('id'), base, f"delta={delta_scale:.4f}, dur={dur:.2f}s, speed_pct={speed_pct:.2f}% (need delta>=0.055 and 1.2<=speed<=2.55)"))
    else:
        if kb != "none":
            video_keyframe_violations += 1
            violations_detail.append((ov.get('id'), os.path.basename(src), f"video kb != none: {kb}"))

overused = {k: v for k, v in photo_uses.items() if v > 2}
print(f"Total photo_keyframe_violations: {photo_keyframe_violations}")
print(f"Total video_keyframe_violations: {video_keyframe_violations}")
print(f"Total overused photos (>2): {overused}")
print(f"Total distinct photos: {len(photo_uses)}")
print("\nViolations detail:")
for v in violations_detail:
    print(f"  {v[0]} ({v[1]}): {v[2]}")
