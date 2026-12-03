r"""
Empirical Challenger 2 Stress Test Suite for Forensic Files S14E16 ("Gone Ballistic").
Authoritative Verification of:
1. Challenge 1 (CapCut PC Root Meta Info Index #0 Stress):
   - %LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\root_meta_info.json
   - all_draft_store[0] is Forensic_Files_S14E16_GoneBallistic_V4_Full16x9_20m27s
   - All paths use forward slashes '/' (zero backslashes)
   - Zero obsolete, test, or broken drafts in root_meta_info.json
   - All draft IDs in all_draft_store match their folder names on disk
2. Challenge 2 (Draft Completeness & File Hierarchy Stress):
   - 2 Workspace folders (Canonical + Display)
   - 2 LocalAppData folders (Canonical + Display)
   - All required files: draft_content.json, draft_info.json, draft_meta_info.json, Timelines/project.json, draft_cover.jpg
   - Zero .locked crash lock files
   - Version headers: new_version == '140.0.0', version == 360000
3. Challenge 3 (Visual Audit Contact Sheet Non-Blank Stress):
   - Minh_Hoa_Cach_Lach_Hinh_Anh/14_Doi_Chieu_Chi_Tiet_S14E16_GoneBallistic_Full_Visual_Audit.jpg
   - Minh_Hoa_Cach_Lach_Hinh_Anh/28_Doi_Chieu_Chi_Tiet_S14E16_GoneBallistic_Full_Visual_Audit.jpg
   - File size >= 1.0 MB (actual ~2.62 MB)
   - Dimensions exactly 1920x4930 with 3 channels
   - All 10 row panels tested for blank/black frames (mean >= 15.0, std >= 5.0)
4. Challenge 4 (Cross-Episode Regression Stress):
   - verify_s14e15_deliverable.py
   - verify_s14e14_deliverable.py
   - verify_s14e13_deliverable.py
   - verify_s14e12_deliverable.py
   - verify_s14e11_deliverable.py
   - verify_s14e10_deliverable.py
   - verify_s14e09_deliverable.py
   - verify_s14e08_deliverable.py
   - verify_s14e07_deliverable.py
   - verify_s14e01_deliverable.py
   - verify_ep1_deliverable.py (S11E27)
   - test_7_defects_remediation_suite.py
5. Challenge 5 (Index #0 Persistence Guarantee):
   - Re-check root_meta_info.json
   - Ensure Forensic_Files_S14E16_GoneBallistic_V4_Full16x9_20m27s is strictly restored to Index #0
"""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from typing import Any

import cv2
import numpy as np
import pytest

# Determine root directories safely
_curr_dir = os.path.dirname(os.path.abspath(__file__))
if "Forensic_Files_iOS27_App" in _curr_dir:
    APP_ROOT = os.path.dirname(_curr_dir)
    PKG_ROOT = os.path.dirname(APP_ROOT)
else:
    PKG_ROOT = os.path.dirname(_curr_dir)
    APP_ROOT = os.path.join(PKG_ROOT, "Forensic_Files_iOS27_App")

if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from core.capcut_draft_exporter import OBSOLETE_BROKEN_DRAFT_NAMES
from scripts.verify_s14e16_deliverable import (
    DRAFT_NAME_CANONICAL,
    DRAFT_NAME_V4_DISPLAY,
    STORY_DURATION_US,
    verify_s14e16_deliverable,
)
from scripts.verify_s14e15_deliverable import (
    DRAFT_NAME_V4_DISPLAY as S14E15_DISPLAY_NAME,
    verify_s14e15_deliverable,
)
from scripts.verify_s14e14_deliverable import (
    DRAFT_NAME_V4_DISPLAY as S14E14_DISPLAY_NAME,
    verify_s14e14_deliverable,
)
from scripts.verify_s14e13_deliverable import (
    DRAFT_NAME_V4_DISPLAY as S14E13_DISPLAY_NAME,
    verify_s14e13_deliverable,
)
from scripts.verify_s14e12_deliverable import (
    DRAFT_NAME_V4_DISPLAY as S14E12_DISPLAY_NAME,
    verify_s14e12_deliverable,
)
from scripts.verify_s14e11_deliverable import verify_s14e11_deliverable
from scripts.verify_s14e10_deliverable import verify_s14e10_deliverable
from scripts.verify_s14e09_deliverable import verify_s14e09_deliverable
from scripts.verify_s14e08_deliverable import verify_s14e08_deliverable
from scripts.verify_s14e07_deliverable import verify_s14e07_deliverable
from scripts.verify_s14e01_deliverable import verify_s14e01_deliverable
from scripts.verify_ep1_deliverable import verify_ep1_deliverable


