"""
tests/test_milestone5_challenger_packaging_s13.py
=================================================
Empirical Verification Test Suite for Milestone 5 (Challenger 2):
YouTube Competitor Packaging & Thumbnail Verification for Forensic Files S13E01 ("Frozen Assets")
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

WORKSPACE_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
EPISODES_ROOT = WORKSPACE_ROOT / "episodes" / "S13E01"
HO_SO_DIR = EPISODES_ROOT / "ho_so_tai_lieu"
THANH_PHAM_DIR = EPISODES_ROOT / "thanh_pham_kiem_dinh"

EXPECTED_22_TAGS = [
    "Forensic Files",
    "Forensic Files full episodes",
    "Forensic Files 2026",
    "Forensic Files true crime",
    "Forensic Files documentary",
    "true crime",
    "true crime documentary",
    "forensic investigation",
    "forensic evidence",
    "criminal investigation",
    "murder investigation",
    "real murder cases",
    "cold cases",
    "criminal forensics",
    "true crime stories",
    "famous murder cases",
    "forensic detective",
    "investigation documentary",
    "true crime series",
    "medical investigation",
    "crime TV shows",
    "Forensic Files episodes",
]

CANONICAL_6_HASHTAGS = "#ForensicFiles #ForensicFiles2026 #TrueCrime #TrueCrimeDocumentary #ColdCaseFiles #CrimeDocumentary"


def test_youtube_packaging_title_structure():
    """Probe title starts with prefix and ends with suffix."""
    pkg_path = HO_SO_DIR / "youtube_packaging.json"
    assert pkg_path.is_file(), f"Missing youtube_packaging.json at {pkg_path}"

    with open(pkg_path, "r", encoding="utf-8") as f:
        pkg = json.load(f)

    title = pkg.get("title", "")
    assert title.startswith("Forensic Files 2026 FULL EPISODE 💀"), (
        f"Title missing prefix: {title}"
    )
    assert title.endswith("🆘 True Crime Documentary"), (
        f"Title missing suffix: {title}"
    )


def test_youtube_packaging_description_and_hashtags():
    """Probe description line 1 repeats exact title, followed by summary and 6 canonical hashtags."""
    pkg_path = HO_SO_DIR / "youtube_packaging.json"
    with open(pkg_path, "r", encoding="utf-8") as f:
        pkg = json.load(f)

    title = pkg.get("title", "")
    desc = pkg.get("description", "")
    lines = desc.split("\n")
    assert len(lines) >= 3, f"Description has insufficient lines: {len(lines)}"
    assert lines[0] == title, f"Line 1 does not match exact title: {lines[0]} != {title}"

    # Factual case summary check (non-empty, contains case context)
    assert "Mary Ann Clibbery" in desc or "Zullo" in desc or "Hansen" in desc or "frozen" in desc.lower(), (
        f"Description does not contain factual case summary for S13E01: {desc}"
    )

    # 6 canonical hashtags
    assert pkg.get("hashtags") == CANONICAL_6_HASHTAGS, (
        f"Hashtags mismatch in json: {pkg.get('hashtags')}"
    )
    assert CANONICAL_6_HASHTAGS in desc, f"Canonical hashtags missing from description: {desc}"


def test_youtube_packaging_tags():
    """Probe tags: exactly 22 tags matching @AmericanMonster-h7y formula and <= 500 characters."""
    pkg_path = HO_SO_DIR / "youtube_packaging.json"
    with open(pkg_path, "r", encoding="utf-8") as f:
        pkg = json.load(f)

    tags = pkg.get("tags", [])
    assert len(tags) == 22, f"Expected exactly 22 tags, got {len(tags)}"
    assert tags == EXPECTED_22_TAGS, "Tags do not match authoritative @AmericanMonster-h7y list"

    comma_joined = ",".join(tags)
    comma_space_joined = ", ".join(tags)
    assert len(comma_joined) <= 500, f"Comma-joined tags length {len(comma_joined)} > 500"
    assert len(comma_space_joined) <= 500, f"Comma-space joined tags length {len(comma_space_joined)} > 500"
    assert pkg.get("tags_count") == 22, f"tags_count metadata != 22: {pkg.get('tags_count')}"
    assert pkg.get("tags_char_length") == len(comma_space_joined), (
        f"tags_char_length metadata mismatch: {pkg.get('tags_char_length')} != {len(comma_space_joined)}"
    )


def test_thumbnail_dimensions_and_channels():
    """Probe thumbnail resolution is exactly 1280x720 RGB at both canonical paths."""
    targets = [
        HO_SO_DIR / "s13e01_frozen_assets_youtube_thumbnail_1280x720.jpg",
        THANH_PHAM_DIR / "s13e01_youtube_thumbnail_1280x720.jpg",
    ]

    for p in targets:
        assert p.is_file(), f"Missing thumbnail file: {p}"
        assert p.stat().st_size > 100_000, f"Thumbnail size suspiciously small: {p.stat().st_size} bytes"

        with Image.open(p) as img:
            w, h = img.size
            assert (w, h) == (1280, 720), f"Thumbnail dimensions {w}x{h} != (1280, 720) in {p}"
            assert img.mode == "RGB", f"Thumbnail mode {img.mode} != RGB in {p}"


def test_thumbnail_gemini_watermark_absence():
    """Probe bottom-right quadrant (x >= 1150, y >= 590) for 0% Gemini star watermark (✦)."""
    targets = [
        HO_SO_DIR / "s13e01_frozen_assets_youtube_thumbnail_1280x720.jpg",
        THANH_PHAM_DIR / "s13e01_youtube_thumbnail_1280x720.jpg",
    ]

    # Import reference detector
    sys_path_enhancer = WORKSPACE_ROOT / ".agents" / "skills" / "forensic-portrait-enhancer" / "scripts"
    if str(sys_path_enhancer) not in sys.path:
        sys.path.insert(0, str(sys_path_enhancer))
    from enhance_portraits_and_strip_wm import _detect_gemini_star_watermark

    for p in targets:
        img_bgr = cv2.imread(str(p))
        assert img_bgr is not None, f"Could not load image: {p}"

        detected, score, _ = _detect_gemini_star_watermark(img_bgr)
        assert not detected, f"Gemini star watermark detected in {p} with score {score}!"
        assert score == 0.0, f"Watermark score non-zero: {score} in {p}"

        # Additional empirical probe on the bottom-right ROI [y: 590..720, x: 1150..1280]
        roi = img_bgr[590:720, 1150:1280]
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1]

        # Gemini watermark has high brightness (> 215) and very low saturation (< 38)
        star_candidates = ((gray > 215) & (sat < 38)).astype(np.uint8) * 255
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(star_candidates)

        for lbl in range(1, num_labels):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            assert area < 20, f"Suspicious bright cluster (area={area} px) found in {p} watermark ROI"


def test_thumbnail_3_badges_presence():
    """Probe presence of the 3 @AmericanMonster-h7y badges on the thumbnail."""
    p = HO_SO_DIR / "s13e01_frozen_assets_youtube_thumbnail_1280x720.jpg"
    img_bgr = cv2.imread(str(p))
    assert img_bgr is not None

    # Badge 1: Top-Left Crimson "NEW" brush stroke (x: 0..365, y: 0..235)
    tl_roi = img_bgr[0:235, 0:365]
    b, g, r = cv2.split(tl_roi)
    crimson_mask = (r > 120) & (r > g + 35) & (r > b + 35)
    assert np.sum(crimson_mask) > 1000, "Top-left crimson NEW brush badge not detected"

    # Badge 2: Top-Right Metallic Gold "2026" balloon (x: 930..1280, y: 0..175)
    tr_roi = img_bgr[0:175, 930:1280]
    tb, tg, tr = cv2.split(tr_roi)
    gold_mask = (tr > 125) & (tg > 95) & (tb < 90)
    assert np.sum(gold_mask) > 500, "Top-right metallic gold 2026 badge not detected"

    # Badge 3: Bottom FORENSIC | FILES gradient logo (x: 35..910, y: 520..715)
    btm_roi = img_bgr[520:715, 35:910]
    bb, bg, br = cv2.split(btm_roi)
    logo_mask = (br > 150) & (bg > 120)
    assert np.sum(logo_mask) > 2000, "Bottom FORENSIC | FILES typography logo not detected"
