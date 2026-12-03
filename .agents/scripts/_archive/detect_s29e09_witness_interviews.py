"""
Scans S29E09 to detect witness and detective talking-head interview intervals
using YuNet ONNX face detector.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

YUNET_PATH = Path("d:/True_Crime_Documentary_Full_Package/Forensic_Files_iOS27_App/assets/models/face_detection_yunet_2023mar.onnx")


def detect_witness_intervals(video_path: Path, step_sec: float = 1.0) -> List[Dict[str, Any]]:
    print(f"[Witness Detector] Loading YuNet model from {YUNET_PATH}...")
    assert YUNET_PATH.exists(), f"YuNet model missing: {YUNET_PATH}"

    cap = cv2.VideoCapture(str(video_path))
    assert cap.isOpened(), f"Cannot open video: {video_path}"

    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    duration_sec = total_frames / fps
    print(f"[Witness Detector] Scanning {video_path.name} ({duration_sec:.2f}s, {total_frames} frames)...")

    # Resize target for detection
    det_w, det_h = 640, 360
    detector = cv2.FaceDetectorYN.create(str(YUNET_PATH), "", (det_w, det_h), 0.55, 0.3, 5000)

    samples: List[Tuple[float, bool]] = []
    curr_t = 0.0

    while curr_t < duration_sec:
        cap.set(cv2.CAP_PROP_POS_MSEC, curr_t * 1000.0)
        ret, frame = cap.read()
        if not ret or frame is None:
            break

        small = cv2.resize(frame, (det_w, det_h), interpolation=cv2.INTER_AREA)
        _, faces = detector.detect(small)

        is_interview = False
        if faces is not None and len(faces) > 0:
            frame_area = float(det_w * det_h)
            for face in faces:
                fx, fy, fw, fh = float(face[0]), float(face[1]), float(face[2]), float(face[3])
                score = float(face[14]) if len(face) > 14 else 1.0
                if score < 0.60:
                    continue
                area_ratio = (fw * fh) / frame_area
                cx = (fx + 0.5 * fw) / float(det_w)
                cy = (fy + 0.5 * fh) / float(det_h)
                # Interview talking-head framing: prominent face area, centered horizontal, eye-level vertical
                if area_ratio >= 0.015 and abs(cx - 0.5) <= 0.32 and 0.15 <= cy <= 0.68:
                    is_interview = True
                    break

        samples.append((round(curr_t, 2), is_interview))
        curr_t += step_sec

    cap.release()

    # Group contiguous is_interview = True spans
    intervals: List[Dict[str, Any]] = []
    in_interview = False
    start_t = 0.0

    for t, is_int in samples:
        if is_int and not in_interview:
            in_interview = True
            start_t = t
        elif not is_int and in_interview:
            in_interview = False
            dur = t - start_t
            if dur >= 1.5:  # Interview shot lasting at least 1.5s
                intervals.append({
                    "start": round(start_t, 2),
                    "end": round(t, 2),
                    "duration": round(dur, 2),
                    "type": "WITNESS_INTERVIEW",
                })

    if in_interview:
        dur = duration_sec - start_t
        if dur >= 1.5:
            intervals.append({
                "start": round(start_t, 2),
                "end": round(duration_sec, 2),
                "duration": round(dur, 2),
                "type": "WITNESS_INTERVIEW",
            })

    total_int_dur = sum(i["duration"] for i in intervals)
    print(f"[Witness Detector] Detected {len(intervals)} witness interview intervals (total {total_int_dur:.1f}s / {total_int_dur/60:.1f} min)")
    return intervals


def main() -> None:
    video_path = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/S29E09_Source.mp4")
    out_json = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/s29e09_witness_intervals.json")

    intervals = detect_witness_intervals(video_path, step_sec=1.0)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"total_intervals": len(intervals), "intervals": intervals}, f, indent=2)
    print(f"[Witness Detector] Saved to {out_json}")


if __name__ == "__main__":
    main()