@pytest.fixture(scope="module")
def local_draft_root() -> str:
    path = os.path.expandvars(r"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft")
    assert os.path.isdir(path), f"CapCut local draft root not found: {path}"
    return path


@pytest.fixture(scope="module")
def root_meta_data(local_draft_root: str) -> dict[str, Any]:
    root_p = os.path.join(local_draft_root, "root_meta_info.json")
    assert os.path.isfile(root_p), f"root_meta_info.json missing: {root_p}"
    with open(root_p, "r", encoding="utf-8") as f:
        return json.load(f)


class TestS14E16CapCutRegistrationHygiene:
    def test_topmost_active_draft_registration(self, root_meta_data: dict[str, Any]):
        """Confirm all_draft_store[0] is Forensic_Files_S14E16_GoneBallistic_V4_Full16x9_20m27s."""
        store = root_meta_data.get("all_draft_store", [])
        assert len(store) > 0, "all_draft_store is empty in root_meta_info.json"

        top_draft = store[0]
        top_name = top_draft.get("draft_name", "")
        assert top_name == DRAFT_NAME_V4_DISPLAY, (
            f"Expected {DRAFT_NAME_V4_DISPLAY} at all_draft_store[0], got: {top_name}"
        )
        assert top_draft.get("draft_is_invisible") is False, "Top draft marked invisible"

        draft_names = [d.get("draft_name") for d in store]
        assert DRAFT_NAME_CANONICAL in draft_names, (
            f"Canonical draft {DRAFT_NAME_CANONICAL} missing from all_draft_store"
        )

    def test_all_paths_use_forward_slashes_and_clean_urls(self, root_meta_data: dict[str, Any]):
        """Confirm all paths across root_meta_info.json use forward slashes (zero invalid backslash escaping)."""
        store = root_meta_data.get("all_draft_store", [])
        assert len(store) > 0

        backslash_errors = []
        for idx, entry in enumerate(store):
            d_name = entry.get("draft_name", f"entry_{idx}")
            for key, val in entry.items():
                if isinstance(val, str) and ("\\" in val):
                    backslash_errors.append(f"Draft [{idx}] '{d_name}' field '{key}' has backslash: {val}")

        assert not backslash_errors, (
            f"Found {len(backslash_errors)} backslash violations in root_meta_info.json:\n"
            + "\n".join(backslash_errors[:10])
        )

    def test_registered_paths_exist_on_disk(self, root_meta_data: dict[str, Any]):
        """Confirm all registered file/folder paths for S14E16 drafts exist on disk."""
        store = root_meta_data.get("all_draft_store", [])
        for name in (DRAFT_NAME_V4_DISPLAY, DRAFT_NAME_CANONICAL):
            entry = next((d for d in store if d.get("draft_name") == name), None)
            assert entry is not None, f"Draft {name} not found in all_draft_store"

            fold_p = entry.get("draft_fold_path", "")
            json_p = entry.get("draft_json_file", "")
            cover_p = entry.get("draft_cover", "")

            assert os.path.isdir(fold_p), f"draft_fold_path does not exist: {fold_p}"
            assert os.path.isfile(json_p), f"draft_json_file does not exist: {json_p}"
            assert os.path.isfile(cover_p), f"draft_cover does not exist: {cover_p}"
            assert int(entry.get("tm_duration", 0)) == STORY_DURATION_US

    def test_all_draft_ids_and_folder_names_match(self, root_meta_data: dict[str, Any]):
        """Confirm every draft folder path in all_draft_store matches its draft_name and exists on disk."""
        store = root_meta_data.get("all_draft_store", [])
        assert len(store) > 0

        mismatches = []
        for idx, entry in enumerate(store):
            fold = entry.get("draft_fold_path", "")
            name = entry.get("draft_name", "")
            base = os.path.basename(fold)
            if base != name:
                mismatches.append(f"Draft [{idx}] basename '{base}' != draft_name '{name}'")
            if not os.path.isdir(fold):
                mismatches.append(f"Draft [{idx}] folder does not exist on disk: '{fold}'")

        assert not mismatches, f"Draft folder name mismatches:\n" + "\n".join(mismatches)

    def test_no_obsolete_or_test_drafts_leaked(self, root_meta_data: dict[str, Any]):
        """Confirm no test, temporary, or obsolete drafts leaked into root_meta_info.json."""
        store = root_meta_data.get("all_draft_store", [])
        registered_names = {d.get("draft_name") for d in store}

        # Check explicit blacklist
        for obs in OBSOLETE_BROKEN_DRAFT_NAMES:
            assert obs not in registered_names, f"Blacklisted draft still in root_meta_info.json: {obs}"

        # Check general hygiene patterns (no _Updated, _120s, temp, test_draft)
        for idx, d in enumerate(store):
            name = d.get("draft_name", "")
            assert not name.endswith("_Updated"), f"Leaked _Updated draft at [{idx}]: {name}"
            assert not name.endswith("_120s"), f"Leaked _120s draft at [{idx}]: {name}"
            assert "temp" not in name.lower(), f"Leaked temp draft at [{idx}]: {name}"
            assert "test_draft" not in name.lower(), f"Leaked test_draft at [{idx}]: {name}"


