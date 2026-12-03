"""Unit tests for core.services.portrait_restorer and enhance_portraits_and_strip_wm CLI."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

PKG_ROOT = Path(__file__).resolve().parents[1]


def _load_mod(name: str, rel_path: str):
    fp = PKG_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(name, str(fp))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pr = _load_mod("test_pr_mod", "core/services/portrait_restorer.py")
cli = _load_mod(
    "test_enh_cli",
    ".agents/skills/forensic-portrait-enhancer/scripts/enhance_portraits_and_strip_wm.py",
)


def _make_portrait_img(sharp: bool = True) -> np.ndarray:
    rng = np.random.default_rng(42)
    img = np.full((720, 1280, 3), 120, dtype=np.uint8)
    # Draw high-contrast structured facial region inside [440..840, 160..560]
    cv2.ellipse(img, (640, 360), (140, 180), 0, 0, 360, (175, 190, 210), -1)
    cv2.circle(img, (590, 320), 16, (30, 30, 30), -1)
    cv2.circle(img, (690, 320), 16, (30, 30, 30), -1)
    cv2.ellipse(img, (640, 430), (45, 18), 0, 0, 180, (50, 50, 90), 4)
    if sharp:
        tex = rng.normal(0, 18, size=img.shape).astype(np.int16)
        img = np.clip(img.astype(np.int16) + tex, 0, 255).astype(np.uint8)
    else:
        img = cv2.GaussianBlur(img, (21, 21), 6.0)
    return img


def test_conditional_skips_already_sharp_portrait(tmp_path: Path):
    p = tmp_path / "sharp.jpg"
    img = _make_portrait_img(sharp=True)
    cv2.imwrite(str(p), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])

    restorer = pr.ConditionalFaceRestorer(sharpness_threshold=115.0)
    restorer.verifier.detect_faces = MagicMock(return_value=[((480, 180, 320, 360), np.zeros(15, dtype=np.float32))])

    res = restorer.restore_image(str(p))
    assert res.status == "SKIPPED_ALREADY_SHARP"
    assert res.face_laplacian_before >= 115.0


def test_blurry_portrait_reports_needs_weights_without_silent_fallback(tmp_path: Path):
    p = tmp_path / "blurry.jpg"
    img = _make_portrait_img(sharp=False)
    cv2.imwrite(str(p), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])

    restorer = pr.ConditionalFaceRestorer(sharpness_threshold=115.0)
    restorer.model_path = None
    restorer.verifier.detect_faces = MagicMock(return_value=[((480, 180, 320, 360), np.zeros(15, dtype=np.float32))])

    res = restorer.restore_image(str(p))
    assert res.status == "NEEDS_MODEL_WEIGHTS"
    assert "0% silent fallback" in res.reason


def test_sface_biometric_gate_vetoes_identity_drift(tmp_path: Path):
    p = tmp_path / "blurry_drift.jpg"
    img = _make_portrait_img(sharp=False)
    cv2.imwrite(str(p), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    orig_bytes = p.read_bytes()

    restorer = pr.ConditionalFaceRestorer(sharpness_threshold=115.0, min_sface_sim=0.70)
    restorer.model_path = tmp_path / "codeformer.onnx"
    restorer._ensure_session = MagicMock(return_value=True)
    restorer._provider_used = "DmlExecutionProvider"
    restorer._run_onnx_512 = MagicMock(side_effect=lambda roi: cv2.detailEnhance(roi, sigma_s=10, sigma_r=0.15))

    fake_row = np.zeros(15, dtype=np.float32)
    restorer.verifier._sface = object()
    restorer.verifier.detect_faces = MagicMock(return_value=[((480, 180, 320, 360), fake_row)])
    restorer.verifier.compute_sface_similarity = MagicMock(return_value=0.52)

    res = restorer.restore_image(str(p))
    assert res.status == "VETOED_IDENTITY_DRIFT"
    assert res.sface_similarity == 0.52
    assert p.read_bytes() == orig_bytes


def test_restoration_succeeds_and_creates_backup_when_sface_passes(tmp_path: Path):
    p = tmp_path / "blurry_ok.jpg"
    img = _make_portrait_img(sharp=False)
    cv2.imwrite(str(p), img, [int(cv2.IMWRITE_JPEG_QUALITY), 95])

    restorer = pr.ConditionalFaceRestorer(sharpness_threshold=115.0, min_sface_sim=0.70)
    restorer.model_path = tmp_path / "codeformer.onnx"
    restorer._ensure_session = MagicMock(return_value=True)
    restorer._provider_used = "DmlExecutionProvider"
    restorer._run_onnx_512 = MagicMock(
        side_effect=lambda roi: cv2.addWeighted(roi, 1.8, cv2.GaussianBlur(roi, (0, 0), 3.0), -0.8, 0)
    )

    fake_row = np.zeros(15, dtype=np.float32)
    restorer.verifier._sface = object()
    restorer.verifier.detect_faces = MagicMock(return_value=[((480, 180, 320, 360), fake_row)])
    restorer.verifier.compute_sface_similarity = MagicMock(return_value=0.84)

    res = restorer.restore_image(str(p), create_backup=True)
    assert res.status == "RESTORED"
    assert res.sface_similarity == 0.84
    assert res.face_laplacian_after > res.face_laplacian_before
    assert res.backup_path is not None and Path(res.backup_path).is_file()


def test_s13e01_immutability_lock_blocks_mutation():
    with pytest.raises(RuntimeError, match="permanently locked"):
        cli.audit_and_process_portraits("S13E01", restore_ai=True, dry_run=False)
