import sys
from pathlib import Path
import cv2
import numpy as np

app_root = Path("Forensic_Files_iOS27_App")
sys.path.insert(0, str(app_root))

from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter, inspect_frame_cleanliness

cold_open_dir = Path("episodes/S13E01/cold_open")
clips = sorted(cold_open_dir.glob("cold_open_v4_full16x9_*.mp4"))

yunet_model = str(app_root / "assets" / "models" / "face_detection_yunet_2023mar.onnx")
detector = ActiveSpeakerDetectorAdapter()

results = []
for p in clips:
    cap = cv2.VideoCapture(str(p))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 29.97
    
    # Sample 15 frames evenly across the clip
    sample_indices = np.linspace(0, total_frames - 1, 15, dtype=int)
    
    faces_detected = 0
    cleanliness_issues = []
    frames = []
    
    for idx in sample_indices:
        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
        ret, frame = cap.read()
        if not ret or frame is None:
            continue
        frames.append(frame)
        
        # Test cleanliness
        clean_res = inspect_frame_cleanliness(frame)
        if not clean_res.get("clean", False):
            cleanliness_issues.append((idx, clean_res.get("reason")))
            
        # Face detection via detector adapter
        boxes = detector._detect_faces_in_frame(frame)
        # Filter boxes that represent prominent interview faces (> 2% frame area)
        h, w = frame.shape[:2]
        large_faces = [b for b in boxes if (b[2] * b[3]) > (0.02 * w * h)]
        if large_faces:
            faces_detected += len(large_faces)
            
    cap.release()
    
    # Run full ActiveSpeakerDetectorAdapter on frames
    spk_res = detector.inspect_frames_for_active_speaker(frames)
    
    results.append({
        "clip": p.name,
        "frames": total_frames,
        "large_faces": faces_detected,
        "cleanliness_issues": cleanliness_issues,
        "is_talking_interview": spk_res.get("is_talking_interview", False),
        "reason": spk_res.get("reason", "OK"),
        "max_face_area_ratio": spk_res.get("max_face_area_ratio", 0.0),
        "max_mouth_optical_flow": spk_res.get("max_mouth_optical_flow", 0.0),
    })

print(f"{'CLIP':<45} | {'FACES':<6} | {'ISSUES':<8} | {'TALK_INTV':<10} | {'FACE_RATIO':<10} | {'MTH_FLOW':<8}")
print("-" * 105)
for r in results:
    print(f"{r['clip']:<45} | {r['large_faces']:<6} | {len(r['cleanliness_issues']):<8} | {str(r['is_talking_interview']):<10} | {r['max_face_area_ratio']:.4f}     | {r['max_mouth_optical_flow']:.2f}")

all_no_spk = all(not r["is_talking_interview"] for r in results)
all_clean = all(len(r["cleanliness_issues"]) == 0 for r in results)
all_no_large_face = all(r["large_faces"] == 0 for r in results)
print("=" * 105)
print(f"VERDICT: all_no_talking_interview={all_no_spk}, all_clean={all_clean}, all_no_large_faces={all_no_large_face}")
