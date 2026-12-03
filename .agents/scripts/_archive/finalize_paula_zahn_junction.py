import os
import sys
import subprocess
import shutil

src = r"d:\True_Crime_Documentary_Full_Package\downloads\Paula_Zahn_Original"
dst = r"C:\Users\hanh\Documents\Paula_Zahn_Original"

def verify_and_link():
    print(f"[Finalizer] Verifying copy from {src} to {dst}...")
    if not os.path.exists(dst):
        print(f"[ERROR] Destination {dst} does not exist!")
        sys.exit(1)

    src_files = {}
    for root, _, files in os.walk(src):
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), src)
            src_files[rel] = os.path.getsize(os.path.join(root, f))

    dst_files = {}
    for root, _, files in os.walk(dst):
        for f in files:
            rel = os.path.relpath(os.path.join(root, f), dst)
            dst_files[rel] = os.path.getsize(os.path.join(root, f))

    print(f"[Finalizer] Source files: {len(src_files)}, Dest files: {len(dst_files)}")
    
    missing = []
    mismatched = []
    for rel, sz in src_files.items():
        if rel not in dst_files:
            missing.append(rel)
        elif dst_files[rel] != sz:
            mismatched.append((rel, sz, dst_files[rel]))

    if missing:
        print(f"[ERROR] {len(missing)} files missing in destination: {missing[:5]}")
        sys.exit(1)
    if mismatched:
        print(f"[ERROR] {len(mismatched)} files mismatched in destination: {mismatched[:5]}")
        sys.exit(1)

    print("[Finalizer] Verification 100% MATCH! All files and byte sizes match exactly.")
    
    print(f"[Finalizer] Removing original source directory {src} to reclaim disk space...")
    shutil.rmtree(src)
    print(f"[Finalizer] Source removed successfully.")

    print(f"[Finalizer] Creating NTFS directory junction: {src} -> {dst}...")
    res = subprocess.run(f'cmd /c mklink /J "{src}" "{dst}"', shell=True, capture_output=True, text=True)
    print(f"[Finalizer] Junction stdout: {res.stdout.strip()}")
    if res.returncode != 0:
        print(f"[ERROR] Junction creation failed: {res.stderr}")
        sys.exit(1)

    # Test junction
    test_files = os.listdir(src)
    print(f"[Finalizer] Junction test: os.listdir(src) returned {len(test_files)} items. Junction WORKING!")

    d_usage = shutil.disk_usage("D:\\")
    print(f"[Finalizer] Drive D: Free Space is now {d_usage.free / (1024**3):.2f} GB!")

if __name__ == "__main__":
    verify_and_link()
