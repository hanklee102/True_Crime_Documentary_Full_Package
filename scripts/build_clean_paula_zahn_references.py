"""
Generates pure 672-dimensional facial embedding vectors of host Paula Zahn
directly from raw broadcast source videos (no blurred sidebars, no borders).
"""
import cv2
import numpy as np
from pathlib import Path
import sys
ROOT_DIR = Path("d:/True_Crime_Documentary_Full_Package")
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.harvest_paula_zahn_photos import detect_faces_safe, extract_face_representation
from scripts.verify_paula_zahn_deliverables import get_yunet_detector
PZ_REF_DIR = ROOT_DIR / "assets/models/paula_zahn_references"
DOWNLOADS_DIR = ROOT_DIR / "downloads/Paula_Zahn_Original"

def build_clean_references():
    PZ_REF_DIR.mkdir(parents=True, exist_ok=True)
    # Purge old/contaminated references
    for old_ref in PZ_REF_DIR.glob("*.npy"):
        old_ref.unlink()

    episodes = [
        ("S28E01", 120.0),
        ("S28E02", 105.0),
        ("S28E05", 115.0),
        ("S28E07", 115.0),
        ("S29E01", 110.0),
        ("S29E05", 120.0),
    ]

    saved = 0
    clean_refs = []
    for ep, t in episodes:
        sp = DOWNLOADS_DIR / f"{ep}_Source.mp4"
        if not sp.exists():
            continue
        cap = cv2.VideoCapture(str(sp))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        det = get_yunet_detector(w, h)
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ret, frame = cap.read()
        cap.release()
        if not ret or frame is None:
            continue
        faces = detect_faces_safe(det, frame)
        if faces is not None and len(faces) == 1:
            v = extract_face_representation(frame, faces[0])
            if v is not None:
                out_path = PZ_REF_DIR / f"pz_ref_{ep.lower()}.npy"
                np.save(str(out_path), v)
                clean_refs.append((out_path.name, v))
                saved += 1
                print(f"[Reference] Saved clean host embedding: {out_path.name} (shape {v.shape})")
    print(f"[Done] Generated {saved} pure Paula Zahn reference vectors in {PZ_REF_DIR}")

    # Validate against golden S29E09 photos
    golden_dir = ROOT_DIR / "assets/broll_cache/s29e09/archival_photos"
    golden_photos = sorted(list(golden_dir.glob("*.jpg")))
    det_1080 = get_yunet_detector(1920, 1080)
    print("\nValidating against S29E09 golden photos (all must be < 0.70):")
    for gp in golden_photos:
        im = cv2.imread(str(gp))
        g_faces = detect_faces_safe(det_1080, im)
        max_sim = 0.0
        if g_faces is not None and len(g_faces) > 0:
            for gf in g_faces:
                gv = extract_face_representation(im, gf)
                if gv is not None:
                    for _, rv in clean_refs:
                        sim = float(np.dot(rv, gv))
                        if sim > max_sim:
                            max_sim = sim
        print(f"  {gp.name}: max_sim = {max_sim:.3f}")
        assert max_sim < 0.70, f"False positive on golden photo: {gp.name} has similarity {max_sim:.3f} >= 0.70!"
    print("ALL S29E09 GOLDEN PHOTOS CONFIRMED < 0.70!")

if __name__ == "__main__":
    build_clean_references()
