import glob
import json
import subprocess
import os
from pathlib import Path

cold_open_dir = Path("episodes/S13E01/cold_open")
clips = sorted(cold_open_dir.glob("cold_open_v4_full16x9_*.mp4"))
print(f"Found {len(clips)} clips")

# Check looped files
looped = list(cold_open_dir.glob("*_loop_*.mp4"))
print(f"Looped files in cold_open: {len(looped)}")

manifest_path = cold_open_dir / "cold_open_clips_v4_full16x9_manifest.json"
with open(manifest_path, "r", encoding="utf-8") as f:
    manifest = json.load(f)
manifest_clips = {c["filename"]: c for c in manifest["clips"]}

results = []
for p in clips:
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "stream=width,height,codec_name,pix_fmt,r_frame_rate:format=duration",
        "-of", "json", str(p)
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    probe = json.loads(res.stdout)
    vstream = [s for s in probe.get("streams", []) if "width" in s][0]
    dur = float(probe["format"]["duration"])
    w = int(vstream["width"])
    h = int(vstream["height"])
    codec = vstream["codec_name"]
    pix_fmt = vstream["pix_fmt"]
    
    # Check manifest slot
    m_info = manifest_clips.get(p.name, {})
    m_dur = m_info.get("duration_sec", 0.0)
    raw_start = m_info.get("raw_start_sec")
    raw_end = m_info.get("raw_end_sec")
    
    # Safe zone: raw_end <= 24.5 or raw_start >= 50.80
    safe_zone = (raw_end is not None and raw_end <= 24.5) or (raw_start is not None and raw_start >= 50.80)
    
    results.append({
        "name": p.name,
        "dur": dur,
        "w": w,
        "h": h,
        "codec": codec,
        "pix_fmt": pix_fmt,
        "m_dur": m_dur,
        "dur_ok": dur >= 2.45 and dur >= m_dur - 0.05,
        "res_ok": (w, h) == (1920, 1080),
        "codec_ok": codec == "h264" and pix_fmt == "yuv420p",
        "safe_zone_ok": safe_zone,
        "raw_start": raw_start,
        "raw_end": raw_end,
    })

for r in results:
    print(f"{r['name']}: dur={r['dur']:.2f}s (req>={r['m_dur']:.2f}s), res={r['w']}x{r['h']}, codec={r['codec']}/{r['pix_fmt']}, raw=[{r['raw_start']}, {r['raw_end']}], safe={r['safe_zone_ok']}")

all_dur = all(r["dur_ok"] for r in results)
all_res = all(r["res_ok"] for r in results)
all_codec = all(r["codec_ok"] for r in results)
all_safe = all(r["safe_zone_ok"] for r in results)
print(f"Summary: dur_ok={all_dur}, res_ok={all_res}, codec_ok={all_codec}, safe_ok={all_safe}")
