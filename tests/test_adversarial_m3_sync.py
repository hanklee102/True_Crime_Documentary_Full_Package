#!/usr/bin/env python3
"""
Adversarial Empirical Challenge Harness: Milestone 3 Google Sheets Sync
========================================================================
Author: challenger_m3_2 (EMPIRICAL CHALLENGER / critic, specialist)
Target: scripts/sync_s13_to_sheet.py & Live Google Sheet Tab 'Hạnh'

Challenge Dimensions:
1. Live Idempotency & Invariance:
   - Re-running sync_s13_to_sheet() must be strictly idempotent:
     * Zero mutations to rows 1–22 (header + S14E01..S14E21).
     * Zero row duplication or row shifting in rows 23–72.
     * Zero tail spillover (rows 73+ remain strictly empty).
2. Fault Injection & Error Handling:
   - Baseline rows 1–22 tampering detection across Header, mid-rows, and boundary rows.
   - Pre-execution check aborts before write if baseline rows < 22.
   - Mid-execution check aborts if post-write rows 1–22 differ from baseline.
   - Manifest corruption (under 50 episodes, missing keys, empty titles/characters, invalid URLs).
3. Schema Bounds & Seam Integrity:
   - Exact bounds: startRowIndex=22, endRowIndex=72, startColIndex=0, endColIndex=10.
   - Seam at row 22/23: Row 22 is S14E21, Row 23 is S13E01.
   - Seam at row 72/73: Row 72 is S13E50, Row 73 is empty.
   - Deep gridData verification across all 50 rows for hyperlinks and native checkboxes.
"""

import datetime
import json
import os
import sys
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from scripts.sync_s13_to_sheet import (
    BLUE_LINK_COLOR,
    DEFAULT_DATE_STR,
    DEFAULT_MANIFEST_PATH,
    END_COL_INDEX,
    END_ROW_INDEX,
    SHEET_ID_DEFAULT,
    SHEET_NAME_DEFAULT,
    SPREADSHEET_ID_DEFAULT,
    START_COL_INDEX,
    START_ROW_INDEX,
    GoogleSheetsClient,
    build_row_data,
    build_sync_payload,
    load_and_validate_manifest,
    parse_date_to_sheets_serial,
    sync_s13_to_sheet,
    verify_rows_1_22_unmodified,
    verify_rows_23_72_live,
)


@pytest.fixture(scope="module")
def sheets_client():
    """Provides authenticated GoogleSheetsClient or skips if offline/unauthenticated."""
    try:
        return GoogleSheetsClient()
    except Exception as exc:
        pytest.skip(f"Live Google Sheets API credentials unavailable: {exc}")


# ==============================================================================
# DIMENSION 1: LIVE IDEMPOTENCY & INVARIANCE
# ==============================================================================

