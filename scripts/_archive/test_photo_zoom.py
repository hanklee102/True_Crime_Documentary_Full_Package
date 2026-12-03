"""
Test Ken Burns zoom on harvested photo
"""
import subprocess
from pathlib import Path

img_path = Path("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/s29e09/case_photos/s29e09_photo_01_File_Greeley__Colorado_Courthouse_JPG.jpg")
out_test = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/test_zoom.mp4")

cmd = [
    "ffmpeg", "-y",
    "-loop", "1", "-t", "4.0",
    "-i", str(img_path),
    "-vf", "zoompan=z='min(zoom+0.0006,1.08)':d=120:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30,setsar=1",
    "-c:v", "libx264", "-pix_fmt", "yuv420p",
    str(out_test),
]
subprocess.run(cmd, check=True)
print(f"Test zoom rendered: {out_test} ({out_test.stat().st_size} bytes)")