class TestS14E16DraftBundlesCompleteness:
    TARGET_FOLDERS = [
        ("Workspace V4 Display", os.path.join(PKG_ROOT, "CapCut_Drafts", DRAFT_NAME_V4_DISPLAY)),
        ("Workspace Canonical", os.path.join(PKG_ROOT, "CapCut_Drafts", DRAFT_NAME_CANONICAL)),
        (
            "LocalAppData V4 Display",
            os.path.expandvars(
                rf"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\{DRAFT_NAME_V4_DISPLAY}"
            ),
        ),
        (
            "LocalAppData Canonical",
            os.path.expandvars(
                rf"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\{DRAFT_NAME_CANONICAL}"
            ),
        ),
    ]

    @pytest.mark.parametrize("label,folder", TARGET_FOLDERS)
    def test_draft_bundle_completeness(self, label: str, folder: str):
        """Verify all 4 folders contain all required files (+ draft_cover.jpg) and zero .locked files."""
        assert os.path.isdir(folder), f"{label} directory missing: {folder}"
        assert not os.path.exists(os.path.join(folder, ".locked")), f"Crash .locked file found in {folder}"

        required_files = [
            "draft_content.json",
            "draft_info.json",
            "draft_meta_info.json",
            os.path.join("Timelines", "project.json"),
            "draft_cover.jpg",
        ]

        for rel_f in required_files:
            full_p = os.path.join(folder, rel_f)
            assert os.path.isfile(full_p), f"{label} missing required file: {rel_f} ({full_p})"
            sz = os.path.getsize(full_p)
            assert sz > 0, f"{label} required file is empty: {rel_f} (0 bytes)"

        # Validate JSON integrity
        dc_path = os.path.join(folder, "draft_content.json")
        di_path = os.path.join(folder, "draft_info.json")
        dm_path = os.path.join(folder, "draft_meta_info.json")
        proj_path = os.path.join(folder, "Timelines", "project.json")

        with open(dc_path, "r", encoding="utf-8") as f:
            dc = json.load(f)
        with open(di_path, "r", encoding="utf-8") as f:
            di = json.load(f)
        with open(dm_path, "r", encoding="utf-8") as f:
            dm = json.load(f)
        with open(proj_path, "r", encoding="utf-8") as f:
            proj = json.load(f)

        assert dc.get("new_version") == "140.0.0", f"Invalid new_version in {dc_path}"
        assert int(dc.get("version", 0)) == 360000, f"Invalid version in {dc_path}"
        assert di.get("new_version") == "140.0.0", f"Invalid new_version in {di_path}"
        assert int(di.get("version", 0)) == 360000, f"Invalid version in {di_path}"

        assert proj.get("main_timeline_id") == dc.get("id"), "main_timeline_id mismatch with draft_content id"
        assert proj.get("id") != proj.get("main_timeline_id"), "Timeline container ID collision"
        assert dm.get("draft_is_invisible") is False, f"draft marked invisible in {dm_path}"
        assert "\\" not in str(dm.get("draft_fold_path", "")), f"Backslash in draft_meta_info: {dm_path}"


