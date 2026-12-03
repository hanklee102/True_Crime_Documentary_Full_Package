import subprocess
import json

out_file = "scratch/concat_test/spliced_std_S28E01.mp4"

# Let's inspect packet timestamps around 30 seconds
cmd = [
    "ffprobe", "-v", "error",
    "-select_streams", "v:0",
    "-show_packets",
    "-read_intervals", "29.5%30.5",
    "-print_format", "json",
    out_file
]

res = subprocess.run(cmd, capture_output=True, text=True)
data = json.loads(res.stdout)
packets = data.get("packets", [])
print(f"Total video packets found around 30s: {len(packets)}")
for p in packets:
    print(f"pts_time={p.get('pts_time')}, dts_time={p.get('dts_time')}, duration_time={p.get('duration_time')}, flags={p.get('flags')}, pos={p.get('pos')}")

# Also check audio packets around 30s
cmd_a = [
    "ffprobe", "-v", "error",
    "-select_streams", "a:0",
    "-show_packets",
    "-read_intervals", "29.5%30.5",
    "-print_format", "json",
    out_file
]
res_a = subprocess.run(cmd_a, capture_output=True, text=True)
data_a = json.loads(res_a.stdout)
packets_a = data_a.get("packets", [])
print(f"\nTotal audio packets found around 30s: {len(packets_a)}")
for p in packets_a:
    print(f"pts_time={p.get('pts_time')}, dts_time={p.get('dts_time')}, duration_time={p.get('duration_time')}, flags={p.get('flags')}")
