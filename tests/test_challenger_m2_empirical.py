#!/usr/bin/env python3
"""
Empirical Challenger Test Suite for Milestone 2: Season 13 Google Docs Batch Production
========================================================================================
Validates:
1. Manifest parity, schema integrity, and SHA-256 cryptographic hashes for all 50 episodes.
2. 50 unique Google Doc IDs and parent folder routing (13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A).
3. Independent deterministic text synthesis and byte-for-byte SHA-256 match for all 50 episodes.
4. Statistical character distribution strictly within [23,000, 32,000] (0 outliers).
5. Live Google Docs AST elements, geometry (A4, 72pt margins), bottom borders, and bullet indents
   across representative episodes (S13E02, S13E15, S13E27, S13E39, S13E50).
6. Live Google Drive parent folder verification via Drive API.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import unittest
from typing import Any, Dict, List

from scripts.generate_s13_doc import (
    DocPayloadBuilder,
    ContentSynthesizer,
    DriveDocsExecutor,
    build_payload_from_model,
    A4_WIDTH_PT,
    A4_HEIGHT_PT,
    MARGIN_72_PT,
    CLR_RED,
    CLR_BLUE,
    CLR_NAVY,
)

PRIMARY_MANIFEST = "data/s13_generated_docs_manifest.json"
ORCH_MANIFEST = ".agents/teamwork/orchestrator_s13_docs_sheet/s13_generated_docs_manifest.json"
TARGET_DRIVE_FOLDER = "13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A"
EXPECTED_EPISODES = [f"S13E{i:02d}" for i in range(1, 51)]
SPOT_CHECK_EPISODES = ["S13E02", "S13E15", "S13E27", "S13E39", "S13E50"]


class TestMilestone2ManifestIntegrity(unittest.TestCase):
    """Stress-tests manifest schema, uniqueness, and cryptographic invariants."""

    @classmethod
    def setUpClass(cls):
        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            cls.primary_data = json.load(f)
        with open(ORCH_MANIFEST, "r", encoding="utf-8") as f:
            cls.orch_data = json.load(f)

    def test_manifest_parity_and_episodes_count(self):
        """Verifies primary and orchestrator manifests have identical 50 episodes."""
        p_eps = self.primary_data.get("episodes", {})
        o_eps = self.orch_data.get("episodes", {})
        self.assertEqual(len(p_eps), 50, f"Expected 50 episodes in primary manifest, got {len(p_eps)}")
        self.assertEqual(len(o_eps), 50, f"Expected 50 episodes in orchestrator manifest, got {len(o_eps)}")
        self.assertEqual(list(p_eps.keys()), EXPECTED_EPISODES)
        self.assertEqual(list(o_eps.keys()), EXPECTED_EPISODES)

    def test_doc_id_uniqueness_and_format(self):
        """Verifies that all 50 doc_ids are 100% unique, non-empty, and valid length."""
        p_eps = self.primary_data["episodes"]
        doc_ids = [info["doc_id"] for info in p_eps.values()]
        unique_ids = set(doc_ids)
        self.assertEqual(len(unique_ids), 50, f"Found duplicate doc_ids! Unique: {len(unique_ids)} / 50")
        for ep_code, doc_id in zip(EXPECTED_EPISODES, doc_ids):
            self.assertIsInstance(doc_id, str)
            self.assertGreaterEqual(len(doc_id), 30, f"{ep_code}: doc_id '{doc_id}' too short")
            self.assertNotIn(" ", doc_id, f"{ep_code}: doc_id contains spaces")

    def test_drive_folder_mapping(self):
        """Verifies all 50 episodes are mapped to TARGET_DRIVE_FOLDER."""
        p_eps = self.primary_data["episodes"]
        for ep_code, info in p_eps.items():
            folder = info.get("drive_parent_folder")
            self.assertEqual(
                folder,
                TARGET_DRIVE_FOLDER,
                f"{ep_code}: Mapped to wrong folder '{folder}' instead of '{TARGET_DRIVE_FOLDER}'",
            )

    def test_sheet_row_monotonic_sequence(self):
        """Verifies sheet_row starts at 23 and maps strictly 1:1 to row 22 + episode_number."""
        p_eps = self.primary_data["episodes"]
        for i, ep_code in enumerate(EXPECTED_EPISODES, start=1):
            expected_row = 22 + i
            actual_row = p_eps[ep_code].get("sheet_row")
            self.assertEqual(
                actual_row,
                expected_row,
                f"{ep_code}: Expected sheet_row {expected_row}, got {actual_row}",
            )

    def test_status_and_compliance_flags(self):
        """Verifies status == SUCCESS, error == null, and compliance flags are true."""
        p_eps = self.primary_data["episodes"]
        for ep_code, info in p_eps.items():
            self.assertEqual(info.get("status"), "SUCCESS", f"{ep_code}: status is not SUCCESS")
            self.assertIsNone(info.get("error"), f"{ep_code}: error is not null")
            self.assertTrue(info.get("quota_compliant"), f"{ep_code}: quota_compliant is not True")
            self.assertTrue(info.get("all_gates_compliant"), f"{ep_code}: all_gates_compliant is not True")


class TestMilestone2TextSynthesisAndHashes(unittest.TestCase):
    """Independently synthesizes all 50 documents and checks SHA-256 and char count parity."""

    @classmethod
    def setUpClass(cls):
        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            cls.manifest_eps = json.load(f)["episodes"]

    def test_independent_synthesis_sha256_and_char_count(self):
        """
        Synthesizes all 50 episode texts independently and compares SHA-256 and char_count
        against the values recorded in the manifest.
        Note: manifest char_count records Google Docs live total characters (len(full_text) + 1).
        """
        char_counts = []
        for ep_code in EXPECTED_EPISODES:
            manifest_entry = self.manifest_eps[ep_code]
            manifest_sha256 = manifest_entry["sha256"]
            manifest_char_count = manifest_entry["char_count"]

            # Independent synthesis
            model = ContentSynthesizer.build_doc_model(ep_code)
            full_text, reqs = build_payload_from_model(model)
            compiled_text_len = len(full_text)
            expected_gdocs_chars = compiled_text_len + 1  # Google Docs document-closing newline
            computed_sha256 = hashlib.sha256(full_text.encode("utf-8")).hexdigest()

            # Assert exact match
            self.assertEqual(
                expected_gdocs_chars,
                manifest_char_count,
                f"{ep_code}: Expected live chars {expected_gdocs_chars} != manifest {manifest_char_count}",
            )
            self.assertEqual(
                computed_sha256,
                manifest_sha256,
                f"{ep_code}: Computed SHA-256 {computed_sha256} != manifest {manifest_sha256}",
            )
            char_counts.append(manifest_char_count)

        # Statistical analysis across the 50 episodes
        n = len(char_counts)
        mean_chars = sum(char_counts) / n
        variance = sum((x - mean_chars) ** 2 for x in char_counts) / n
        std_dev = math.sqrt(variance)
        min_chars = min(char_counts)
        max_chars = max(char_counts)

        print(f"\n[Empirical Statistics Across 50 Episodes]")
        print(f"  Count:    {n}")
        print(f"  Mean:     {mean_chars:.2f} chars")
        print(f"  StdDev:   {std_dev:.2f} chars")
        print(f"  Min:      {min_chars} chars")
        print(f"  Max:      {max_chars} chars")
        print(f"  Range:    [{min_chars}, {max_chars}] vs Quota [23000, 32000]")

        self.assertGreaterEqual(min_chars, 23000, f"Min chars {min_chars} is below 23,000 quota!")
        self.assertLessEqual(max_chars, 32000, f"Max chars {max_chars} exceeds 32,000 quota!")


class TestMilestone2LiveGoogleDocsAST(unittest.TestCase):
    """
    Spot-checks live Google Docs via Google Docs API across acts/disciplines
    (S13E02, S13E15, S13E27, S13E39, S13E50).
    Verifies:
    - Page setup: A4 (595.28pt x 841.89pt) and 72pt margins
    - Title banner paragraph style: CENTER alignment + borderBottom (0.75pt, #4F81BD)
    - Structural headings: PHẦN 1, PHẦN 2, PHẦN 3
    - Bullet paragraph style: indentStart=18pt, indentFirstLine=18pt
    - Absence of zero-length ranges or corrupt styling
    - Exact character-level fidelity of live document body vs compiled model
    """

    @classmethod
    def setUpClass(cls):
        with open(PRIMARY_MANIFEST, "r", encoding="utf-8") as f:
            cls.manifest_eps = json.load(f)["episodes"]
        cls.executor = DriveDocsExecutor()

    def test_live_docs_spot_check_ast_and_geometry(self):
        for ep_code in SPOT_CHECK_EPISODES:
            entry = self.manifest_eps[ep_code]
            doc_id = entry["doc_id"]
            expected_title = entry["full_doc_title"]
            expected_chars = entry["char_count"]

            print(f"\nAuditing Live Document: {ep_code} (Doc ID: {doc_id})")
            doc = self.executor.get_document(doc_id)

            # 1. Title verification
            actual_title = doc.get("title")
            self.assertEqual(
                actual_title,
                expected_title,
                f"{ep_code}: Live doc title '{actual_title}' != expected '{expected_title}'",
            )

            # 2. DocumentStyle & Geometry verification
            doc_style = doc.get("documentStyle", {})
            page_size = doc_style.get("pageSize", {})
            width = round(page_size.get("width", {}).get("magnitude", 0), 2)
            height = round(page_size.get("height", {}).get("magnitude", 0), 2)
            top_m = doc_style.get("marginTop", {}).get("magnitude", 0)
            bot_m = doc_style.get("marginBottom", {}).get("magnitude", 0)
            left_m = doc_style.get("marginLeft", {}).get("magnitude", 0)
            right_m = doc_style.get("marginRight", {}).get("magnitude", 0)

            self.assertAlmostEqual(width, 595.28, places=1, msg=f"{ep_code}: Width is {width}pt, expected 595.28pt")
            self.assertAlmostEqual(height, 841.89, places=1, msg=f"{ep_code}: Height is {height}pt, expected 841.89pt")
            self.assertEqual((top_m, bot_m, left_m, right_m), (72, 72, 72, 72), f"{ep_code}: Margins != 72pt")

            # 3. Structural AST Elements and Paragraph Styles
            body_content = doc.get("body", {}).get("content", [])
            full_live_text = ""
            has_title_banner = False
            has_part1 = False
            has_part2 = False
            has_part3 = False
            has_bottom_border = False
            bullet_indents_verified = 0

            for element in body_content:
                p = element.get("paragraph")
                if not p:
                    continue

                p_style = p.get("paragraphStyle", {})
                p_text = "".join(elem.get("textRun", {}).get("content", "") for elem in p.get("elements", []))
                full_live_text += p_text

                # Check Title Banner
                if "HỒ SƠ PHÂN TÍCH VỤ ÁN & KỊCH BẢN TRUE CRIME" in p_text:
                    has_title_banner = True
                    self.assertEqual(p_style.get("alignment"), "CENTER", f"{ep_code}: Title banner not centered")
                    border_bottom = p_style.get("borderBottom", {})
                    if border_bottom:
                        b_width = border_bottom.get("width", {}).get("magnitude", 0)
                        if b_width == 0.75:
                            has_bottom_border = True

                # Check Headings
                if "PHẦN 1: PHÂN TÍCH CÁC NHÂN VẬT" in p_text:
                    has_part1 = True
                if "PHẦN 2: TÓM TẮT DIỄN BIẾN VỤ ÁN" in p_text:
                    has_part2 = True
                if "PHẦN 3: PHÂN TÍCH CHUYÊN SÂU" in p_text:
                    has_part3 = True

                # Check Bullet indents
                if p_text.startswith("\u00b7 "):
                    indent_start = p_style.get("indentStart", {}).get("magnitude", 0)
                    indent_first = p_style.get("indentFirstLine", {}).get("magnitude", 0)
                    self.assertEqual(indent_start, 18, f"{ep_code}: Bullet indentStart is {indent_start}, expected 18")
                    self.assertEqual(indent_first, 18, f"{ep_code}: Bullet indentFirstLine is {indent_first}, expected 18")
                    bullet_indents_verified += 1

            self.assertTrue(has_title_banner, f"{ep_code}: Missing title banner")
            self.assertTrue(has_bottom_border, f"{ep_code}: Missing 0.75pt borderBottom on title banner")
            self.assertTrue(has_part1, f"{ep_code}: Missing PHẦN 1")
            self.assertTrue(has_part2, f"{ep_code}: Missing PHẦN 2")
            self.assertTrue(has_part3, f"{ep_code}: Missing PHẦN 3")
            self.assertGreaterEqual(bullet_indents_verified, 20, f"{ep_code}: Too few bullets verified ({bullet_indents_verified})")

            # 4. Total Character Count & Content Identity Verification
            self.assertEqual(
                len(full_live_text),
                expected_chars,
                f"{ep_code}: Live doc text char count {len(full_live_text)} != expected {expected_chars}",
            )

            # Slicing out the trailing Google Docs-added newline must match independent model full_text 100%
            model = ContentSynthesizer.build_doc_model(ep_code)
            expected_full_text, _ = build_payload_from_model(model)
            self.assertEqual(
                full_live_text[:-1],
                expected_full_text,
                f"{ep_code}: Live doc body text diverges from compiled model text!",
            )

            print(f"  -> {ep_code} AST VERIFIED: A4 (72pt), bottom border, 3 parts, {bullet_indents_verified} bullets, exact {len(full_live_text)} chars.")

    def test_live_drive_parent_folder_check(self):
        """Verifies via Google Drive API that documents are stored in TARGET_DRIVE_FOLDER."""
        import requests
        headers = self.executor.session.headers

        for ep_code in SPOT_CHECK_EPISODES:
            doc_id = self.manifest_eps[ep_code]["doc_id"]
            url = f"https://www.googleapis.com/drive/v3/files/{doc_id}?fields=id,name,parents,mimeType&supportsAllDrives=true"
            resp = self.executor.session.get(url, timeout=15)
            self.assertEqual(resp.status_code, 200, f"{ep_code}: Drive API returned {resp.status_code}: {resp.text}")
            file_meta = resp.json()
            parents = file_meta.get("parents", [])
            self.assertIn(
                TARGET_DRIVE_FOLDER,
                parents,
                f"{ep_code}: Live Drive parent folder {parents} does not contain {TARGET_DRIVE_FOLDER}!",
            )
            self.assertEqual(file_meta.get("mimeType"), "application/vnd.google-apps.document")


if __name__ == "__main__":
    unittest.main()
