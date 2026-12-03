import json
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
timeline_file = repo_root / "Remotion_Studio" / "public" / "timelines" / "s14e05.json"

with open(timeline_file, "r", encoding="utf-8") as f:
    tl = json.load(f)

overlays = tl.get("overlays", [])

total_overlaps = 0
for tr in [2, 3, 4]:
    tr_overlays = sorted([o for o in overlays if o["trackIndex"] == tr], key=lambda x: (x["startSec"], x["endSec"]))
    overlaps = []
    for i in range(1, len(tr_overlays)):
        prev = tr_overlays[i - 1]
        curr = tr_overlays[i]
        # Check if prev endSec > curr startSec
        if prev["endSec"] > curr["startSec"] + 0.001:
            overlaps.append((prev, curr))
            total_overlaps += 1
    print(f"Track {tr} ({len(tr_overlays)} overlays): {len(overlaps)} intra-track overlaps")
    for p, c in overlaps:
        overlap_dur = p["endSec"] - c["startSec"]
        print(f"  Overlap on Tr {tr}: slot {p['slot']:03d} [{p['startSec']:.2f}s - {p['endSec']:.2f}s] collides with slot {c['slot']:03d} [{c['startSec']:.2f}s - {c['endSec']:.2f}s] by {overlap_dur:.3f}s")

print(f"\nTotal Intra-Track Overlaps across all tracks: {total_overlaps}")
