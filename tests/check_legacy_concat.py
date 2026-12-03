import subprocess
import json

spliced_leg = "scratch/concat_test/spliced_legacy_S28E01.mp4"

# Probe streams
cmd = ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams", spliced_leg]
res = subprocess.run(cmd, capture_output=True, text=True)
data = json.loads(res.stdout)
for s in data.get("streams", []):
    print(f"Stream #{s['index']} ({s['codec_type']}): codec={s.get('codec_name')}, sample_rate={s.get('sample_rate')}, channels={s.get('channels')}, width={s.get('width')}, height={s.get('height')}")

# Now let's decode audio across the seam (t=25s to 35s)
print("\nDecoding audio across seam (25s..35s):")
dec_a = ["ffmpeg", "-v", "warning", "-ss", "25", "-t", "10", "-i", spliced_leg, "-vn", "-f", "null", "-"]
res_dec_a = subprocess.run(dec_a, capture_output=True, text=True)
print(f"Audio decode return code: {res_dec_a.returncode}")
if res_dec_a.stderr:
    print(f"Audio decode stderr:\n{res_dec_a.stderr}")
else:
    print("Audio decode: No warnings or errors reported by FFmpeg.")

# Let's inspect packet sample rate/timestamps around seam
cmd_pkts = [
    "ffprobe", "-v", "error",
    "-select_streams", "a:0",
    "-show_packets",
    "-read_intervals", "29.8%30.2",
    "-print_format", "json",
    spliced_leg
]
res_pkts = subprocess.run(cmd_pkts, capture_output=True, text=True)
pkts_data = json.loads(res_pkts.stdout).get("packets", [])
print(f"\nAudio packets around 30s in legacy concat: {len(pkts_data)}")
for p in pkts_data:
    print(f"pts={p.get('pts_time')}, dur={p.get('duration_time')}, size={p.get('size')}")
