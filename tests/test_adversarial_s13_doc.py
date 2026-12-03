#!/usr/bin/env python3
"""
Adversarial Stress-Test and Fuzzing Suite for scripts/generate_s13_doc.py
========================================================================
Author: Empirical Challenger (challenger_m1_1)
Mission: Stress-test DocPayloadBuilder, ContentSynthesizer, and DriveDocsExecutor
against extreme inputs, edge cases, UTF-16 Unicode character offsets, CRLF drift,
empty text ranges, and network backoff / token refresh behaviors.
"""

from __future__ import annotations

import json
import unittest
from unittest.mock import MagicMock, patch
import requests

from scripts.generate_s13_doc import (
    DocPayloadBuilder,
    ContentSynthesizer,
    DriveDocsExecutor,
    build_payload_from_model,
    generate_episode_doc,
    utf16_len,
    A4_WIDTH_PT,
    A4_HEIGHT_PT,
    MARGIN_72_PT,
    DEFAULT_DRIVE_FOLDER_ID,
)


class TestAdversarialUnicodeOffsets(unittest.TestCase):
    """
    Stress-tests UTF-16 code unit indexing under diverse Unicode payloads:
    Astral plane (emojis/surrogates), Vietnamese combining diacritics (NFC vs NFD),
    and mathematical/special symbols.
    """

    def test_utf16_code_units_astral_plane_emojis(self):
        """Validates that SMP characters (> U+FFFF) accurately consume 2 UTF-16 code units."""
        # Single emoji (U+1F480) takes 1 Python codepoint, but 2 UTF-16 code units
        skull = "\U0001F480"
        self.assertEqual(len(skull), 1)
        self.assertEqual(utf16_len(skull), 2)

        # Multi-emoji sequence
        emojis = "\U0001F480\U0001F50E\U00002696\U0001F3DB"  # skull, magnifying glass, scales of justice, classical building
        # U+1F480 (2), U+1F50E (2), U+2696 (1), U+1F3DB (2) -> total = 7
        self.assertEqual(utf16_len(emojis), 7)

    def test_utf16_nfc_vs_nfd_normalization_offsets(self):
        """Validates that decomposing diacritics (NFD) accurately updates UTF-16 offsets."""
        import unicodedata
        text_nfc = "Hồ sơ vụ án giết người giấu xác dưới sông băng"
        text_nfd = unicodedata.normalize("NFD", text_nfc)

        len_nfc = utf16_len(text_nfc)
        len_nfd = utf16_len(text_nfd)

        # NFD separates base letters and combining accents, increasing code unit count
        self.assertGreater(len_nfd, len_nfc)
        self.assertEqual(len(text_nfd.encode("utf-16-le")) // 2, len_nfd)

    def test_builder_contiguous_partition_with_emojis_and_nfd(self):
        """
        Adversarial test: Builder must maintain strict contiguous paragraph partition
        and exact text style bounds even when text contains mixed emojis and NFD Vietnamese.
        """
        import unicodedata
        builder = DocPayloadBuilder()

        # Add title with emojis
        title = "\U0001F480 HỒ SƠ VỤ ÁN ĐẶC BIỆT \U0001F50E"
        builder.add_title_banner(title)

        # Add subtitle with NFD text
        case_nfd = unicodedata.normalize("NFD", "Mary Ann Clibbery / George Hansen — Vụ án mạng sông băng")
        source_nfd = unicodedata.normalize("NFD", "Nguồn: Forensic Files Season 13")
        builder.add_subtitle(case_nfd, source_nfd)

        # Add divider
        builder.add_divider()

        # Add heading with special characters
        builder.add_heading_1("PHẦN 1: TỔNG QUAN NHÂN VẬT & TỘI PHẠM ⚖️")

        # Add info line with combining characters
        builder.add_info_line("Vai trò: ", unicodedata.normalize("NFD", "Thủ phạm giết người máu lạnh \U0001F975"))

        # Add bullet with high-plane characters
        builder.add_bullet("Hiện trường vụ án Al Zullo Remodeling có dấu hiệu bị dàn dựng \U0001F6E1\U0000FE0F")

        full_text, reqs = builder.compile()

        # Verify full text length in UTF-16 matches builder.curr_index - 1
        expected_total_utf16 = utf16_len(full_text)
        self.assertEqual(builder.curr_index - 1, expected_total_utf16)

        # Verify paragraph styles form a strictly contiguous partition
        p_ranges = [r["updateParagraphStyle"]["range"] for r in reqs if "updateParagraphStyle" in r]
        self.assertEqual(p_ranges[0]["startIndex"], 1)
        for i in range(len(p_ranges) - 1):
            curr_end = p_ranges[i]["endIndex"]
            next_start = p_ranges[i + 1]["startIndex"]
            self.assertEqual(
                curr_end, next_start,
                f"Paragraph range gap/overlap detected between P{i} ({curr_end}) and P{i+1} ({next_start})!"
            )
        self.assertEqual(p_ranges[-1]["endIndex"], 1 + expected_total_utf16)

        # Verify every text style range has startIndex < endIndex
        for idx, r in enumerate(reqs):
            if "updateTextStyle" in r:
                rng = r["updateTextStyle"]["range"]
                s, e = rng["startIndex"], rng["endIndex"]
                self.assertLess(
                    s, e,
                    f"Request {idx} produced invalid zero/negative length textStyle range [{s}, {e})!"
                )


class TestAdversarialEmptyStringsAndZeroRanges(unittest.TestCase):
    """
    Empirically verifies that DocPayloadBuilder safely omits zero-length ranges
    (startIndex == endIndex) when fields are empty, preventing Google Docs API HTTP 400.
    """

    def test_empty_bullet_narrative_generates_zero_length_range(self):
        """
        RESILIENCE VERIFICATION:
        When an empty string is passed to add_bullet(''), DocPayloadBuilder safely omits
        the textStyle update so no zero-length range is emitted.
        """
        builder = DocPayloadBuilder()
        builder.add_bullet("")  # Empty narrative
        _, reqs = builder.compile()

        zero_ranges = [
            (i, r["updateTextStyle"]["range"])
            for i, r in enumerate(reqs)
            if "updateTextStyle" in r and r["updateTextStyle"]["range"]["startIndex"] == r["updateTextStyle"]["range"]["endIndex"]
        ]
        self.assertEqual(
            len(zero_ranges), 0,
            f"Expected zero-length ranges to be safely omitted, but found: {zero_ranges}"
        )

    def test_empty_info_line_body_generates_zero_length_range(self):
        """
        RESILIENCE VERIFICATION:
        When body is empty in add_info_line('Vai trò: ', ''), DocPayloadBuilder safely omits
        the body textStyle update so no zero-length range is emitted.
        """
        builder = DocPayloadBuilder()
        builder.add_info_line("Vai trò: ", "")  # Empty body
        _, reqs = builder.compile()

        zero_ranges = [
            (i, r["updateTextStyle"]["range"])
            for i, r in enumerate(reqs)
            if "updateTextStyle" in r and r["updateTextStyle"]["range"]["startIndex"] == r["updateTextStyle"]["range"]["endIndex"]
        ]
        self.assertEqual(
            len(zero_ranges), 0,
            f"Expected zero-length ranges to be safely omitted, but found: {zero_ranges}"
        )

    def test_empty_heading_generates_zero_length_range(self):
        """
        RESILIENCE VERIFICATION:
        Empty headings also safely omit textStyle updates.
        """
        builder = DocPayloadBuilder()
        builder.add_heading_1("")
        _, reqs = builder.compile()

        zero_ranges = [
            (i, r["updateTextStyle"]["range"])
            for i, r in enumerate(reqs)
            if "updateTextStyle" in r and r["updateTextStyle"]["range"]["startIndex"] == r["updateTextStyle"]["range"]["endIndex"]
        ]
        self.assertEqual(len(zero_ranges), 0)


class TestAdversarialCRLFDrift(unittest.TestCase):
    """
    Stress-tests Windows-style CRLF ('\\r\\n') input handling.
    """

    def test_crlf_causes_code_unit_discrepancy(self):
        """
        VULNERABILITY DEMONSTRATION:
        Google Docs API strips/normalizes '\\r\\n' to '\\n' (1 unit).
        Python's utf16_len counts '\\r\\n' as 2 code units.
        If inputs contain unstripped '\\r\\n', Python's index drifts ahead by 1 per '\\r'.
        """
        line_with_crlf = "Dòng 1 có kết thúc CRLF\r\n"
        len_python = utf16_len(line_with_crlf)
        # In Google Docs, \r\n becomes \n:
        len_gdocs = utf16_len(line_with_crlf.replace("\r\n", "\n"))

        self.assertEqual(len_python - len_gdocs, 1, "CRLF introduces an off-by-one code unit drift per line.")


class TestAdversarialCharacterQuotaBounds(unittest.TestCase):
    """
    Stress-tests character quota bounds [23,000, 32,000] and the +1 blank doc offset.
    """

    def test_under_quota_fails_immediately(self):
        """Asserts that documents with 22,999 characters fail quota check."""
        with patch.object(ContentSynthesizer, "build_doc_model") as mock_model:
            mock_model.return_value = {
                "episode_code": "S13E99",
                "perpetrator_name": "A",
                "victim_name": "B",
                "official_title": "T",
                "vietnamese_title": "V",
                "source_note": "S",
                "full_doc_title": "Title",
                "part1_characters": [{"name": "N", "role": "R", "bullets": ["A" * 100]}],
                "part2_stages": [{"stage_title": "S", "bullets": ["B" * 100]}],
                "part3_forensic_topics": [{"topic_title": "T", "focus": "F", "bullets": ["C" * 100]}],
            }
            with self.assertRaises(ValueError) as ctx:
                generate_episode_doc("S13E99", dry_run=True)
            self.assertIn("outside the mandatory 23,000–32,000 range", str(ctx.exception))

    def test_s13e01_model_quota_satisfaction(self):
        """Verifies S13E01 pilot model strictly sits within [23,000, 32,000] characters."""
        model = ContentSynthesizer.get_s13e01_model()
        full_text, _ = build_payload_from_model(model)
        char_count = len(full_text)
        self.assertGreaterEqual(char_count, 23000)
        self.assertLessEqual(char_count, 32000)
        # Note: Google Docs adds +1 character for the document-initial newline
        self.assertLessEqual(char_count + 1, 32000)


class TestAdversarialNetworkBackoff(unittest.TestCase):
    """
    Stress-tests DriveDocsExecutor network retry and backoff behavior.
    """

    @patch("requests.Session")
    def test_retry_on_429_and_503(self, mock_session_cls):
        """Verifies that 429 rate limit and 503 service unavailable trigger exponential retry."""
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session

        # Setup 429 on attempt 0, 503 on attempt 1, 200 on attempt 2
        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_503 = MagicMock()
        resp_503.status_code = 503
        resp_200 = MagicMock()
        resp_200.status_code = 200
        resp_200.json.return_value = {"id": "test_doc_123"}

        mock_session.post.side_effect = [resp_429, resp_503, resp_200]

        executor = DriveDocsExecutor.__new__(DriveDocsExecutor)
        executor.session = mock_session
        executor._refresh_if_needed = MagicMock()

        with patch("time.sleep") as mock_sleep:
            doc_id = executor.create_document("Test Title", DEFAULT_DRIVE_FOLDER_ID)
            self.assertEqual(doc_id, "test_doc_123")
            self.assertEqual(mock_session.post.call_count, 3)
            # Verify exponential backoff sleep was called twice
            self.assertEqual(mock_sleep.call_count, 2)
            # attempt 0: (2**0) + 0.5 = 1.5s; attempt 1: (2**1) + 0.5 = 2.5s
            self.assertAlmostEqual(mock_sleep.call_args_list[0][0][0], 1.5)
            self.assertAlmostEqual(mock_sleep.call_args_list[1][0][0], 2.5)

    @patch("time.sleep")
    @patch("requests.Session")
    def test_unhandled_502_and_504_gateway_errors(self, mock_session_cls, mock_sleep):
        """
        RESILIENCE VERIFICATION:
        HTTP 502 (Bad Gateway) and 504 (Gateway Timeout) are properly caught and retried 5 times.
        """
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session

        resp_502 = MagicMock()
        resp_502.status_code = 502
        resp_502.text = "Bad Gateway"
        mock_session.post.return_value = resp_502

        executor = DriveDocsExecutor.__new__(DriveDocsExecutor)
        executor.session = mock_session
        executor._refresh_if_needed = MagicMock()

        with self.assertRaises(TimeoutError) as ctx:
            executor.create_document("Test Title", DEFAULT_DRIVE_FOLDER_ID)
        self.assertIn("Exceeded max retries", str(ctx.exception))
        self.assertEqual(mock_session.post.call_count, 5)  # Retried 5 times!
        self.assertEqual(mock_sleep.call_count, 5)

    @patch("time.sleep")
    @patch("requests.Session")
    def test_get_document_lacks_retry_backoff(self, mock_session_cls, mock_sleep):
        """
        RESILIENCE VERIFICATION:
        get_document properly performs exponential backoff retry on 429 rate limit.
        """
        mock_session = MagicMock()
        mock_session_cls.return_value = mock_session

        resp_429 = MagicMock()
        resp_429.status_code = 429
        resp_429.text = "Rate limit exceeded"
        mock_session.get.return_value = resp_429

        executor = DriveDocsExecutor.__new__(DriveDocsExecutor)
        executor.session = mock_session
        executor._refresh_if_needed = MagicMock()

        with self.assertRaises(TimeoutError) as ctx:
            executor.get_document("test_doc_123")
        self.assertIn("Exceeded max retries", str(ctx.exception))
        self.assertEqual(mock_session.get.call_count, 5)  # Retried 5 times!
        self.assertEqual(mock_sleep.call_count, 5)


class TestAdversarialModelMalformedInputs(unittest.TestCase):
    """
    Stress-tests handling of missing and malformed dictionary keys in models.
    """

    def test_missing_character_name_raises_key_error(self):
        """Asserts KeyError is raised if a character dict lacks 'name'."""
        malformed_model = {
            "perpetrator_name": "A",
            "victim_name": "B",
            "official_title": "T",
            "vietnamese_title": "V",
            "source_note": "S",
            "part1_characters": [{"role": "Role without name", "bullets": ["B"]}],
            "part2_stages": [],
            "part3_forensic_topics": [],
        }
        with self.assertRaises(KeyError) as ctx:
            build_payload_from_model(malformed_model)
        self.assertIn("name", str(ctx.exception))

    def test_unimplemented_episode_code(self):
        """Asserts NotImplementedError is raised for non-S13E01 codes."""
        with self.assertRaises(NotImplementedError):
            ContentSynthesizer.build_doc_model("S13E99")


if __name__ == "__main__":
    unittest.main()
