import subprocess
import json
import glob
import os

files = sorted(glob.glob("output_paula_zahn_tail/Paula_Zahn_Tail_*.mp4"))
print(f"Total deliverable files found: {len(files)}")

# Test 1: Check quick container and packet remux stream check with ffmpeg -v error -i <file> -c copy -f null -
for f in files[:4]:
    print(f"\nChecking container/packet copy of {os.path.basename(f)}:")
    cmd = ["ffmpeg", "-v", "error", "-i", f, "-c", "copy", "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(f"Return code: {res.returncode}")
    if res.stderr:
        print(f"Stderr: {res.stderr[:500]}")
    else:
        print("Zero errors in copy mode!")

# Test 2: Check full decode of first 60 seconds (covering the 48s loop seam!)
for f in files[:2]:
    print(f"\nChecking full decode across loop seam (0-60s) for {os.path.basename(f)}:")
    cmd = ["ffmpeg", "-v", "warning", "-ss", "0", "-t", "60", "-i", f, "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(f"Return code: {res.returncode}")
    if res.stderr:
        print(f"Stderr: {res.stderr[:500]}")
    else:
        print("Zero decode warnings across 48s loop seam!")
