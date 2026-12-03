import sys
from pathlib import Path
sys.path.insert(0, "Forensic_Files_iOS27_App")
from core.adapters.active_speaker_adapter import ActiveSpeakerDetectorAdapter

detector = ActiveSpeakerDetectorAdapter()
cold_open_dir = Path("episodes/S13E01/cold_open")
clips = sorted(cold_open_dir.glob("cold_open_v4_full16x9_*.mp4"))

for p in clips:
    res = detector.inspect_clip(str(p))
    print(f"{p.name}: passed={res['passed']}, reason={res.get('reason')}, face_ratio={res.get('max_face_area_ratio')}, flow={res.get('max_mouth_optical_flow')}")
