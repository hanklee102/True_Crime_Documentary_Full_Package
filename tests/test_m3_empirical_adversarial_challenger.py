#!/usr/bin/env python3
"""
Empirical Adversarial Challenger Test Suite — Milestone M3
===========================================================
Independent live stress-testing of Google Sheet `1FEIUuAlrrKE8gTtx00lHZXsbMvb84iHdLH15Pkd1hZg`,
Tab `Hạnh`, rows 23–72.

Verifies:
1. Live boundary integrity: Row 1 (header), Rows 2–22 (S14 records identical to baseline snapshot),
   Row 23 (S13E01), Row 72 (S13E50), and Row 73+ (completely empty).
2. Leakage check: Columns K through Z completely empty.
3. Deep GridData inspection across all 50 rows (A23:J72):
   - Col A: "Forensic Files" on row 23; blank "" on rows 24–72.
   - Col B: S13E<NN> - <English Title> matching manifest.
   - Col C: Characters matching manifest, no empty cells, no placeholder tokens.
   - Col D: Hyperlinks with wrapStrategy CLIP, blue underline (#1155cc), and uri matching doc_url.
   - Col E: Empty string "".
   - Col F: Date serial 46331, formatted '5/11/2026', numberFormat DATE 'd/m/yyyy', centered.
   - Col G: Native boolean checkbox, dataValidation BOOLEAN, value FALSE, centered.
   - Col H & I: Empty string "".
   - Col J: Native boolean checkbox, dataValidation BOOLEAN, value FALSE, centered.
4. Uniqueness & integrity: 0 duplicate titles, 0 duplicate URLs, 0 empty rows in 23–72.
"""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any, Dict, List

import pytest
import requests

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from scripts.sync_s13_to_sheet import (
    BLUE_LINK_COLOR,
    DEFAULT_MANIFEST_PATH,
    SHEET_ID_DEFAULT,
    SHEET_NAME_DEFAULT,
    SPREADSHEET_ID_DEFAULT,
    GoogleSheetsClient,
)

BASELINE_SNAPSHOT_PATH = os.path.join(
    PROJECT_ROOT,
    ".agents",
    "teamwork",
    "worker_m3_sheet_sync_1",
    "baseline_rows_1_22_snapshot.json",
)


@pytest.fixture(scope="module")
def sheets_client():
    return GoogleSheetsClient()


@pytest.fixture(scope="module")
def manifest_data():
    with open(DEFAULT_MANIFEST_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["episodes"]


@pytest.fixture(scope="module")
def baseline_snapshot():
    assert os.path.exists(BASELINE_SNAPSHOT_PATH), f"Baseline snapshot missing at {BASELINE_SNAPSHOT_PATH}"
    with open(BASELINE_SNAPSHOT_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def live_grid_data(sheets_client):
    """
    Fetches live gridData for Tab Hạnh A1:J85 with includeGridData=True.
    Returns the RowData list.
    """
    url = (
        f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID_DEFAULT}"
        f"?ranges='{SHEET_NAME_DEFAULT}'!A1:J85&includeGridData=true"
    )
    headers = {"Authorization": f"Bearer {sheets_client.access_token}"}
    resp = sheets_client.session.get(url, headers=headers)
    assert resp.status_code == 200, f"Failed to get gridData: {resp.text}"
    body = resp.json()
    sheets = body.get("sheets", [])
    assert len(sheets) > 0, "No sheet returned"
    data = sheets[0].get("data", [])
    assert len(data) > 0, "No data block returned"
    row_data = data[0].get("rowData", [])
    return row_data


@pytest.fixture(scope="module")
def live_values_extended(sheets_client):
    """
    Fetches raw formatted values for A1:Z100 to stress-test boundaries and column leakage.
    """
    url = (
        f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID_DEFAULT}/values/"
        f"'{SHEET_NAME_DEFAULT}'!A1:Z100?valueRenderOption=FORMATTED_VALUE"
    )
    headers = {"Authorization": f"Bearer {sheets_client.access_token}"}
    resp = sheets_client.session.get(url, headers=headers)
    assert resp.status_code == 200, f"Failed to get values: {resp.text}"
    return resp.json().get("values", [])


