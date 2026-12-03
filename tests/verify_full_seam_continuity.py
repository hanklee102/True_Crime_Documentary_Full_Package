import subprocess
import json

spliced_file = "scratch/concat_test/spliced_intact_s28e01.mp4"

print("=== 1. DECODE CHECK ACROSS 120s SEAM (t=115s to 125s) ===")
cmd_dec = ["ffmpeg", "-v", "warning", "-ss", "115", "-t", "10", "-i", spliced_file, "-f", "null", "-"]
res_dec = subprocess.run(cmd_dec, capture_output=True, text=True)
print(f"Return code: {res_dec.returncode}")
if res_dec.stderr.strip():
    print(f"Stderr: {res_dec.stderr.strip()}")
else:
    print("Stderr is COMPLETELY EMPTY! ZERO ERRORS, ZERO WARNINGS, ZERO DROPS!")

print("\n=== 2. VIDEO PACKET INSPECTION AT 120s SEAM ===")
cmd_v = [
    "ffprobe", "-v", "error",
    "-select_streams", "v:0",
    "-show_packets",
    "-read_intervals", "119.8%120.2",
    "-print_format", "json",
    spliced_file
]
res_v = subprocess.run(cmd_v, capture_output=True, text=True)
data_v = json.loads(res_v.stdout)
packets_v = data_v.get("packets", [])
print(f"Total video packets in [119.8s, 120.2s]: {len(packets_v)}")
prev_pts = -1
prev_dts = -1
non_monotonic_v = 0
for p in packets_v:
    pts = float(p.get("pts_time", 0))
    dts = float(p.get("dts_time", 0))
    flags = p.get("flags")
    if dts < prev_dts:
        print(f"DTS REGRESSION: prev={prev_dts}, curr={dts}")
        non_monotonic_v += 1
    prev_dts = dts
    print(f"V: pts={pts:.4f}, dts={dts:.4f}, dur={float(p.get('duration_time',0)):.4f}, flags={flags}")
print(f"Non-monotonic video DTS count: {non_monotonic_v}")

print("\n=== 3. AUDIO PACKET INSPECTION AT 120s SEAM ===")
cmd_a = [
    "ffprobe", "-v", "error",
    "-select_streams", "a:0",
    "-show_packets",
    "-read_intervals", "119.8%120.2",
    "-print_format", "json",
    spliced_file
]
res_a = subprocess.run(cmd_a, capture_output=True, text=True)
data_a = json.loads(res_a.stdout)
packets_a = data_a.get("packets", [])
print(f"Total audio packets in [119.8s, 120.2s]: {len(packets_a)}")
prev_a_pts = -1
non_monotonic_a = 0
for p in packets_a:
    pts = float(p.get("pts_time", 0))
    dts = float(p.get("dts_time", 0))
    dur = float(p.get("duration_time", 0))
    if pts < prev_a_pts:
        print(f"AUDIO PTS REGRESSION: prev={prev_a_pts}, curr={pts}")
        non_monotonic_a += 1
    # Check gap
    if prev_a_pts > 0:
        gap = pts - (prev_a_pts + prev_a_dur)
        if abs(gap) > 0.001:
            print(f"AUDIO GAP DETECTED: {gap*1000:.2f} ms at pts={pts:.4f}")
    prev_a_pts = pts
    prev_a_dur = dur
print(f"Non-monotonic audio PTS count: {non_monotonic_a}")
