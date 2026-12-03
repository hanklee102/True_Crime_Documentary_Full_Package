"""
tests/test_s13e01_portraits_adversarial.py
=========================================
Empirical Adversarial Challenge Test Harness for Milestone 3:
Forensic Files Season 13 Episode 1 (S13E01 - "Frozen Assets")
Victim (nan_nhan/) and Perpetrator (hung_thu/) Portraits Verification.

Adversarial Sweeps:
1. Exact File Quotas & Anti-Scene Token Audit (nan_nhan >= 2, hung_thu >= 2, 0% prison fences or non-portrait tokens).
2. Geometry & Aspect Ratio Verification (exact 1920x1080 16:9 full-bleed).
3. Black Pillarbox & Boundary Luminance Stress Test (columns 0..15 and 1904..1919 luminance mean > 15.0).
4. Synthetic PIL Card & Physical Consistency Filter (0% PIL text cards, variance of Laplacian, sigma_color, kappa_grad).
5. Real Human Face Presence Detection (YuNet ONNX face detection score >= 0.50, bounding box >= 48x48).
6. 64-bit DCT Perceptual Hash (pHash) Pairwise Distance Sweep (all pairwise Hamming distances > 10).
7. Raw Broadcast Video Frame Comparison (pHash min distance > 10 against S13E01 episode frames).
8. Ancillary Deliverables Cross-Check (case_dossier.json + sha256 seal, 1280x720 thumbnail, contact sheet).
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
import pytest

# Ensure application core is on sys.path
TESTS_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = TESTS_DIR.parent
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes"
S13E01_ROOT = EPISODES_ROOT / "S13E01"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.provenance_auditor import ProvenanceAuditor, compute_phash_64, hamming_distance
from core.adapters.provenance_verifier_adapter import (
    detect_synthetic_pil_card,
    measure_physical_consistency_metrics,
)

NON_PORTRAIT_SCENE_TOKENS = (
    "cemetery",
    "memorial",
    "prison",
    "fence",
    "cellblock",
    "penitentiary",
    "courthouse",
    "city_hall",
    "skyline",
)

YUNET_MODEL_PATH = APP_ROOT / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
S13E01_VIDEO_PATH = APP_ROOT / "downloads" / "Medical Detectives -Forensic Files- in HD - Season 13- Episode 1 - Frozen Assets.mp4"

VICTIM_FILES = [
    "s13e01_case_portrait_victim_mary_ann_clibbery_01.jpg",
    "s13e01_case_portrait_victim_mary_ann_clibbery_02.jpg",
]

SUSPECT_FILES = [
    "s13e01_case_portrait_suspect_george_hansen_01.jpg",
    "s13e01_case_portrait_suspect_george_hansen_02.jpg",
]

ALL_PORTRAIT_PATHS = [
    S13E01_ROOT / "nan_nhan" / fn for fn in VICTIM_FILES
] + [
    S13E01_ROOT / "hung_thu" / fn for fn in SUSPECT_FILES
]


# =====================================================================
# 1. EXACT FILE QUOTAS & FILENAME TAXONOMY SWEEP
# =====================================================================

class TestPortraitFileQuotas:
    """Audits file counts, naming conventions, and ensures zero non-portrait scene contamination."""

    def test_nan_nhan_quota_and_filenames(self):
        nan_nhan_dir = S13E01_ROOT / "nan_nhan"
        assert nan_nhan_dir.is_dir(), f"Directory missing: {nan_nhan_dir}"
        files = sorted([f.name for f in nan_nhan_dir.glob("*.jpg")])
        assert len(files) >= 2, f"Expected >= 2 victim portraits, found {len(files)}: {files}"
        for expected in VICTIM_FILES:
            assert expected in files, f"Missing expected victim portrait: {expected}"
        for f in files:
            assert not any(tok in f.lower() for tok in NON_PORTRAIT_SCENE_TOKENS), (
                f"Non-portrait token found in nan_nhan/{f}"
            )

    def test_hung_thu_quota_and_filenames(self):
        hung_thu_dir = S13E01_ROOT / "hung_thu"
        assert hung_thu_dir.is_dir(), f"Directory missing: {hung_thu_dir}"
        files = sorted([f.name for f in hung_thu_dir.glob("*.jpg")])
        assert len(files) >= 2, f"Expected >= 2 suspect portraits, found {len(files)}: {files}"
        for expected in SUSPECT_FILES:
            assert expected in files, f"Missing expected suspect portrait: {expected}"
        for f in files:
            assert not any(tok in f.lower() for tok in NON_PORTRAIT_SCENE_TOKENS), (
                f"Non-portrait token found in hung_thu/{f}"
            )

    def test_prison_fence_excluded_from_hung_thu(self):
        hung_thu_dir = S13E01_ROOT / "hung_thu"
        fence_matches = list(hung_thu_dir.glob("*fence*"))
        assert len(fence_matches) == 0, (
            f"Defect: Prison fence asset still present in hung_thu/: {fence_matches}"
        )


# =====================================================================
# 2. IMAGE GEOMETRY & FULL-BLEED 16:9 RATIO
# =====================================================================

class TestPortraitGeometry:
    """Verifies that all 4 portraits are exactly 1920x1080 16:9 full-bleed."""

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_portrait_resolution_and_aspect_ratio(self, img_path: Path):
        assert img_path.is_file(), f"Image does not exist: {img_path}"
        img = cv2.imread(str(img_path))
        assert img is not None, f"Failed to load image: {img_path}"

        h, w, c = img.shape
        assert (w, h) == (1920, 1080), f"{img_path.name}: Expected 1920x1080, got {w}x{h}"
        assert c == 3, f"{img_path.name}: Expected 3 color channels, got {c}"
        aspect_ratio = w / float(h)
        assert abs(aspect_ratio - (16.0 / 9.0)) < 1e-4, (
            f"{img_path.name}: Aspect ratio {aspect_ratio:.4f} is not 16:9"
        )


# =====================================================================
# 3. BLACK PILLARBOX BORDER & LUMINANCE STRESS TEST
# =====================================================================

class TestPortraitBorderLuminance:
    """Adversarial stress test for black pillarbox borders and overall luma health."""

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_pillarbox_border_columns_luminance(self, img_path: Path):
        img = cv2.imread(str(img_path))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Columns 0..15 and 1904..1919 must have luminance mean > 15.0
        left_16_mean = float(np.mean(gray[:, 0:16]))
        right_16_mean = float(np.mean(gray[:, 1904:1920]))

        assert left_16_mean > 15.0, (
            f"{img_path.name}: Left pillarbox detected! Cols 0..15 luminance mean={left_16_mean:.2f} <= 15.0"
        )
        assert right_16_mean > 15.0, (
            f"{img_path.name}: Right pillarbox detected! Cols 1904..1919 luminance mean={right_16_mean:.2f} <= 15.0"
        )

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_extended_borders_and_overall_luminance(self, img_path: Path):
        img = cv2.imread(str(img_path))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Extended 32px side strips
        left_32_mean = float(np.mean(gray[:, 0:32]))
        right_32_mean = float(np.mean(gray[:, 1888:1920]))
        assert left_32_mean > 15.0, f"{img_path.name}: Left 32px mean={left_32_mean:.2f} <= 15.0"
        assert right_32_mean > 15.0, f"{img_path.name}: Right 32px mean={right_32_mean:.2f} <= 15.0"

        # Top and bottom 16px row strips (no letterboxing)
        top_16_mean = float(np.mean(gray[0:16, :]))
        bot_16_mean = float(np.mean(gray[1064:1080, :]))
        assert top_16_mean > 15.0, f"{img_path.name}: Top letterbox mean={top_16_mean:.2f} <= 15.0"
        assert bot_16_mean > 15.0, f"{img_path.name}: Bottom letterbox mean={bot_16_mean:.2f} <= 15.0"

        # Overall image luminance must be in healthy photo range [40.0, 210.0]
        overall_luma = float(np.mean(gray))
        assert 40.0 <= overall_luma <= 210.0, (
            f"{img_path.name}: Abnormal overall luminance {overall_luma:.2f} (expected [40, 210])"
        )


# =====================================================================
# 4. SYNTHETIC PIL CARD & PHYSICAL CONSISTENCY FILTER
# =====================================================================

class TestPortraitArtifactRejection:
    """Verifies that none of the portraits are synthetic PIL cards, text cards, or flat fields."""

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_synthetic_pil_card_detection(self, img_path: Path):
        res = detect_synthetic_pil_card(str(img_path))
        assert not res.get("is_synthetic_card", False), (
            f"{img_path.name}: Flagged as synthetic PIL card! Details: {res}"
        )
        assert res.get("parchment_ratio", 0.0) < 0.05, (
            f"{img_path.name}: Suspicious parchment ratio {res.get('parchment_ratio')}"
        )

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_variance_of_laplacian_and_physical_metrics(self, img_path: Path):
        img = cv2.imread(str(img_path))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

        # Natural photographic images have texture detail with laplacian variance >= 10.0
        lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        assert lap_var >= 10.0, (
            f"{img_path.name}: Laplacian variance {lap_var:.2f} < 10.0 (indicates flat synthetic card or severe blur)"
        )

        metrics = measure_physical_consistency_metrics(img)
        assert metrics.get("physical_consistency_passed", False), (
            f"{img_path.name}: Physical consistency failed! Metrics: {metrics}"
        )
        assert metrics.get("sigma_color", 0.0) >= 6.0, (
            f"{img_path.name}: Low color variance sigma_color={metrics.get('sigma_color')}"
        )
        assert metrics.get("kappa_grad", 99.0) <= 15.0, (
            f"{img_path.name}: Unnatural gradient kurtosis kappa_grad={metrics.get('kappa_grad')}"
        )


# =====================================================================
# 5. REAL HUMAN FACE PRESENCE DETECTION
# =====================================================================

class TestFacePresenceVerification:
    """Verifies that all 4 portraits contain confirmed human faces using YuNet ONNX."""

    @classmethod
    def setup_class(cls):
        assert YUNET_MODEL_PATH.is_file(), f"YuNet model not found: {YUNET_MODEL_PATH}"

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_face_detection_yunet(self, img_path: Path):
        img = cv2.imread(str(img_path))
        h, w = img.shape[:2]

        det = cv2.FaceDetectorYN.create(
            str(YUNET_MODEL_PATH),
            "",
            (w, h),
            score_threshold=0.50,
            nms_threshold=0.30,
        )
        _, faces = det.detect(img)

        assert faces is not None and len(faces) >= 1, (
            f"{img_path.name}: No human face detected with score >= 0.50!"
        )

        # Inspect highest-confidence face
        best_face = max(faces, key=lambda f: float(f[-1]))
        fx, fy, fw, fh = int(best_face[0]), int(best_face[1]), int(best_face[2]), int(best_face[3])
        conf = float(best_face[-1])

        assert conf >= 0.50, f"{img_path.name}: Best face confidence {conf:.3f} < 0.50"
        assert fw >= 48 and fh >= 48, (
            f"{img_path.name}: Detected face too small: {fw}x{fh} < 48x48"
        )
        # Face center must not be severely out of bounds
        center_x = fx + fw / 2.0
        center_y = fy + fh / 2.0
        assert 0.0 <= center_x <= w and 0.0 <= center_y <= h, (
            f"{img_path.name}: Face center ({center_x}, {center_y}) out of canvas [0..{w}, 0..{h}]"
        )


# =====================================================================
# 6. 64-BIT DCT PERCEPTUAL HASH PAIRWISE DISTANCE SWEEP
# =====================================================================

class TestPHashUniquenessAndDistance:
    """Computes 64-bit DCT pHash and verifies all pairwise Hamming distances > 10."""

    @classmethod
    def setup_class(cls):
        cls.hashes: Dict[str, int] = {}
        for p in ALL_PORTRAIT_PATHS:
            img = cv2.imread(str(p))
            ph = compute_phash_64(img)
            cls.hashes[p.name] = ph

    def test_phash_nonzero_and_entropy(self):
        for name, ph in self.hashes.items():
            assert ph != 0, f"{name}: pHash is 0"
            assert ph != 0xFFFFFFFFFFFFFFFF, f"{name}: pHash is all 1s"
            # Bit count should be well distributed (not degenerate)
            ones = bin(ph).count("1")
            assert 15 <= ones <= 49, f"{name}: Degenerate bit count {ones}/64 in pHash 0x{ph:016x}"

    def test_all_pairwise_hamming_distances_greater_than_10(self):
        names = list(self.hashes.keys())
        failures = []
        matrix = {}

        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                n1, n2 = names[i], names[j]
                h1, h2 = self.hashes[n1], self.hashes[n2]
                dist = hamming_distance(h1, h2)
                matrix[f"{n1} vs {n2}"] = dist
                if dist <= 10:
                    failures.append(f"{n1} vs {n2}: Hamming distance {dist} <= 10 (cannibalization)")

        assert not failures, f"Pairwise pHash collisions found: {failures}. Matrix: {matrix}"

    def test_intra_victim_and_intra_suspect_separation(self):
        # Specific check that Mary Ann #1 and #2 are distinct
        v1_h = self.hashes[VICTIM_FILES[0]]
        v2_h = self.hashes[VICTIM_FILES[1]]
        v_dist = hamming_distance(v1_h, v2_h)
        assert v_dist > 10, f"Victim portraits too similar: dist={v_dist} <= 10"

        # Specific check that George Hansen #1 and #2 are distinct
        s1_h = self.hashes[SUSPECT_FILES[0]]
        s2_h = self.hashes[SUSPECT_FILES[1]]
        s_dist = hamming_distance(s1_h, s2_h)
        assert s_dist > 10, f"Suspect portraits too similar: dist={s_dist} <= 10"


# =====================================================================
# 7. PROVENANCE AGAINST RAW BROADCAST VIDEO FRAMES
# =====================================================================

class TestProvenanceAgainstBroadcast:
    """Verifies that all 4 portraits have min pHash Hamming distance > 10 against broadcast video."""

    @classmethod
    def setup_class(cls):
        assert S13E01_VIDEO_PATH.is_file(), f"S13E01 video missing: {S13E01_VIDEO_PATH}"
        broll_cache = APP_ROOT / "assets" / "broll_cache"
        cls.auditor = ProvenanceAuditor(
            downloads_dir=str(APP_ROOT / "downloads"),
            cache_index_path=str(broll_cache / "cache_index.json"),
        )
        cls.auditor.ensure_episode_indexed(str(S13E01_VIDEO_PATH), sample_interval_sec=2.0)

    @pytest.mark.parametrize("img_path", ALL_PORTRAIT_PATHS, ids=lambda p: p.name)
    def test_portrait_broadcast_distance_greater_than_10(self, img_path: Path):
        res = self.auditor.audit_clip_against_downloads(str(img_path), threshold=10)
        min_dist = res.get("min_distance")
        assert min_dist is not None, f"{img_path.name}: Failed to get min_distance from ProvenanceAuditor"
        assert min_dist > 10, (
            f"{img_path.name}: pHash distance {min_dist} <= 10 against broadcast frame! (Cannibalization)"
        )


# =====================================================================
# 8. ANCILLARY DELIVERABLES INTEGRITY (DOSSIER, THUMBNAIL, CONTACT SHEET)
# =====================================================================

class TestMilestone3AncillaryArtifacts:
    """Verifies case dossier schema & SHA-256 seal, YouTube thumbnail, and contact sheet."""

    def test_case_dossier_and_sha256_seal(self):
        dossier_path = S13E01_ROOT / "ho_so_tai_lieu" / "case_dossier.json"
        sha_path = S13E01_ROOT / "ho_so_tai_lieu" / "case_dossier.json.sha256"

        assert dossier_path.is_file(), f"Missing case dossier: {dossier_path}"
        assert sha_path.is_file(), f"Missing dossier SHA256: {sha_path}"

        # Verify SHA-256 seal matches disk file
        with open(dossier_path, "rb") as f:
            computed_sha = hashlib.sha256(f.read()).hexdigest()
        with open(sha_path, "r", encoding="utf-8") as f:
            expected_sha = f.read().strip().split()[0]
        assert computed_sha == expected_sha, (
            f"Dossier SHA-256 mismatch! computed={computed_sha}, expected={expected_sha}"
        )

        # Verify content schema
        with open(dossier_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert data.get("schema_version") == "1.0.0"
        assert data.get("episode_id", "").lower() == "s13e01"
        assert "Mary Ann Clibbery" in data.get("case_name", "")
        assert "George Hansen" in data.get("case_name", "")

        milestones = data.get("chronological_milestones", [])
        assert len(milestones) >= 5, f"Expected >= 5 milestones, found {len(milestones)}"

        neg_veto = data.get("negative_veto_profile") or {}
        banned = neg_veto.get("banned_veto_categories", [])
        for cat in ("FIREARMS", "BLADED_WEAPONS", "TRAFFIC_COLLISION", "CLINICAL_SURGICAL_PROCEDURES"):
            assert cat in banned, f"Required banned category {cat} missing from negative_veto_profile"

    def test_youtube_thumbnail_1280x720(self):
        thumb_path = S13E01_ROOT / "thanh_pham_kiem_dinh" / "s13e01_youtube_thumbnail_1280x720.jpg"
        assert thumb_path.is_file(), f"Missing YouTube thumbnail: {thumb_path}"

        img = cv2.imread(str(thumb_path))
        assert img is not None, f"Failed to load thumbnail: {thumb_path}"
        h, w, c = img.shape
        assert (w, h) == (1280, 720), f"Thumbnail resolution is {w}x{h}, expected 1280x720"
        assert c == 3

        # Test thumbnail is not a synthetic PIL card
        res = detect_synthetic_pil_card(str(thumb_path))
        assert not res.get("is_synthetic_card", False), "Thumbnail detected as synthetic PIL card!"

    def test_contact_sheet_exists_and_valid(self):
        contact_path = S13E01_ROOT / "thanh_pham_kiem_dinh" / "_s13e01_case_assets_contact_sheet.jpg"
        assert contact_path.is_file(), f"Missing contact sheet: {contact_path}"

        img = cv2.imread(str(contact_path))
        assert img is not None, f"Failed to load contact sheet: {contact_path}"
        h, w, c = img.shape
        assert w == 1920, f"Contact sheet width={w}, expected 1920"
        assert h >= 1080, f"Contact sheet height={h} < 1080"