class TestEmpiricalBoundaryIntegrity:
    """Stress-tests boundaries: Row 1, Rows 2-22, Row 23, Row 72, Row 73+, and Columns K-Z."""

    def test_row_1_header_integrity(self, live_values_extended):
        assert len(live_values_extended) >= 1, "Tab Hạnh is completely empty!"
        header = live_values_extended[0]
        expected_header = [
            "Tên key",
            "Tập nào",
            "Nhân vật nói đến",
            "Nội dung vụ án",
            "Ghi Chú đoạn trùng",
            "Ngày",
            "Tiến độ hoàn thành",
            "Link đăng",
            "Kênh đăng",
            "Kiểm tra đăng",
        ]
        assert header[:10] == expected_header, f"Header row 1 mismatch: {header}"

    def test_rows_2_to_22_identical_to_baseline(self, live_values_extended, baseline_snapshot):
        baseline_values = baseline_snapshot["values"]  # 22 rows (header + S14E01..S14E21)
        for r_idx in range(1, 22):  # rows 2 to 22 (0-based indices 1 to 21)
            expected_row = baseline_values[r_idx]
            actual_row = live_values_extended[r_idx] if r_idx < len(live_values_extended) else []
            # Pad actual_row to 10 columns for comparison
            actual_padded = actual_row + [""] * (10 - len(actual_row))
            expected_padded = expected_row + [""] * (10 - len(expected_row))
            assert actual_padded[:10] == expected_padded[:10], (
                f"Row {r_idx + 1} (S14 baseline) was MUTATED! "
                f"Expected: {expected_padded[:10]}, Actual: {actual_padded[:10]}"
            )

    def test_row_22_to_23_boundary_transition(self, live_values_extended):
        row_22 = live_values_extended[21]
        row_23 = live_values_extended[22]

        # Row 22 is S14E21: Col A should be blank, Col B starts with S14E21
        assert "S14E21 - Expert Witness" in row_22[1], f"Row 22 unexpected: {row_22}"

        # Row 23 is S13E01: Col A must be 'Forensic Files', Col B must be 'S13E01 - Frozen Assets'
        assert row_23[0] == "Forensic Files", f"Row 23 Col A must be 'Forensic Files', got {row_23[0]}"
        assert row_23[1] == "S13E01 - Frozen Assets", f"Row 23 Col B must be 'S13E01 - Frozen Assets', got {row_23[1]}"

    def test_row_72_end_of_s13(self, live_values_extended):
        assert len(live_values_extended) >= 72, f"Expected at least 72 rows, got {len(live_values_extended)}"
        row_72 = live_values_extended[71]
        assert len(row_72) >= 2, f"Row 72 is truncated: {row_72}"
        assert row_72[1] == "S13E50 - Best Foot Forward", (
            f"Row 72 Col B must be 'S13E50 - Best Foot Forward', got {row_72[1]}"
        )

    def test_rows_73_plus_completely_empty(self, live_values_extended):
        # Rows after row 72 (0-based index 72+) must have no non-empty values
        for idx in range(72, len(live_values_extended)):
            row = live_values_extended[idx]
            non_empty = [c for c in row if str(c).strip() != ""]
            assert len(non_empty) == 0, (
                f"Row {idx + 1} is not empty! Found values: {non_empty}"
            )

    def test_columns_k_to_z_completely_empty(self, live_values_extended):
        # Check rows 1 to min(85, len(live_values_extended))
        for idx, row in enumerate(live_values_extended[:85]):
            if len(row) > 10:
                extra_cols = [c for c in row[10:] if str(c).strip() != ""]
                assert len(extra_cols) == 0, (
                    f"Row {idx + 1} has values leaking into Col K+: {extra_cols}"
                )


