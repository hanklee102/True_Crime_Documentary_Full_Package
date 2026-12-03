import json
import subprocess

cmd = [
    "ffprobe", "-v", "error",
    "-select_streams", "v:0",
    "-show_packets",
    "-read_intervals", "59.5%61.5",
    "-print_format", "json",
    "scratch/challenger_concat_harness/spliced_ff_S28E01.mp4"
]
res = subprocess.run(cmd, capture_output=True, text=True)
data = json.loads(res.stdout)
packets = data.get("packets", [])
print(f"Total packets found in [59.5s, 61.5s]: {len(packets)}")
for p in packets:
    print(f"pts={p.get('pts_time')}, dts={p.get('dts_time')}, dur={p.get('duration_time')}, flags={p.get('flags')}")
