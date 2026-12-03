#!/usr/bin/env python3
"""
Test Suite: Season 13 Google Sheets Master Synchronization
============================================================
Verifies:
1. Date parsing to Google Sheets serial numbers and formatting.
2. Manifest validation and schema conformance for all 50 episodes.
3. 10-column cell construction, typography, hyperlinks, and checkbox data validation.
4. Payload boundary constraints ensuring rows 1–22 are strictly excluded from update range.
5. Invariant preservation logic (verifying rows 1–22 cannot be altered).
6. Live spreadsheet verification (when credentials and network are available).
"""

import json
import os
import sys
import pytest

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from scripts.sync_s13_to_sheet import (
    BLUE_LINK_COLOR,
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
    verify_rows_1_22_unmodified,
    verify_rows_23_72_live,
)


class TestDateParsing:
    def test_parse_date_d_m_yyyy(self):
        serial, formatted = parse_date_to_sheets_serial("5/11/2026")
        assert serial == 46331
        assert formatted == "5/11/2026"

    def test_parse_date_reference_s14(self):
        # 31/10/2026 as observed in Row 3 of live Tab Hạnh
        serial, formatted = parse_date_to_sheets_serial("31/10/2026")
        assert serial == 46326
        assert formatted == "31/10/2026"

    def test_parse_date_iso_format(self):
        serial, formatted = parse_date_to_sheets_serial("2026-11-05")
        assert serial == 46331
        assert formatted == "5/11/2026"

    def test_parse_date_invalid_raises_error(self):
        with pytest.raises(ValueError):
            parse_date_to_sheets_serial("invalid-date-format")


class TestManifestValidation:
    def test_load_and_validate_manifest_50_episodes(self):
        episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        assert len(episodes) == 50

        # Verify sequential ordering and keys
        for idx, ep in enumerate(episodes, start=1):
            expected_code = f"S13E{idx:02d}"
            assert ep["episode_code"] == expected_code
            assert ep["episode_number"] == idx
            assert ep["sheet_row"] == 22 + idx
            assert len(ep["english_title"]) > 0
            assert len(ep["characters_col_c"]) > 0
            assert ep["doc_url"].startswith("https://docs.google.com/document/d/")

        # Verify boundaries S13E01 and S13E50
        assert episodes[0]["english_title"] == "Frozen Assets"
        assert "Mary Ann Clibbery" in episodes[0]["characters_col_c"]
        assert episodes[49]["english_title"] == "Best Foot Forward"
        assert "Shamaia Smith" in episodes[49]["characters_col_c"]