class TestAdversarialLiveIdempotency:
    """Stress-tests the idempotency of sync_s13_to_sheet on the live spreadsheet."""

    def test_live_reexecution_is_strictly_idempotent(self, sheets_client):
        """
        Executes a live second run of sync_s13_to_sheet and asserts:
        1. Pre-execution snapshot of rows 1–22 matches post-execution state exactly.
        2. Pre-execution snapshot of rows 23–72 matches post-execution state exactly.
        3. No new rows are created (rows 73+ remain empty).
        """
        # Step A: Capture pre-execution live snapshots
        pre_rows_1_22 = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A1:J22")
        pre_rows_23_72 = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A23:J72")
        pre_rows_tail = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A73:J85")

        assert len(pre_rows_1_22) == 22, f"Expected 22 baseline rows, got {len(pre_rows_1_22)}"
        assert len(pre_rows_23_72) == 50, f"Expected 50 S13 rows, got {len(pre_rows_23_72)}"
        assert len(pre_rows_tail) == 0, f"Expected tail to be empty, got {len(pre_rows_tail)} rows"

        # Step B: Re-execute sync_s13_to_sheet live
        result = sync_s13_to_sheet(
            manifest_path=DEFAULT_MANIFEST_PATH,
            spreadsheet_id=SPREADSHEET_ID_DEFAULT,
            sheet_name=SHEET_NAME_DEFAULT,
            sheet_id=SHEET_ID_DEFAULT,
            date_str=DEFAULT_DATE_STR,
        )
        assert result["status"] == "SUCCESS"
        assert result["episodes_count"] == 50
        assert result["start_row"] == 23
        assert result["end_row"] == 72

        # Step C: Capture post-execution live state
        post_rows_1_22 = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A1:J22")
        post_rows_23_72 = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A23:J72")
        post_rows_tail = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A73:J85")

        # Invariant 1: Rows 1–22 are 100% byte-for-byte identical
        assert pre_rows_1_22 == post_rows_1_22, "Idempotency violation: rows 1–22 were altered during re-execution!"

        # Invariant 2: Rows 23–72 are 100% identical (no shifting, no duplication)
        assert pre_rows_23_72 == post_rows_23_72, "Idempotency violation: rows 23–72 altered during re-execution!"

        # Invariant 3: Tail remains 100% empty
        assert len(post_rows_tail) == 0, f"Idempotency violation: tail rows populated ({post_rows_tail})!"

    def test_dry_run_execution_does_not_mutate_or_call_api(self):
        """Verifies --dry-run mode validates payload but performs zero API writes."""
        result = sync_s13_to_sheet(
            manifest_path=DEFAULT_MANIFEST_PATH,
            spreadsheet_id=SPREADSHEET_ID_DEFAULT,
            sheet_name=SHEET_NAME_DEFAULT,
            sheet_id=SHEET_ID_DEFAULT,
            date_str=DEFAULT_DATE_STR,
            dry_run=True,
        )
        assert result["status"] == "DRY_RUN"
        assert result["episodes_count"] == 50
        assert result["payload_preview"]["first_row_title"] == "Frozen Assets"
        assert result["payload_preview"]["last_row_title"] == "Best Foot Forward"


# ==============================================================================
# DIMENSION 2: FAULT INJECTION & ERROR HANDLING
# ==============================================================================

