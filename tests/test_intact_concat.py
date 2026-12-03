import subprocess
import json
import os

ff_full = "scratch/ff_s13e45_standardized_120s.mp4"
tail_path = "output_paula_zahn_tail/Paula_Zahn_Tail_S28E01.mp4"
list_file = "scratch/concat_test/list_intact_s28e01.txt"
out_file = "scratch/concat_test/spliced_intact_s28e01.mp4"

with open(list_file, "w") as f:
    f.write(f"file '{os.path.abspath(ff_full).replace('\\', '/')}'\n")
    f.write(f"file '{os.path.abspath(tail_path).replace('\\', '/')}'\n")

print(f"Concatenating intact 120s FF ({ff_full}) with Paula Zahn Tail S28E01...")
cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_file]
res = subprocess.run(cmd, capture_output=True, text=True)
print(f"Concat return code: {res.returncode}")
if res.stderr:
    print(f"Concat stderr snippet: {res.stderr[-500:]}")

# Now inspect packets around 120s seam (119.5s to 120.5s)
cmd_v = [
    "ffprobe", "-v", "error",
    "-select_streams", "v:0",
    "-show_packets",
    "-read_intervals", "119.5%120.5",
    "-print_format", "json",
    out_file
]
res_v = subprocess.run(cmd_v, capture_output=True, text=True)
data_v = json.loads(res_v.stdout)
packets_v = data_v.get("packets", [])
print(f"\nVideo packets around 120s seam: {len(packets_v)}")
for p in packets_v:
    print(f"pts_time={p.get('pts_time')}, dts_time={p.get('dts_time')}, flags={p.get('flags')}")

# Decode check across seam (115s to 125s)
decode_cmd = ["ffmpeg", "-v", "warning", "-ss", "115", "-t", "10", "-i", out_file, "-f", "null", "-"]
res_dec = subprocess.run(decode_cmd, capture_output=True, text=True)
print(f"\nDecode check across seam (115s..125s): ReturnCode={res_dec.returncode}")
if res_dec.stderr:
    print(f"Decode stderr:\n{res_dec.stderr}")
else:
    print("Decode stderr is EMPTY: ZERO ERRORS, ZERO WARNINGS, PERFECT SEAM!")