class TestPayloadConstruction:
    def test_build_row_data_row_23_first_episode(self):
        row = build_row_data(
            episode_code="S13E01",
            english_title="Frozen Assets",
            characters_col_c="Mary Ann Clibbery (nạn nhân), George Hansen (hung thủ)",
            doc_url="https://docs.google.com/document/d/1pJMtZ3pZypUrV8CD1y26tZ6i1VL02Z3QGAoVIVCVRx4/edit",
            is_first_row=True,
            serial_date=46331,
        )
        cells = row["values"]
        assert len(cells) == 10

        # Col A (Tên key): "Forensic Files" for row 23
        assert cells[0]["userEnteredValue"]["stringValue"] == "Forensic Files"

        # Col B (Tập nào): S13E01 - Frozen Assets
        assert cells[1]["userEnteredValue"]["stringValue"] == "S13E01 - Frozen Assets"

        # Col C (Nhân vật nói đến)
        assert "Mary Ann Clibbery" in cells[2]["userEnteredValue"]["stringValue"]

        # Col D (Nội dung vụ án): Hyperlink with blue underline and clip wrap
        col_d = cells[3]
        assert col_d["userEnteredValue"]["stringValue"].startswith("https://docs.google.com/document/d/")
        d_fmt = col_d["userEnteredFormat"]
        assert d_fmt["wrapStrategy"] == "CLIP"
        assert d_fmt["textFormat"]["underline"] is True
        assert d_fmt["textFormat"]["foregroundColor"] == BLUE_LINK_COLOR
        assert d_fmt["textFormat"]["link"]["uri"] == col_d["userEnteredValue"]["stringValue"]

        # Col E (Ghi Chú đoạn trùng): ""
        assert cells[4]["userEnteredValue"]["stringValue"] == ""

        # Col F (Ngày): Date format d/m/yyyy, centered
        col_f = cells[5]
        assert col_f["userEnteredValue"]["numberValue"] == 46331
        assert col_f["userEnteredFormat"]["numberFormat"]["pattern"] == "d/m/yyyy"
        assert col_f["userEnteredFormat"]["horizontalAlignment"] == "CENTER"

        # Col G (Tiến độ hoàn thành): Checkbox, FALSE, centered
        col_g = cells[6]
        assert col_g["userEnteredValue"]["boolValue"] is False
        assert col_g["dataValidation"]["condition"]["type"] == "BOOLEAN"
        assert col_g["userEnteredFormat"]["horizontalAlignment"] == "CENTER"

        # Col H & I (Link đăng & Kênh đăng): ""
        assert cells[7]["userEnteredValue"]["stringValue"] == ""
        assert cells[8]["userEnteredValue"]["stringValue"] == ""

        # Col J (Kiểm tra đăng): Checkbox, FALSE, centered
        col_j = cells[9]
        assert col_j["userEnteredValue"]["boolValue"] is False
        assert col_j["dataValidation"]["condition"]["type"] == "BOOLEAN"
        assert col_j["userEnteredFormat"]["horizontalAlignment"] == "CENTER"

    def test_build_row_data_row_24_subsequent_episodes_col_a_blank(self):
        row = build_row_data(
            episode_code="S13E02",
            english_title="House Hunting",
            characters_col_c="Sarah Anne Walker (nạn nhân), Kosoul Chanthakoummane (hung thủ)",
            doc_url="https://docs.google.com/document/d/1DODQOmEWP7k2Te7vXf603oBbDCEeoiqaBzzpJzOKiH8/edit",
            is_first_row=False,
            serial_date=46331,
        )
        cells = row["values"]
        # Col A MUST be blank "" for row 24 onwards
        assert cells[0]["userEnteredValue"]["stringValue"] == ""
        assert cells[1]["userEnteredValue"]["stringValue"] == "S13E02 - House Hunting"

    def test_build_sync_payload_boundary_invariants(self):
        episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        payload = build_sync_payload(
            episodes=episodes,
            sheet_id=SHEET_ID_DEFAULT,
            start_row_index=START_ROW_INDEX,
            serial_date=46331,
        )

        update_cells = payload["requests"][0]["updateCells"]
        rng = update_cells["range"]

        # Invariant: Must strictly target rows 23..72 (indices 22..71)
        assert rng["sheetId"] == SHEET_ID_DEFAULT
        assert rng["startRowIndex"] == 22
        assert rng["endRowIndex"] == 72
        assert rng["startColumnIndex"] == 0
        assert rng["endColumnIndex"] == 10

        # Invariant: Rows 1–22 (indices 0..21) are completely excluded
        assert rng["startRowIndex"] >= 22
        assert len(update_cells["rows"]) == 50


class TestInvariantPreservation:
    def test_verify_rows_1_22_unmodified_passes_on_identical(self):
        baseline = [["Col A", "Col B"]] * 22
        current = [["Col A", "Col B"]] * 22
        verify_rows_1_22_unmodified(baseline, current)

    def test_verify_rows_1_22_unmodified_fails_on_mutation(self):
        baseline = [["Row " + str(i)] for i in range(1, 23)]
        current = [["Row " + str(i)] for i in range(1, 23)]
        current[1][0] = "MUTATED_S14E01"  # mutate row 2

        with pytest.raises(AssertionError) as excinfo:
            verify_rows_1_22_unmodified(baseline, current)
        assert "Invariant violation at row 2" in str(excinfo.value)


