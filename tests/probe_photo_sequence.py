import json
from pathlib import Path

repo_root = Path(__file__).resolve().parent.parent
timeline_file = repo_root / "Remotion_Studio" / "public" / "timelines" / "s14e05.json"

with open(timeline_file, "r", encoding="utf-8") as f:
    tl = json.load(f)

photos = [o for o in tl["overlays"] if o["type"] == "IMAGE"]
photos.sort(key=lambda x: (x["startSec"], x["trackIndex"]))

print(f"Total Photos: {len(photos)}")
repeats = 0
for i in range(len(photos)):
    p = photos[i]
    prev_kb = photos[i - 1]["kenBurns"] if i > 0 else "N/A"
    curr_kb = p["kenBurns"]
    is_repeat = (curr_kb == prev_kb)
    if is_repeat:
        repeats += 1
    flag = " [REPEAT!]" if is_repeat else ""
    print(f"{i+1:02d}: slot {p['slot']:03d} | t={p['startSec']:7.2f}s - {p['endSec']:7.2f}s | tr={p['trackIndex']} | kb={curr_kb}{flag}")

print(f"\nTotal Adjacent Chronological Repeats: {repeats}")