class TestEmpiricalManifestFidelity:
    """Stress-tests all 50 rows against authoritative manifest data."""

    def test_all_50_episodes_present_and_strictly_ordered(self, live_values_extended, manifest_data):
        for ep_idx in range(1, 51):
            row_idx = 21 + ep_idx  # 0-based index for row 22+ep_idx (e.g. ep 1 -> index 22 = row 23)
            row = live_values_extended[row_idx]
            ep_code = f"S13E{ep_idx:02d}"
            ep_manifest = manifest_data[ep_code]

            # Col B check
            expected_title = f"{ep_code} - {ep_manifest['english_title']}"
            assert row[1] == expected_title, (
                f"Row {row_idx + 1} Col B mismatch: expected '{expected_title}', got '{row[1]}'"
            )

            # Col C check
            assert row[2] == ep_manifest["characters_col_c"], (
                f"Row {row_idx + 1} Col C characters mismatch for {ep_code}"
            )

            # Col D check
            assert row[3] == ep_manifest["doc_url"], (
                f"Row {row_idx + 1} Col D doc URL mismatch for {ep_code}"
            )

    def test_no_placeholder_tokens_in_s13(self, live_values_extended):
        forbidden_tokens = ["TODO", "[TBD]", "PLACEHOLDER", "UNKNOWN", "N/A", "undefined", "null"]
        for row_idx in range(22, 72):
            row = live_values_extended[row_idx]
            for col_idx, cell in enumerate(row):
                cell_str = str(cell).upper()
                for token in forbidden_tokens:
                    assert token not in cell_str, (
                        f"Forbidden placeholder '{token}' found in Row {row_idx + 1}, Col {chr(65 + col_idx)}: {cell}"
                    )

    def test_unique_titles_and_urls(self, live_values_extended):
        titles = set()
        urls = set()
        for row_idx in range(22, 72):
            row = live_values_extended[row_idx]
            title = row[1]
            url = row[3]
            assert title not in titles, f"Duplicate episode title found in row {row_idx + 1}: {title}"
            assert url not in urls, f"Duplicate doc URL found in row {row_idx + 1}: {url}"
            titles.add(title)
            urls.add(url)
        assert len(titles) == 50
        assert len(urls) == 50


