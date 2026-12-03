#!/usr/bin/env python3
"""
Unit and regression tests for scripts/generate_s13_doc.py.
Validates payload compilation, style requests, character counting, and quota bounds.
"""

import sys
import unittest
import json

from scripts.generate_s13_doc import (
    DocPayloadBuilder,
    ContentSynthesizer,
    build_payload_from_model,
    utf16_len,
    A4_WIDTH_PT,
    A4_HEIGHT_PT,
    MARGIN_72_PT,
    CLR_RED,
    CLR_BLUE,
    CLR_NAVY,
)


class TestGenerateS13Doc(unittest.TestCase):
    def test_utf16_len_basic_and_surrogate(self):
        self.assertEqual(utf16_len("Hello"), 5)
        self.assertEqual(utf16_len("Việt Nam"), 8)
        # Astral plane characters (e.g. emoji) take 2 code units in UTF-16
        self.assertEqual(utf16_len("💀"), 2)

    def test_page_setup_request(self):
        builder = DocPayloadBuilder()
        req = builder.doc_style_req["updateDocumentStyle"]
        doc_style = req["documentStyle"]
        fields = req["fields"]

        self.assertEqual(doc_style["documentFormat"]["documentMode"], "PAGES")
        self.assertAlmostEqual(doc_style["pageSize"]["width"]["magnitude"], A4_WIDTH_PT, places=4)
        self.assertAlmostEqual(doc_style["pageSize"]["height"]["magnitude"], A4_HEIGHT_PT, places=4)
        self.assertEqual(doc_style["marginTop"]["magnitude"], MARGIN_72_PT)
        self.assertEqual(doc_style["marginBottom"]["magnitude"], MARGIN_72_PT)
        self.assertEqual(doc_style["marginLeft"]["magnitude"], MARGIN_72_PT)
        self.assertEqual(doc_style["marginRight"]["magnitude"], MARGIN_72_PT)
        self.assertNotIn("useCustomHeaderFooterMargins", fields)
        self.assertNotIn("useCustomHeaderFooterMargins", doc_style)

    def test_title_banner_request(self):
        builder = DocPayloadBuilder()
        builder.add_title_banner("TEST TITLE BANNER")
        text, reqs = builder.compile()

        self.assertTrue(text.startswith("TEST TITLE BANNER\n"))
        p_req = [r for r in reqs if "updateParagraphStyle" in r][0]["updateParagraphStyle"]
        self.assertEqual(p_req["paragraphStyle"]["alignment"], "CENTER")
        border = p_req["paragraphStyle"]["borderBottom"]
        self.assertEqual(border["width"]["magnitude"], 0.75)
        self.assertEqual(border["color"]["color"]["rgbColor"], CLR_BLUE)

        t_req = [r for r in reqs if "updateTextStyle" in r][0]["updateTextStyle"]
        self.assertTrue(t_req["textStyle"]["bold"])
        self.assertEqual(t_req["textStyle"]["fontSize"]["magnitude"], 18)
        self.assertEqual(t_req["textStyle"]["foregroundColor"]["color"]["rgbColor"], CLR_RED)

    def test_info_line_runs(self):
        builder = DocPayloadBuilder()
        builder.add_info_line("Vai trò: ", "Nạn nhân mẫu mực")
        text, reqs = builder.compile()

        self.assertEqual(text, "Vai trò: Nạn nhân mẫu mực\n")
        t_reqs = [r for r in reqs if "updateTextStyle" in r]
        self.assertEqual(len(t_reqs), 2)
        # Label: Bold 12pt, non-italic
        lbl_req = t_reqs[0]["updateTextStyle"]
        self.assertTrue(lbl_req["textStyle"]["bold"])
        self.assertFalse(lbl_req["textStyle"]["italic"])
        # Body: Italic 12pt, non-bold
        body_req = t_reqs[1]["updateTextStyle"]
        self.assertFalse(body_req["textStyle"]["bold"])
        self.assertTrue(body_req["textStyle"]["italic"])

    def test_simulated_bullet_runs_and_indent(self):
        builder = DocPayloadBuilder()
        builder.add_bullet("Lời khai của nhân chứng tại hiện trường", space_below=10)
        text, reqs = builder.compile()

        self.assertTrue(text.startswith("\u00b7 "))
        p_req = [r for r in reqs if "updateParagraphStyle" in r][0]["updateParagraphStyle"]
        self.assertEqual(p_req["paragraphStyle"]["indentStart"]["magnitude"], 18)
        self.assertEqual(p_req["paragraphStyle"]["indentFirstLine"]["magnitude"], 18)

        t_reqs = [r for r in reqs if "updateTextStyle" in r]
        self.assertEqual(len(t_reqs), 3)
        # Dot: 12pt
        self.assertEqual(t_reqs[0]["updateTextStyle"]["textStyle"]["fontSize"]["magnitude"], 12)
        # Space: 7pt
        self.assertEqual(t_reqs[1]["updateTextStyle"]["textStyle"]["fontSize"]["magnitude"], 7)
        # Narrative: 12pt
        self.assertEqual(t_reqs[2]["updateTextStyle"]["textStyle"]["fontSize"]["magnitude"], 12)

    def test_s13e01_model_character_quota(self):
        model = ContentSynthesizer.get_s13e01_model()
        full_text, requests_list = build_payload_from_model(model)
        char_count = len(full_text)

        self.assertGreaterEqual(char_count, 23000, "Character count must be >= 23,000")
        self.assertLessEqual(char_count, 32000, "Character count must be <= 32,000")
        self.assertEqual(len(model["part1_characters"]), 8)
        self.assertEqual(len(model["part2_stages"]), 5)
        self.assertEqual(len(model["part3_forensic_topics"]), 4)


if __name__ == "__main__":
    unittest.main()
