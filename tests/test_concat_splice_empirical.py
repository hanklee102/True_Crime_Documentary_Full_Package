import os
import subprocess
import json

os.makedirs("scratch/concat_test", exist_ok=True)

# 1. Prepare Concat test with standardized 48kHz Forensic Files source:
# scratch/ff_s13e45_standardized_120s.mp4
ff_standard = "scratch/ff_s13e45_standardized_120s.mp4"

# 2. Prepare Concat test with legacy 44.1kHz Forensic Files source:
ff_legacy = "Forensic_Files_iOS27_App/output/Medical Detectives -Forensic Files- in HD - Season 14- Episode 2 - Hear No Evil_black_mode1.mp4"

tail_episodes = ["S28E01", "S29E01", "S29E08", "S29E11"]

print("=== TEST SET 1: Concat with Standardized 48kHz / High Profile Forensic Files ===")
for ep in tail_episodes:
    tail_path = f"output_paula_zahn_tail/Paula_Zahn_Tail_{ep}.mp4"
    list_file = f"scratch/concat_test/list_std_{ep}.txt"
    out_file = f"scratch/concat_test/spliced_std_{ep}.mp4"
    
    # We take first 30s of FF and first 30s of tail to test the seam in detail
    ff_clip = f"scratch/concat_test/ff_clip_30s.mp4"
    tail_clip = f"scratch/concat_test/tail_{ep}_clip_30s.mp4"
    
    # Extract 30s clip of FF standard
    if not os.path.exists(ff_clip):
        subprocess.run(["ffmpeg", "-y", "-ss", "0", "-t", "30", "-i", ff_standard, "-c", "copy", ff_clip], check=True, capture_output=True)
    # Extract 30s clip of tail
    subprocess.run(["ffmpeg", "-y", "-ss", "0", "-t", "30", "-i", tail_path, "-c", "copy", tail_clip], check=True, capture_output=True)
    
    # Write concat list (must use forward slashes or safe paths)
    with open(list_file, "w") as f:
        f.write(f"file '{os.path.abspath(ff_clip).replace('\\', '/')}'\n")
        f.write(f"file '{os.path.abspath(tail_clip).replace('\\', '/')}'\n")
        
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_file]
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(f"\nConcat Std FF + {ep}: ReturnCode={res.returncode}")
    if res.stderr:
        print("FFmpeg log:", res.stderr.strip()[:400])
        
    # Now verify the spliced output around the seam (t=28 to t=35)
    seam_check_cmd = ["ffmpeg", "-v", "warning", "-ss", "28", "-t", "7", "-i", out_file, "-f", "null", "-"]
    seam_res = subprocess.run(seam_check_cmd, capture_output=True, text=True)
    print(f"Seam Decode Check (t=28s..35s): ReturnCode={seam_res.returncode}")
    if seam_res.stderr:
        print("Seam Decode Stderr:", seam_res.stderr.strip())
    else:
        print("Seam Decode: ZERO ERRORS / ZERO WARNINGS!")

print("\n=== TEST SET 2: Concat with Legacy 44.1kHz / Baseline Forensic Files ===")
for ep in ["S28E01"]:
    tail_path = f"output_paula_zahn_tail/Paula_Zahn_Tail_{ep}.mp4"
    list_file = f"scratch/concat_test/list_legacy_{ep}.txt"
    out_file = f"scratch/concat_test/spliced_legacy_{ep}.mp4"
    
    ff_clip_leg = "scratch/concat_test/ff_legacy_clip_30s.mp4"
    tail_clip = f"scratch/concat_test/tail_{ep}_clip_30s.mp4"
    
    if not os.path.exists(ff_clip_leg):
        subprocess.run(["ffmpeg", "-y", "-ss", "0", "-t", "30", "-i", ff_legacy, "-c", "copy", ff_clip_leg], check=True, capture_output=True)
        
    with open(list_file, "w") as f:
        f.write(f"file '{os.path.abspath(ff_clip_leg).replace('\\', '/')}'\n")
        f.write(f"file '{os.path.abspath(tail_clip).replace('\\', '/')}'\n")
        
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_file]
    res = subprocess.run(cmd, capture_output=True, text=True)
    print(f"\nConcat Legacy FF + {ep}: ReturnCode={res.returncode}")
    if res.stderr:
        print("FFmpeg log:", res.stderr.strip()[:600])
        
    seam_check_cmd = ["ffmpeg", "-v", "warning", "-ss", "28", "-t", "7", "-i", out_file, "-f", "null", "-"]
    seam_res = subprocess.run(seam_check_cmd, capture_output=True, text=True)
    print(f"Seam Decode Check (t=28s..35s): ReturnCode={seam_res.returncode}")
    if seam_res.stderr:
        print("Seam Decode Stderr:", seam_res.stderr.strip()[:600])