class TestLiveSpreadsheet:
    """Live verification tests against Google Sheets API."""

    @pytest.fixture
    def client(self):
        try:
            return GoogleSheetsClient()
        except Exception as e:
            pytest.skip(f"Google Sheets API authentication unavailable: {e}")

    def test_live_rows_1_22_unaltered_against_snapshot(self, client):
        snapshot_path = os.path.join(
            PROJECT_ROOT,
            ".agents",
            "teamwork",
            "worker_m3_sheet_sync_1",
            "baseline_rows_1_22_snapshot.json",
        )
        if not os.path.exists(snapshot_path):
            pytest.skip("Baseline snapshot file not found.")

        with open(snapshot_path, "r", encoding="utf-8") as f:
            snapshot = json.load(f)

        baseline_values = snapshot["values"]
        current_values = client.get_values(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A1:J22")

        verify_rows_1_22_unmodified(baseline_values, current_values)

        # Explicit check on Row 1 (Header) and Row 2 (S14E01)
        assert current_values[0][0] == "Tên key"
        assert current_values[0][1] == "Tập nào"
        assert current_values[0][3] == "Nội dung vụ án"
        assert current_values[1][0] == "Forensic Files"
        assert current_values[1][1] == "S14E01 - Purebread Murder"
        assert current_values[21][1] == "S14E21 - Expert Witness"

    def test_live_rows_23_72_all_50_episodes_presence_and_values(self, client):
        episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        verify_rows_23_72_live(
            client=client,
            spreadsheet_id=SPREADSHEET_ID_DEFAULT,
            sheet_name=SHEET_NAME_DEFAULT,
            episodes=episodes,
            expected_date_str="5/11/2026",
        )

    def test_live_rows_23_72_deep_grid_formatting_and_checkboxes(self, client):
        episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        grid_data = client.get_grid_data(SPREADSHEET_ID_DEFAULT, f"'{SHEET_NAME_DEFAULT}'!A23:J72")
        row_datas = grid_data.get("rowData", [])
        assert len(row_datas) == 50, f"Expected 50 rows in gridData, got {len(row_datas)}"

        for idx, (r_data, ep) in enumerate(zip(row_datas, episodes)):
            row_num = 23 + idx
            cells = r_data.get("values", [])
            assert len(cells) >= 10, f"Row {row_num} has fewer than 10 cells"

            # Col A check
            if idx == 0:
                assert cells[0].get("userEnteredValue", {}).get("stringValue") == "Forensic Files"
            else:
                assert cells[0].get("userEnteredValue", {}).get("stringValue", "") == ""

            # Col B check
            assert cells[1].get("userEnteredValue", {}).get("stringValue") == f"{ep['episode_code']} - {ep['english_title']}"

            # Col C check
            assert cells[2].get("userEnteredValue", {}).get("stringValue") == ep["characters_col_c"]

            # Col D check: link and wrapStrategy
            col_d = cells[3]
            assert col_d.get("userEnteredValue", {}).get("stringValue") == ep["doc_url"]
            d_fmt = col_d.get("userEnteredFormat", {})
            assert d_fmt.get("wrapStrategy") == "CLIP"
            d_link = d_fmt.get("textFormat", {}).get("link", {}).get("uri")
            assert d_link == ep["doc_url"]
            assert d_fmt.get("textFormat", {}).get("underline") is True

            # Col F check: date numberFormat and center
            col_f = cells[5]
            assert col_f.get("userEnteredValue", {}).get("numberValue") == 46331
            assert col_f.get("formattedValue") == "5/11/2026"
            f_fmt = col_f.get("userEnteredFormat", {})
            assert f_fmt.get("numberFormat", {}).get("pattern") == "d/m/yyyy"
            assert f_fmt.get("horizontalAlignment") == "CENTER"

            # Col G check: boolean checkbox, false, center
            col_g = cells[6]
            assert col_g.get("userEnteredValue", {}).get("boolValue") is False
            assert col_g.get("dataValidation", {}).get("condition", {}).get("type") == "BOOLEAN"
            assert col_g.get("userEnteredFormat", {}).get("horizontalAlignment") == "CENTER"

            # Col J check: boolean checkbox, false, center
            col_j = cells[9]
            assert col_j.get("userEnteredValue", {}).get("boolValue") is False
            assert col_j.get("dataValidation", {}).get("condition", {}).get("type") == "BOOLEAN"
            assert col_j.get("userEnteredFormat", {}).get("horizontalAlignment") == "CENTER"