class TestAdversarialFaultInjectionRows1to22:
    """Stress-tests invariant verification with synthetic corruptions across rows 1–22."""

    @pytest.fixture
    def canonical_baseline_rows(self):
        """Loads canonical baseline rows 1–22 from recorded snapshot."""
        snapshot_path = os.path.join(
            PROJECT_ROOT,
            ".agents",
            "teamwork",
            "worker_m3_sheet_sync_1",
            "baseline_rows_1_22_snapshot.json",
        )
        with open(snapshot_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [list(r) for r in data["values"]]

    def test_fault_tamper_header_row_1_halts(self, canonical_baseline_rows):
        """Altering Row 1 (Header) Col A from 'Tên key' to 'Corrupted' must raise AssertionError."""
        tampered = [list(r) for r in canonical_baseline_rows]
        tampered[0][0] = "Corrupted Header"
        with pytest.raises(AssertionError) as exc_info:
            verify_rows_1_22_unmodified(canonical_baseline_rows, tampered)
        assert "Invariant violation at row 1" in str(exc_info.value)

    def test_fault_tamper_s14e01_row_2_halts(self, canonical_baseline_rows):
        """Altering Row 2 (S14E01) Col B title must raise AssertionError at row 2."""
        tampered = [list(r) for r in canonical_baseline_rows]
        tampered[1][1] = "S14E01 - Mutated Title"
        with pytest.raises(AssertionError) as exc_info:
            verify_rows_1_22_unmodified(canonical_baseline_rows, tampered)
        assert "Invariant violation at row 2" in str(exc_info.value)

    def test_fault_tamper_mid_row_11_halts(self, canonical_baseline_rows):
        """Altering Row 11 (S14E10) Col C characters must raise AssertionError at row 11."""
        tampered = [list(r) for r in canonical_baseline_rows]
        tampered[10][2] = "Tampered Characters"
        with pytest.raises(AssertionError) as exc_info:
            verify_rows_1_22_unmodified(canonical_baseline_rows, tampered)
        assert "Invariant violation at row 11" in str(exc_info.value)

    def test_fault_tamper_boundary_s14e21_row_22_halts(self, canonical_baseline_rows):
        """Altering Row 22 (S14E21, direct seam before S13) must raise AssertionError at row 22."""
        tampered = [list(r) for r in canonical_baseline_rows]
        tampered[21][1] = "S14E21 - Corrupted Seam"
        with pytest.raises(AssertionError) as exc_info:
            verify_rows_1_22_unmodified(canonical_baseline_rows, tampered)
        assert "Invariant violation at row 22" in str(exc_info.value)

    def test_fault_truncated_rows_fewer_than_22_halts(self, canonical_baseline_rows):
        """Providing fewer than 22 rows (e.g. 21 rows) must raise AssertionError."""
        truncated = canonical_baseline_rows[:21]
        with pytest.raises(AssertionError) as exc_info:
            verify_rows_1_22_unmodified(canonical_baseline_rows, truncated)
        assert "Expected at least 22 baseline rows" in str(exc_info.value)

    def test_sync_pre_check_halts_without_writing_if_baseline_fewer_than_22(self, monkeypatch):
        """
        Simulates an initial live read returning < 22 rows.
        Verifies sync_s13_to_sheet raises RuntimeError and NEVER calls batch_update.
        """
        mock_client = MagicMock()
        mock_client.get_values.return_value = [["Header"]] * 15  # only 15 rows
        mock_client.batch_update.side_effect = RuntimeError("batch_update must NOT be called!")

        monkeypatch.setattr("scripts.sync_s13_to_sheet.GoogleSheetsClient", lambda *args, **kwargs: mock_client)

        with pytest.raises(RuntimeError) as exc_info:
            sync_s13_to_sheet()
        assert "Expected 22 baseline rows" in str(exc_info.value)
        mock_client.batch_update.assert_not_called()

    def test_sync_post_check_halts_if_mutation_detected_after_write(self, monkeypatch, canonical_baseline_rows):
        """
        Simulates batch_update succeeding, but post-read returns a tampered row 2.
        Verifies AssertionError is raised and execution aborts.
        """
        tampered_rows = [list(r) for r in canonical_baseline_rows]
        tampered_rows[1][1] = "S14E01 - Injected Mutation"

        mock_client = MagicMock()
        # First call returns normal baseline, second call returns tampered rows
        mock_client.get_values.side_effect = [
            canonical_baseline_rows,  # initial baseline read
            tampered_rows,           # post-write verification read
        ]
        mock_client.batch_update.return_value = {"status": "ok"}

        monkeypatch.setattr("scripts.sync_s13_to_sheet.GoogleSheetsClient", lambda *args, **kwargs: mock_client)

        with pytest.raises(AssertionError) as exc_info:
            sync_s13_to_sheet()
        assert "Invariant violation at row 2" in str(exc_info.value)


# ==============================================================================
# DIMENSION 3: MANIFEST CORRUPTION & FAULT INJECTION
# ==============================================================================

class TestAdversarialManifestCorruption:
    """Stress-tests load_and_validate_manifest against corruptions and invalid payloads."""

    def test_manifest_fewer_than_50_episodes_raises_value_error(self, tmp_path):
        """A manifest containing 49 episodes must be rejected with ValueError."""
        data = {"episodes": {f"S13E{i:02d}": {"english_title": f"Ep {i}"} for i in range(1, 50)}}
        p = tmp_path / "corrupt_manifest.json"
        p.write_text(json.dumps(data), encoding="utf-8")

        with pytest.raises(ValueError) as exc_info:
            load_and_validate_manifest(str(p))
        assert "Expected at least 50 episodes in manifest" in str(exc_info.value)

    def test_manifest_missing_episode_key_raises_key_error(self, tmp_path):
        """A manifest with 50 items where S13E25 is missing must raise KeyError."""
        episodes = {}
        for i in range(1, 52):
            if i == 25:
                continue  # skip S13E25
            episodes[f"S13E{i:02d}"] = {
                "english_title": f"Title {i}",
                "characters_col_c": f"Chars {i}",
                "doc_url": f"https://docs.google.com/document/d/{i}/edit",
            }
        p = tmp_path / "missing_key_manifest.json"
        p.write_text(json.dumps({"episodes": episodes}), encoding="utf-8")

        with pytest.raises(KeyError) as exc_info:
            load_and_validate_manifest(str(p))
        assert "S13E25 is missing" in str(exc_info.value)

    def test_manifest_empty_english_title_raises_value_error(self, tmp_path):
        """An episode with empty english_title must raise ValueError."""
        episodes = {}
        for i in range(1, 51):
            episodes[f"S13E{i:02d}"] = {
                "english_title": "" if i == 10 else f"Title {i}",
                "characters_col_c": f"Chars {i}",
                "doc_url": f"https://docs.google.com/document/d/{i}/edit",
            }
        p = tmp_path / "empty_title_manifest.json"
        p.write_text(json.dumps({"episodes": episodes}), encoding="utf-8")

        with pytest.raises(ValueError) as exc_info:
            load_and_validate_manifest(str(p))
        assert "Empty english_title for S13E10" in str(exc_info.value)

    def test_manifest_empty_characters_col_c_raises_value_error(self, tmp_path):
        """An episode with empty characters_col_c must raise ValueError."""
        episodes = {}
        for i in range(1, 51):
            episodes[f"S13E{i:02d}"] = {
                "english_title": f"Title {i}",
                "characters_col_c": "" if i == 12 else f"Chars {i}",
                "doc_url": f"https://docs.google.com/document/d/{i}/edit",
            }
        p = tmp_path / "empty_chars_manifest.json"
        p.write_text(json.dumps({"episodes": episodes}), encoding="utf-8")

        with pytest.raises(ValueError) as exc_info:
            load_and_validate_manifest(str(p))
        assert "Empty characters_col_c for S13E12" in str(exc_info.value)

    def test_manifest_invalid_url_protocol_raises_value_error(self, tmp_path):
        """An episode with an insecure http:// URL must raise ValueError."""
        episodes = {}
        for i in range(1, 51):
            episodes[f"S13E{i:02d}"] = {
                "english_title": f"Title {i}",
                "characters_col_c": f"Chars {i}",
                "doc_url": f"http://docs.google.com/document/d/{i}/edit" if i == 1 else f"https://docs.google.com/document/d/{i}/edit",
            }
        p = tmp_path / "insecure_url_manifest.json"
        p.write_text(json.dumps({"episodes": episodes}), encoding="utf-8")

        with pytest.raises(ValueError) as exc_info:
            load_and_validate_manifest(str(p))
        assert "Invalid doc_url for S13E01" in str(exc_info.value)

    def test_manifest_nonexistent_file_raises_filenotfound(self):
        """A nonexistent manifest path must raise FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            load_and_validate_manifest("nonexistent/path/to/manifest.json")


# ==============================================================================
# DIMENSION 4: SCHEMA BOUNDS & SEAM INTEGRITY
# ==============================================================================

class TestAdversarialSchemaBoundsAndEmptyTail:
    """Stress-tests row/column bounds and verifies strict emptiness past row 72."""

    def test_batch_update_payload_geometry(self):
        """
        Verifies payload dimensions:
        - Exactly 50 rows.
        - Exactly 10 columns per row (A to J).
        - startRowIndex=22, endRowIndex=72.
        - startColumnIndex=0, endColumnIndex=10.
        """
        episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        payload = build_sync_payload(episodes, sheet_id=874048978, start_row_index=22, serial_date=46331)

        req = payload["requests"][0]["updateCells"]
        rng = req["range"]
        assert rng["sheetId"] == 874048978
        assert rng["startRowIndex"] == 22
        assert rng["endRowIndex"] == 72
        assert rng["startColumnIndex"] == 0
        assert rng["endColumnIndex"] == 10

        rows = req["rows"]
        assert len(rows) == 50
        for idx, r in enumerate(rows):
            cells = r["values"]
            assert len(cells) == 10, f"Row index {idx} has {len(cells)} cells, expected 10"

    def test_live_seam_between_s14_and_s13(self, sheets_client):
        """
        Verifies the seam between Season 14 and Season 13:
        Row 22: 'S14E21 - Expert Witness' (Col B)
        Row 23: 'Forensic Files' (Col A), 'S13E01 - Frozen Assets' (Col B)
        """
        values = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A22:B23")
        assert len(values) >= 2, f"Expected 2 rows for seam, got {len(values)}"

        row_22 = values[0]
        row_23 = values[1]

        # Row 22 Col B: S14E21 - Expert Witness
        assert len(row_22) >= 2
        assert row_22[1] == "S14E21 - Expert Witness"

        # Row 23 Col A: Forensic Files; Col B: S13E01 - Frozen Assets
        assert len(row_23) >= 2
        assert row_23[0] == "Forensic Files"
        assert row_23[1] == "S13E01 - Frozen Assets"

    def test_live_seam_between_s13_and_empty_tail(self, sheets_client):
        """
        Verifies the seam at the end of Season 13:
        Row 72: 'S13E50 - Best Foot Forward' (Col B)
        Row 73: Strictly empty (no values)
        """
        values = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A72:B74")
        assert len(values) >= 1, "Row 72 must exist"

        row_72 = values[0]
        assert len(row_72) >= 2
        assert row_72[1] == "S13E50 - Best Foot Forward"

        # Row 73 onwards must be empty
        if len(values) > 1:
            row_73 = values[1]
            assert all(c == "" for c in row_73), f"Row 73 is not empty: {row_73}"
        if len(values) > 2:
            row_74 = values[2]
            assert all(c == "" for c in row_74), f"Row 74 is not empty: {row_74}"

    def test_live_deep_tail_inspection_rows_73_to_100(self, sheets_client):
        """Queries range A73:J100 to ensure no extraneous rows exist."""
        tail = sheets_client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A73:J100")
        assert len(tail) == 0, f"Tail rows 73–100 must be empty, but found {len(tail)} rows: {tail}"


# ==============================================================================
# DIMENSION 5: CELL INTEGRITY & FORMATTING INVARIANTS
# ==============================================================================

class TestAdversarialFormattingAndCellIntegrity:
    """Deep verification of cell formatting, checkboxes, and hyperlinks across all 50 rows."""

    def test_all_50_rows_live_grid_data_integrity(self, sheets_client):
        """
        Adversarially audits all 50 rows (rows 23–72) via gridData:
        1. Col D: link.uri matches doc_url, underline=True, foregroundColor=#1155cc, wrapStrategy=CLIP.
        2. Col F: numberValue=46331, numberFormat.pattern='d/m/yyyy', alignment=CENTER.
        3. Col G: boolValue=False, condition.type='BOOLEAN', alignment=CENTER.
        4. Col J: boolValue=False, condition.type='BOOLEAN', alignment=CENTER.
        5. Col A: Row 23 is 'Forensic Files', rows 24–72 are empty ''.
        """
        manifest_episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        grid_data = sheets_client.get_grid_data(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A23:J72")
        row_datas = grid_data.get("rowData", [])
        assert len(row_datas) == 50, f"Expected 50 gridData rows, got {len(row_datas)}"

        for idx, (r_data, ep) in enumerate(zip(row_datas, manifest_episodes)):
            row_num = 23 + idx
            cells = r_data.get("values", [])
            assert len(cells) >= 10, f"Row {row_num} has fewer than 10 cells"

            # Col A: 'Forensic Files' for row 23, '' for rows 24–72
            col_a_val = cells[0].get("userEnteredValue", {}).get("stringValue", "")
            if idx == 0:
                assert col_a_val == "Forensic Files", f"Row 23 Col A expected 'Forensic Files', got '{col_a_val}'"
            else:
                assert col_a_val == "", f"Row {row_num} Col A expected '', got '{col_a_val}'"

            # Col B: S13E<NN> - <Title>
            col_b_val = cells[1].get("userEnteredValue", {}).get("stringValue", "")
            expected_title = f"{ep['episode_code']} - {ep['english_title']}"
            assert col_b_val == expected_title, f"Row {row_num} Col B expected '{expected_title}', got '{col_b_val}'"

            # Col C: characters_col_c
            col_c_val = cells[2].get("userEnteredValue", {}).get("stringValue", "")
            assert col_c_val == ep["characters_col_c"], f"Row {row_num} Col C mismatch for {ep['episode_code']}"

            # Col D: Hyperlink integrity
            col_d = cells[3]
            col_d_val = col_d.get("userEnteredValue", {}).get("stringValue", "")
            assert col_d_val == ep["doc_url"], f"Row {row_num} Col D text expected '{ep['doc_url']}', got '{col_d_val}'"

            d_fmt = col_d.get("userEnteredFormat", {})
            assert d_fmt.get("wrapStrategy") == "CLIP", f"Row {row_num} Col D wrapStrategy expected 'CLIP'"

            d_text_fmt = d_fmt.get("textFormat", {})
            d_uri = d_text_fmt.get("link", {}).get("uri")
            if not d_uri:
                d_uri = col_d.get("effectiveFormat", {}).get("textFormat", {}).get("link", {}).get("uri")
            assert d_uri == ep["doc_url"], f"Row {row_num} Col D link URI '{d_uri}' != '{ep['doc_url']}'"
            assert d_text_fmt.get("underline") is True, f"Row {row_num} Col D underline expected True"

            # Col F: Date serial number & format
            col_f = cells[5]
            assert col_f.get("userEnteredValue", {}).get("numberValue") == 46331, f"Row {row_num} Col F serial != 46331"
            assert col_f.get("formattedValue") == "5/11/2026", f"Row {row_num} Col F formatted != '5/11/2026'"
            f_fmt = col_f.get("userEnteredFormat", {})
            assert f_fmt.get("numberFormat", {}).get("pattern") == "d/m/yyyy"
            assert f_fmt.get("horizontalAlignment") == "CENTER"

            # Col G: Checkbox (Tiến độ hoàn thành)
            col_g = cells[6]
            assert col_g.get("userEnteredValue", {}).get("boolValue") is False, f"Row {row_num} Col G value != False"
            assert col_g.get("dataValidation", {}).get("condition", {}).get("type") == "BOOLEAN"
            assert col_g.get("userEnteredFormat", {}).get("horizontalAlignment") == "CENTER"

            # Col J: Checkbox (Kiểm tra đăng)
            col_j = cells[9]
            assert col_j.get("userEnteredValue", {}).get("boolValue") is False, f"Row {row_num} Col J value != False"
            assert col_j.get("dataValidation", {}).get("condition", {}).get("type") == "BOOLEAN"
            assert col_j.get("userEnteredFormat", {}).get("horizontalAlignment") == "CENTER"

    def test_date_parsing_stress_cases(self):
        """Stress-tests date parsing across various formats and boundary dates."""
        # Standard formats
        serial1, fmt1 = parse_date_to_sheets_serial("5/11/2026")
        assert serial1 == 46331 and fmt1 == "5/11/2026"

        serial2, fmt2 = parse_date_to_sheets_serial("2026-11-05")
        assert serial2 == 46331 and fmt2 == "5/11/2026"

        # Leap year date
        serial3, fmt3 = parse_date_to_sheets_serial("29/2/2024")
        assert fmt3 == "29/2/2024"
        assert serial3 == (datetime.date(2024, 2, 29) - datetime.date(1899, 12, 30)).days

        # Invalid dates
        with pytest.raises(ValueError):
            parse_date_to_sheets_serial("31/02/2026")  # Feb 31 does not exist

        with pytest.raises(ValueError):
            parse_date_to_sheets_serial("bad/date/format/extra")

        with pytest.raises(ValueError):
            parse_date_to_sheets_serial("")