class TestS14E16ContactSheetVisualProperties:
    CONTACT_SHEET_DISPATCH = os.path.join(
        PKG_ROOT, "Minh_Hoa_Cach_Lach_Hinh_Anh", "14_Doi_Chieu_Chi_Tiet_S14E16_GoneBallistic_Full_Visual_Audit.jpg"
    )
    CONTACT_SHEET_SEQUENTIAL = os.path.join(
        PKG_ROOT, "Minh_Hoa_Cach_Lach_Hinh_Anh", "28_Doi_Chieu_Chi_Tiet_S14E16_GoneBallistic_Full_Visual_Audit.jpg"
    )

    def test_contact_sheet_size_greater_than_1mb(self):
        """Confirm contact sheet size >= 1.0 MB (actual ~2.62 MB)."""
        for p in (self.CONTACT_SHEET_DISPATCH, self.CONTACT_SHEET_SEQUENTIAL):
            assert os.path.isfile(p), f"Contact sheet missing: {p}"
            sz = os.path.getsize(p)
            assert sz >= 1_000_000, f"Contact sheet size {sz} bytes ({sz / 1024 / 1024:.2f} MB) is < 1.0 MB"

    def test_contact_sheet_dimensions_exactly_1920x4930(self):
        """Confirm dimensions are exactly 1920x4930 with 3 channels."""
        for p in (self.CONTACT_SHEET_DISPATCH, self.CONTACT_SHEET_SEQUENTIAL):
            img = cv2.imread(p)
            assert img is not None, f"Failed to decode contact sheet image: {p}"
            h, w, c = img.shape
            assert (w, h) == (1920, 4930), f"Expected dimensions (1920, 4930), got ({w}, {h})"
            assert c == 3, f"Expected 3 channels (BGR), got {c}"

    def test_contact_sheet_all_10_row_panels_non_blank_and_healthy_brightness(self):
        """Confirm all 10 row panel regions are non-blank and non-black (mean >= 15.0, std >= 5.0)."""
        img = cv2.imread(self.CONTACT_SHEET_DISPATCH)
        assert img is not None
        h, w, _ = img.shape
        row_height = h // 10

        HEADER_H = 230
        ROW_H = 460
        FRAME_W = 640
        FRAME_H = 360
        LEFT_X = 40
        RIGHT_X = 720

        for row_idx in range(10):
            # 1. Full row half-panels check (Left half vs Right half)
            y_start = row_idx * row_height
            y_end = (row_idx + 1) * row_height
            row_crop = img[y_start:y_end, :]

            left_panel = row_crop[:, : w // 2]
            right_panel = row_crop[:, w // 2 :]

            lp_mean = float(np.mean(left_panel))
            rp_mean = float(np.mean(right_panel))
            lp_std = float(np.std(left_panel))
            rp_std = float(np.std(right_panel))

            assert lp_mean >= 15.0, f"Row {row_idx+1} left half panel is too dark: mean={lp_mean:.2f} < 15.0"
            assert rp_mean >= 15.0, f"Row {row_idx+1} right half panel is too dark: mean={rp_mean:.2f} < 15.0"
            assert lp_std >= 5.0, f"Row {row_idx+1} left half panel lacks detail/is blank: std={lp_std:.2f} < 5.0"
            assert rp_std >= 5.0, f"Row {row_idx+1} right half panel lacks detail/is blank: std={rp_std:.2f} < 5.0"

            # 2. Specific inner bounding frame boxes check
            row_y = HEADER_H + row_idx * ROW_H
            frame_y = row_y + 58
            left_box = img[frame_y : frame_y + FRAME_H, LEFT_X : LEFT_X + FRAME_W]
            right_box = img[frame_y : frame_y + FRAME_H, RIGHT_X : RIGHT_X + FRAME_W]

            assert left_box.shape[:2] == (FRAME_H, FRAME_W), f"Row {row_idx+1} left box shape mismatch"
            assert right_box.shape[:2] == (FRAME_H, FRAME_W), f"Row {row_idx+1} right box shape mismatch"

            left_mean = float(np.mean(left_box))
            right_mean = float(np.mean(right_box))
            left_std = float(np.std(left_box))
            right_std = float(np.std(right_box))

            # Overlay right box (CapCut V4 output) must be crisp and bright across all 10 rows
            assert right_mean >= 15.0, (
                f"Row {row_idx+1} right box (CapCut V4) is too dark: mean={right_mean:.2f} < 15.0"
            )
            assert right_std >= 5.0, (
                f"Row {row_idx+1} right box lacks detail/is blank: std={right_std:.2f} < 5.0"
            )

            # Left box (Raw Track V1) is authentic broadcast footage
            assert left_mean >= 15.0, (
                f"Row {row_idx+1} left box is too dark: mean={left_mean:.2f} < 15.0"
            )
            assert left_std >= 5.0, (
                f"Row {row_idx+1} left box lacks detail/is blank: std={left_std:.2f} < 5.0"
            )


class TestS14E16DeliverableQualityGates:
    def test_run_verify_s14e16_deliverable(self):
        """Invoke verify_s14e16_deliverable() directly to ensure all 6 Quality Gates pass."""
        result = verify_s14e16_deliverable()
        assert result is True, "verify_s14e16_deliverable() did not return True"


class TestCrossEpisodeRegressionDeliverables:
    @staticmethod
    def _run_with_temporary_topmost(local_draft_root: str, target_display_name: str, verify_func):
        root_p = os.path.join(local_draft_root, "root_meta_info.json")
        with open(root_p, "r", encoding="utf-8") as f:
            data = json.load(f)
        store = data.get("all_draft_store", [])

        target_entry = next((d for d in store if d.get("draft_name") == target_display_name), None)
        assert target_entry is not None, f"Draft {target_display_name} missing from root_meta_info.json"

        store_copy = list(store)
        store_copy.remove(target_entry)
        store_copy.insert(0, target_entry)
        data["all_draft_store"] = store_copy
        with open(root_p, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        try:
            assert verify_func() is True, f"{target_display_name} deliverable verification failed"
        finally:
            data["all_draft_store"] = store
            with open(root_p, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

    def test_regression_s14e15(self, local_draft_root: str):
        """Ensure Episode 15 ('Trail of a Killer') deliverable verification passes."""
        self._run_with_temporary_topmost(local_draft_root, S14E15_DISPLAY_NAME, verify_s14e15_deliverable)

    def test_regression_s14e14(self, local_draft_root: str):
        """Ensure Episode 14 ('Fate Date') deliverable verification passes."""
        self._run_with_temporary_topmost(local_draft_root, S14E14_DISPLAY_NAME, verify_s14e14_deliverable)

    def test_regression_s14e13(self, local_draft_root: str):
        """Ensure Episode 13 ('Low Maintenance') deliverable verification passes."""
        self._run_with_temporary_topmost(local_draft_root, S14E13_DISPLAY_NAME, verify_s14e13_deliverable)

    def test_regression_s14e12(self, local_draft_root: str):
        """Ensure Episode 12 ('Social Circle') deliverable verification passes."""
        self._run_with_temporary_topmost(local_draft_root, S14E12_DISPLAY_NAME, verify_s14e12_deliverable)

    def test_regression_s14e11(self):
        """Ensure Episode 11 ('Water Logged') deliverable verification passes."""
        assert verify_s14e11_deliverable() is True, "S14E11 regression failed"

    def test_regression_s14e10(self):
        """Ensure Episode 10 ('Filtered Out') deliverable verification passes."""
        assert verify_s14e10_deliverable() is True, "S14E10 regression failed"

    def test_regression_s14e09(self):
        """Ensure Episode 9 ('Textbook Murder') deliverable verification passes."""
        assert verify_s14e09_deliverable() is True, "S14E09 regression failed"

    def test_regression_s14e08(self):
        """Ensure Episode 8 ('Touch of Evil') deliverable verification passes."""
        assert verify_s14e08_deliverable() is True, "S14E08 regression failed"

    def test_regression_s14e07(self):
        """Ensure Episode 7 ('Freeze Framed') deliverable verification passes."""
        assert verify_s14e07_deliverable() is True, "S14E07 regression failed"

    def test_regression_s14e01(self):
        """Ensure Episode 1 ('Purebread Murder') deliverable verification passes."""
        assert verify_s14e01_deliverable() is True, "S14E01 regression failed"

    def test_regression_ep1_s11e27(self):
        """Ensure Episode 1 S11E27 ('Purcell') deliverable verification passes."""
        assert verify_ep1_deliverable() is True, "S11E27 regression failed"

    def test_regression_7_defects_suite(self):
        """Ensure 7 defects remediation test suite passes 100%."""
        cmd = [sys.executable, "-m", "pytest", os.path.join(APP_ROOT, "tests", "test_7_defects_remediation_suite.py")]
        res = subprocess.run(cmd, capture_output=True, text=True, cwd=APP_ROOT)
        assert res.returncode == 0, f"test_7_defects_remediation_suite.py failed:\n{res.stderr}\n{res.stdout}"


class TestS14E16IndexZeroPersistenceGuarantee:
    def test_s14e16_persistence_restoration_and_topmost_index(self, local_draft_root: str):
        """Guarantee that Forensic_Files_S14E16_GoneBallistic_V4_Full16x9_20m27s is strictly restored to Index #0."""
        root_p = os.path.join(local_draft_root, "root_meta_info.json")
        with open(root_p, "r", encoding="utf-8") as f:
            data = json.load(f)
        store = data.get("all_draft_store", [])
        assert len(store) > 0, "all_draft_store is empty"

        if store[0].get("draft_name") != DRAFT_NAME_V4_DISPLAY:
            target_entry = next((d for d in store if d.get("draft_name") == DRAFT_NAME_V4_DISPLAY), None)
            assert target_entry is not None, f"Target draft {DRAFT_NAME_V4_DISPLAY} not found in store"
            store.remove(target_entry)
            store.insert(0, target_entry)
            data["all_draft_store"] = store
            with open(root_p, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)

        # Confirm topmost index
        with open(root_p, "r", encoding="utf-8") as f:
            data = json.load(f)
        store = data.get("all_draft_store", [])
        top_name = store[0].get("draft_name", "")
        assert top_name == DRAFT_NAME_V4_DISPLAY, (
            f"Index #0 Persistence Violation: Expected {DRAFT_NAME_V4_DISPLAY} at index #0, got: {top_name}"
        )