class TestEmpiricalDeepGridFormatting:
    """Stress-tests formatting, hyperlinks, textFormat, and dataValidation using live includeGridData=True."""

    def test_col_a_grouping_invariant(self, live_grid_data):
        # Row 23 (index 22): "Forensic Files"
        row_23_cells = live_grid_data[22].get("values", [])
        col_a_23 = row_23_cells[0].get("userEnteredValue", {}).get("stringValue", "")
        assert col_a_23 == "Forensic Files", f"Row 23 Col A must be 'Forensic Files', got '{col_a_23}'"

        # Rows 24 to 72 (indices 23 to 71): must be blank
        for r_idx in range(23, 72):
            cells = live_grid_data[r_idx].get("values", [])
            val = cells[0].get("userEnteredValue", {}).get("stringValue", "") if len(cells) > 0 else ""
            assert val == "", f"Row {r_idx + 1} Col A must be blank, got '{val}'"

    def test_col_d_hyperlink_and_clip_formatting(self, live_grid_data, manifest_data):
        for ep_idx in range(1, 51):
            r_idx = 21 + ep_idx
            ep_code = f"S13E{ep_idx:02d}"
            expected_url = manifest_data[ep_code]["doc_url"]

            cells = live_grid_data[r_idx].get("values", [])
            assert len(cells) >= 4, f"Row {r_idx + 1} has insufficient columns: {len(cells)}"
            cell_d = cells[3]

            # 1. Stored value
            val = cell_d.get("userEnteredValue", {}).get("stringValue", "")
            assert val == expected_url, f"Row {r_idx + 1} Col D value mismatch"

            # 2. wrapStrategy CLIP
            fmt = cell_d.get("userEnteredFormat", {})
            wrap = fmt.get("wrapStrategy")
            assert wrap == "CLIP", f"Row {r_idx + 1} Col D wrapStrategy must be CLIP, got '{wrap}'"

            # 3. textFormat: underline and link URI
            text_fmt = fmt.get("textFormat", {})
            assert text_fmt.get("underline") is True, f"Row {r_idx + 1} Col D underline must be True"

            link_uri = text_fmt.get("link", {}).get("uri")
            assert link_uri == expected_url, f"Row {r_idx + 1} Col D textFormat.link.uri mismatch: {link_uri}"

            # 4. Foreground color: #1155cc (~0.0667, ~0.3333, ~0.8)
            color = text_fmt.get("foregroundColor", {})
            r = color.get("red", 0)
            g = color.get("green", 0)
            b = color.get("blue", 0)
            assert abs(r - BLUE_LINK_COLOR["red"]) < 0.05, f"Row {r_idx + 1} Red color off: {r}"
            assert abs(g - BLUE_LINK_COLOR["green"]) < 0.05, f"Row {r_idx + 1} Green color off: {g}"
            assert abs(b - BLUE_LINK_COLOR["blue"]) < 0.05, f"Row {r_idx + 1} Blue color off: {b}"

    def test_col_f_date_formatting_and_centering(self, live_grid_data):
        for r_idx in range(22, 72):
            cells = live_grid_data[r_idx].get("values", [])
            assert len(cells) >= 6, f"Row {r_idx + 1} has insufficient columns"
            cell_f = cells[5]

            # 1. Date serial number
            num_val = cell_f.get("userEnteredValue", {}).get("numberValue")
            assert num_val == 46331, f"Row {r_idx + 1} Col F expected serial 46331, got {num_val}"

            # 2. Formatted value
            fmt_val = cell_f.get("formattedValue")
            assert fmt_val == "5/11/2026", f"Row {r_idx + 1} Col F expected '5/11/2026', got '{fmt_val}'"

            # 3. Number format
            fmt = cell_f.get("userEnteredFormat", {})
            num_fmt = fmt.get("numberFormat", {})
            assert num_fmt.get("type") == "DATE", f"Row {r_idx + 1} Col F numberFormat.type must be DATE"
            assert num_fmt.get("pattern") == "d/m/yyyy", f"Row {r_idx + 1} Col F pattern must be d/m/yyyy"

            # 4. Centering
            align = fmt.get("horizontalAlignment")
            assert align == "CENTER", f"Row {r_idx + 1} Col F alignment must be CENTER, got '{align}'"

    def test_col_g_and_j_boolean_checkboxes(self, live_grid_data):
        for r_idx in range(22, 72):
            cells = live_grid_data[r_idx].get("values", [])
            assert len(cells) >= 10, f"Row {r_idx + 1} has insufficient columns: {len(cells)}"

            for col_idx, col_name in [(6, "G"), (9, "J")]:
                cell = cells[col_idx]

                # 1. Boolean value FALSE
                val = cell.get("userEnteredValue", {}).get("boolValue")
                assert val is False, f"Row {r_idx + 1} Col {col_name} value must be bool False, got {val}"

                # 2. Formatted value
                fmt_val = cell.get("formattedValue")
                assert fmt_val == "FALSE", f"Row {r_idx + 1} Col {col_name} formattedValue must be 'FALSE'"

                # 3. DataValidation BOOLEAN
                dv = cell.get("dataValidation", {})
                cond = dv.get("condition", {})
                assert cond.get("type") == "BOOLEAN", (
                    f"Row {r_idx + 1} Col {col_name} dataValidation condition type must be BOOLEAN, got {cond.get('type')}"
                )
                # Note: Google Sheets API v4 omits showCustomUi if True for condition type BOOLEAN
                assert dv.get("showCustomUi", True) is True, (
                    f"Row {r_idx + 1} Col {col_name} showCustomUi must not be False"
                )

                # 4. Centering
                fmt = cell.get("userEnteredFormat", {})
                align = fmt.get("horizontalAlignment")
                assert align == "CENTER", f"Row {r_idx + 1} Col {col_name} alignment must be CENTER, got '{align}'"

    def test_empty_columns_e_h_i(self, live_grid_data):
        for r_idx in range(22, 72):
            cells = live_grid_data[r_idx].get("values", [])
            assert len(cells) >= 10
            for col_idx, col_name in [(4, "E"), (7, "H"), (8, "I")]:
                cell = cells[col_idx]
                val = cell.get("userEnteredValue", {})
                # Value should be empty or stringValue ""
                s_val = val.get("stringValue", "")
                assert s_val == "", f"Row {r_idx + 1} Col {col_name} must be empty string, got '{s_val}'"

    def test_doc_urls_exist_in_drive_folder(self, sheets_client, live_values_extended):
        """Stress-tests that all 50 doc URLs in Tab Hạnh resolve to real files in the target Drive folder."""
        drive_url = (
            "https://www.googleapis.com/drive/v3/files"
            "?q='13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A'+in+parents+and+trashed=false"
            "&pageSize=100&fields=files(id,name)"
        )
        headers = {"Authorization": f"Bearer {sheets_client.access_token}"}
        resp = sheets_client.session.get(drive_url, headers=headers)
        assert resp.status_code == 200, f"Failed to list Drive files: {resp.text}"
        files = resp.json().get("files", [])
        drive_file_ids = {f["id"] for f in files}

        missing = []
        for r_idx in range(22, 72):
            row = live_values_extended[r_idx]
            url = row[3]
            match = re.search(r"/document/d/([a-zA-Z0-9_-]+)/edit", url)
            assert match, f"Row {r_idx + 1} URL malformed: '{url}'"
            doc_id = match.group(1)
            if doc_id not in drive_file_ids:
                missing.append((r_idx + 1, row[1], doc_id))

        assert len(missing) == 0, f"Found {len(missing)} doc IDs in Sheet not present in Drive folder: {missing}"

    def test_font_family_and_size_conformance(self, live_grid_data):
        """Verifies font family is Arial and size is 10 across all synchronized cells."""
        for r_idx in range(22, 72):
            cells = live_grid_data[r_idx].get("values", [])
            for col_idx in [1, 2, 3, 5, 6, 9]:  # non-empty cols
                eff_fmt = cells[col_idx].get("effectiveFormat", {})
                text_fmt = eff_fmt.get("textFormat", {})
                font = text_fmt.get("fontFamily")
                size = text_fmt.get("fontSize")
                assert font == "Arial", f"Row {r_idx + 1} Col {chr(65+col_idx)} font must be Arial, got '{font}'"
                assert size == 10, f"Row {r_idx + 1} Col {chr(65+col_idx)} size must be 10, got {size}"

    def test_payload_bounds_mathematical_isolation(self, manifest_data):
        """Verifies build_sync_payload enforces strict disjoint boundary math."""
        from scripts.sync_s13_to_sheet import (
            START_ROW_INDEX,
            build_sync_payload,
            load_and_validate_manifest,
        )
        episodes = load_and_validate_manifest(DEFAULT_MANIFEST_PATH)
        payload = build_sync_payload(
            episodes=episodes,
            sheet_id=SHEET_ID_DEFAULT,
            start_row_index=START_ROW_INDEX,
            serial_date=46331,
        )
        req = payload["requests"][0]["updateCells"]
        r = req["range"]

        assert r["sheetId"] == SHEET_ID_DEFAULT
        assert r["startRowIndex"] == 22
        assert r["endRowIndex"] == 72
        assert r["startColumnIndex"] == 0
        assert r["endColumnIndex"] == 10
        assert len(req["rows"]) == 50

        # Mathematical non-intersection assertion:
        # Rows 1-22 correspond to [0, 22)
        # Synced range is [22, 72)
        # Intersection must be empty set
        set_baseline = set(range(0, 22))
        set_synced = set(range(r["startRowIndex"], r["endRowIndex"]))
        assert len(set_baseline.intersection(set_synced)) == 0, "Payload overlaps with baseline rows 1–22!"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

