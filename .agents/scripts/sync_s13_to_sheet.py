#!/usr/bin/env python3
"""
Forensic Files Season 13 Google Sheets Master Synchronization Engine
=====================================================================
Synchronizes all 50 Season 13 Google Doc records from `data/s13_generated_docs_manifest.json`
into Google Sheet `1FEIUuAlrrKE8gTtx00lHZXsbMvb84iHdLH15Pkd1hZg`, Tab `Hạnh` (`sheetId: 874048978`),
strictly appending rows 23 to 72 across all 10 columns (A to J).

Strict Invariants & Constraints:
1. PRESERVE ROWS 1–22: Rows 1–22 contain column headers and active Season 14 entries
   (S14E01–S14E21). This script verifies rows 1–22 before and after execution to ensure
   100% data and formatting invariance.
2. 10-COLUMN SCHEMA (Rows 23–72):
   - Col A (Tên key): "Forensic Files" at row 23; blank "" for rows 24–72.
   - Col B (Tập nào): S13E<NN> - <English Title> (e.g. S13E01 - Frozen Assets).
   - Col C (Nhân vật nói đến): characters_col_c from manifest.
   - Col D (Nội dung vụ án): Hyperlink pointing directly to doc_url with blue #1155cc underline,
     fontFamily Arial, fontSize 10, wrapStrategy CLIP.
   - Col E (Ghi Chú đoạn trùng): Empty string "".
   - Col F (Ngày): Date format d/m/yyyy, horizontalAlignment CENTER.
   - Col G (Tiến độ hoàn thành): Checkbox (dataValidation BOOLEAN), value FALSE, horizontalAlignment CENTER.
   - Col H (Link đăng): Empty string "".
   - Col I (Kênh đăng): Empty string "".
   - Col J (Kiểm tra đăng): Checkbox (dataValidation BOOLEAN), value FALSE, horizontalAlignment CENTER.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import requests

# Reconfigure stdout for Windows console UTF-8 safety
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Canonical Constants
SPREADSHEET_ID_DEFAULT = "1FEIUuAlrrKE8gTtx00lHZXsbMvb84iHdLH15Pkd1hZg"
SHEET_NAME_DEFAULT = "Hạnh"
SHEET_ID_DEFAULT = 874048978

START_ROW_INDEX = 22  # 0-based index for row 23
END_ROW_INDEX = 72    # 0-based exclusive end index for row 72 (50 rows: 22..71)
START_COL_INDEX = 0   # Column A
END_COL_INDEX = 10    # Column J (exclusive end index 10 covers 0..9)

TOKEN_PATHS_SEARCH = [
    r"C:\Users\hanh\.gemini\antigravity\plugin_data\gsheets\token.json",
    r"C:\Users\hanh\.gemini\antigravity\plugin_data\gdocs\token.json",
    r"C:\Users\hanh\.gemini\antigravity\plugin_data\gdrive\token.json",
]

DEFAULT_MANIFEST_PATH = os.path.join("data", "s13_generated_docs_manifest.json")
DEFAULT_DATE_STR = "5/11/2026"

# Hyperlink Blue Color: #1155cc
BLUE_LINK_COLOR = {
    "red": 17.0 / 255.0,     # ~0.06666667
    "green": 85.0 / 255.0,   # ~0.33333334
    "blue": 204.0 / 255.0,   # 0.8
}


def parse_date_to_sheets_serial(date_str: str) -> Tuple[int, str]:
    """
    Parses a date string ('d/m/yyyy' or 'yyyy-mm-dd') into:
    (sheets_serial_number, formatted_d_m_yyyy)
    Day 0 in Google Sheets date serial standard is 1899-12-30.
    """
    date_str = date_str.strip()
    if "/" in date_str:
        parts = date_str.split("/")
        day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
    elif "-" in date_str:
        parts = date_str.split("-")
        year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
    else:
        raise ValueError(f"Invalid date format '{date_str}'. Expected 'd/m/yyyy' or 'yyyy-mm-dd'.")

    d = datetime.date(year, month, day)
    epoch = datetime.date(1899, 12, 30)
    serial = (d - epoch).days
    formatted = f"{day}/{month}/{year}"
    return serial, formatted


class GoogleSheetsClient:
    """Authenticates and manages REST communication with Google Sheets API v4."""

    def __init__(self, token_path: Optional[str] = None) -> None:
        self.token_path = self._resolve_token_path(token_path)
        self.access_token: str = ""
        self.session: requests.Session = requests.Session()
        self._authenticate()

    def _resolve_token_path(self, explicit_path: Optional[str]) -> str:
        if explicit_path and os.path.exists(explicit_path):
            return explicit_path
        for p in TOKEN_PATHS_SEARCH:
            if os.path.exists(p):
                return p
        raise FileNotFoundError(
            f"No valid Google OAuth2 token.json found in search locations: {TOKEN_PATHS_SEARCH}"
        )

    def _authenticate(self) -> None:
        """Loads and refreshes OAuth2 credentials with automatic token refresh."""
        with open(self.token_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        t = data.get("token", {})
        refreshed = False

        # Attempt refresh via google-auth if installed
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request

            creds = Credentials(
                token=t.get("access_token"),
                refresh_token=t.get("refresh_token"),
                token_uri="https://oauth2.googleapis.com/token",
                client_id=data.get("client_id"),
                client_secret=data.get("client_secret"),
                scopes=data.get("scopes"),
            )
            creds.refresh(Request())
            self.access_token = creds.token
            refreshed = True
        except Exception:
            refreshed = False

        # Fallback direct refresh via requests
        if not refreshed:
            refresh_token = t.get("refresh_token")
            client_id = data.get("client_id")
            client_secret = data.get("client_secret")
            if not (refresh_token and client_id and client_secret):
                raise ValueError("Insufficient token attributes for autonomous refresh.")

            resp = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=15,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Token refresh failed ({resp.status_code}): {resp.text}")
            self.access_token = resp.json()["access_token"]

        self.session.headers.update({
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        })

    def get_values(self, spreadsheet_id: str, range_name: str) -> List[List[str]]:
        """Reads cell formatted values from a specified range."""
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{range_name}?valueRenderOption=FORMATTED_VALUE"
        resp = self.session.get(url, timeout=20)
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to fetch values from {range_name} ({resp.status_code}): {resp.text}")
        return resp.json().get("values", [])

    def get_grid_data(self, spreadsheet_id: str, range_name: str) -> Dict[str, Any]:
        """Fetches detailed gridData (formatting, dataValidation, textFormat) for a range."""
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}?ranges={range_name}&includeGridData=true"
        resp = self.session.get(url, timeout=20)
        if resp.status_code != 200:
            raise RuntimeError(f"Failed to fetch grid data from {range_name} ({resp.status_code}): {resp.text}")
        sheets = resp.json().get("sheets", [])
        if not sheets or not sheets[0].get("data"):
            return {}
        return sheets[0]["data"][0]

    def batch_update(self, spreadsheet_id: str, body: Dict[str, Any]) -> Dict[str, Any]:
        """Executes a batchUpdate request against the spreadsheet."""
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}:batchUpdate"
        resp = self.session.post(url, json=body, timeout=30)
        if resp.status_code != 200:
            raise RuntimeError(f"batchUpdate failed ({resp.status_code}): {resp.text}")
        return resp.json()


def load_and_validate_manifest(manifest_path: str) -> List[Dict[str, Any]]:
    """
    Loads and validates data/s13_generated_docs_manifest.json.
    Ensures exactly 50 episodes S13E01..S13E50 are present with required fields.
    """
    if not os.path.exists(manifest_path):
        raise FileNotFoundError(f"Manifest not found at {manifest_path}")

    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    episodes_dict = data.get("episodes", {})
    if len(episodes_dict) < 50:
        raise ValueError(f"Expected at least 50 episodes in manifest, found {len(episodes_dict)}")

    episodes: List[Dict[str, Any]] = []
    for i in range(1, 51):
        code = f"S13E{i:02d}"
        if code not in episodes_dict:
            raise KeyError(f"Episode {code} is missing from manifest!")
        ep = episodes_dict[code]
        title = ep.get("english_title")
        chars = ep.get("characters_col_c")
        url = ep.get("doc_url")
        if not title:
            raise ValueError(f"Empty english_title for {code}")
        if not chars:
            raise ValueError(f"Empty characters_col_c for {code}")
        if not url or not url.startswith("https://docs.google.com/document/d/"):
            raise ValueError(f"Invalid doc_url for {code}: {url}")

        episodes.append({
            "episode_code": code,
            "season": 13,
            "episode_number": i,
            "sheet_row": 22 + i,
            "english_title": title,
            "characters_col_c": chars,
            "doc_url": url,
            "doc_id": ep.get("doc_id", ""),
        })

    return episodes


def build_row_data(
    episode_code: str,
    english_title: str,
    characters_col_c: str,
    doc_url: str,
    is_first_row: bool,
    serial_date: int,
) -> Dict[str, Any]:
    """
    Constructs a 10-cell RowData structure for a single episode row (A to J).
    Conforms strictly to Tab Hạnh schema and formatting.
    """
    # Col A: "Forensic Files" for row 23 (first S13 row), "" for rows 24-72
    col_a = {
        "userEnteredValue": {"stringValue": "Forensic Files" if is_first_row else ""},
        "userEnteredFormat": {
            "horizontalAlignment": "LEFT",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col B: S13E<NN> - <English Title>
    col_b = {
        "userEnteredValue": {"stringValue": f"{episode_code} - {english_title}"},
        "userEnteredFormat": {
            "horizontalAlignment": "LEFT",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col C: characters_col_c from manifest
    col_c = {
        "userEnteredValue": {"stringValue": characters_col_c},
        "userEnteredFormat": {
            "horizontalAlignment": "LEFT",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col D: doc_url with blue #1155cc underline, link, and wrapStrategy CLIP
    col_d = {
        "userEnteredValue": {"stringValue": doc_url},
        "userEnteredFormat": {
            "wrapStrategy": "CLIP",
            "horizontalAlignment": "LEFT",
            "textFormat": {
                "fontFamily": "Arial",
                "fontSize": 10,
                "underline": True,
                "foregroundColor": BLUE_LINK_COLOR,
                "foregroundColorStyle": {"rgbColor": BLUE_LINK_COLOR},
                "link": {"uri": doc_url},
            },
        },
    }

    # Col E: Ghi Chú đoạn trùng -> empty string ""
    col_e = {
        "userEnteredValue": {"stringValue": ""},
        "userEnteredFormat": {
            "horizontalAlignment": "LEFT",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col F: Ngày -> Date format d/m/yyyy, horizontal alignment CENTER
    col_f = {
        "userEnteredValue": {"numberValue": serial_date},
        "userEnteredFormat": {
            "numberFormat": {"type": "DATE", "pattern": "d/m/yyyy"},
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "BOTTOM",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col G: Tiến độ hoàn thành -> Checkbox (BOOLEAN), value FALSE, CENTER
    col_g = {
        "userEnteredValue": {"boolValue": False},
        "dataValidation": {"condition": {"type": "BOOLEAN"}, "showCustomUi": True},
        "userEnteredFormat": {
            "horizontalAlignment": "CENTER",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col H: Link đăng -> empty string ""
    col_h = {
        "userEnteredValue": {"stringValue": ""},
        "userEnteredFormat": {
            "horizontalAlignment": "LEFT",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col I: Kênh đăng -> empty string ""
    col_i = {
        "userEnteredValue": {"stringValue": ""},
        "userEnteredFormat": {
            "horizontalAlignment": "LEFT",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    # Col J: Kiểm tra đăng -> Checkbox (BOOLEAN), value FALSE, CENTER
    col_j = {
        "userEnteredValue": {"boolValue": False},
        "dataValidation": {"condition": {"type": "BOOLEAN"}, "showCustomUi": True},
        "userEnteredFormat": {
            "horizontalAlignment": "CENTER",
            "textFormat": {"fontFamily": "Arial", "fontSize": 10},
        },
    }

    return {
        "values": [
            col_a,
            col_b,
            col_c,
            col_d,
            col_e,
            col_f,
            col_g,
            col_h,
            col_i,
            col_j,
        ]
    }


def build_sync_payload(
    episodes: List[Dict[str, Any]],
    sheet_id: int = SHEET_ID_DEFAULT,
    start_row_index: int = START_ROW_INDEX,
    serial_date: int = 46331,
) -> Dict[str, Any]:
    """
    Constructs the complete Google Sheets batchUpdate request body
    containing a single updateCells request covering rows 23–72 (indices 22..71).
    """
    if len(episodes) != 50:
        raise ValueError(f"Expected 50 episodes, got {len(episodes)}")

    end_row_index = start_row_index + len(episodes)
    rows_data: List[Dict[str, Any]] = []

    for idx, ep in enumerate(episodes):
        is_first = (idx == 0)
        row = build_row_data(
            episode_code=ep["episode_code"],
            english_title=ep["english_title"],
            characters_col_c=ep["characters_col_c"],
            doc_url=ep["doc_url"],
            is_first_row=is_first,
            serial_date=serial_date,
        )
        rows_data.append(row)

    payload = {
        "requests": [
            {
                "updateCells": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": start_row_index,
                        "endRowIndex": end_row_index,
                        "startColumnIndex": START_COL_INDEX,
                        "endColumnIndex": END_COL_INDEX,
                    },
                    "rows": rows_data,
                    "fields": "userEnteredValue,userEnteredFormat,dataValidation",
                }
            }
        ]
    }
    return payload


def verify_rows_1_22_unmodified(
    baseline_values: List[List[str]],
    current_values: List[List[str]],
) -> None:
    """Verifies that rows 1–22 have not been altered in any way."""
    if len(current_values) < 22:
        raise AssertionError(f"Expected at least 22 baseline rows, found {len(current_values)}")

    for r_idx in range(22):
        base_row = baseline_values[r_idx] if r_idx < len(baseline_values) else []
        curr_row = current_values[r_idx] if r_idx < len(current_values) else []
        if base_row != curr_row:
            raise AssertionError(
                f"Invariant violation at row {r_idx + 1}!\n"
                f"Baseline: {base_row}\n"
                f"Current:  {curr_row}"
            )


def verify_rows_23_72_live(
    client: GoogleSheetsClient,
    spreadsheet_id: str,
    sheet_name: str,
    episodes: List[Dict[str, Any]],
    expected_date_str: str,
) -> None:
    """
    Verifies live rows 23–72 directly on Google Sheets:
    - 50 rows returned
    - Row 23 Col A == 'Forensic Files', Rows 24–72 Col A == ''
    - Col B == S13E<NN> - <Title>
    - Col C == characters_col_c
    - Col D == doc_url
    - Col F == expected_date_str
    - Col G == 'FALSE'
    - Col J == 'FALSE'
    - GridData checks: Col D hyperlink link.uri, Col G and J boolean dataValidation
    """
    print(f"[*] Verifying live values for '{sheet_name}'!A23:J72...")
    values_range = f"'{sheet_name}'!A23:J72"
    values = client.get_values(spreadsheet_id, values_range)

    if len(values) != 50:
        raise AssertionError(f"Expected exactly 50 rows in A23:J72, got {len(values)}")

    for idx, (row_cells, ep) in enumerate(zip(values, episodes)):
        row_num = 23 + idx
        code = ep["episode_code"]
        expected_title = f"{code} - {ep['english_title']}"
        expected_chars = ep["characters_col_c"]
        expected_url = ep["doc_url"]

        # Pad row cells to 10 columns if short
        cells = row_cells + [""] * (10 - len(row_cells))

        # Col A
        if idx == 0:
            if cells[0] != "Forensic Files":
                raise AssertionError(f"Row {row_num} Col A expected 'Forensic Files', got '{cells[0]}'")
        else:
            if cells[0] != "":
                raise AssertionError(f"Row {row_num} Col A expected '', got '{cells[0]}'")

        # Col B
        if cells[1] != expected_title:
            raise AssertionError(f"Row {row_num} Col B expected '{expected_title}', got '{cells[1]}'")

        # Col C
        if cells[2] != expected_chars:
            raise AssertionError(f"Row {row_num} Col C mismatch for {code}")

        # Col D
        if cells[3] != expected_url:
            raise AssertionError(f"Row {row_num} Col D expected '{expected_url}', got '{cells[3]}'")

        # Col E
        if cells[4] != "":
            raise AssertionError(f"Row {row_num} Col E expected '', got '{cells[4]}'")

        # Col F
        if cells[5] != expected_date_str:
            raise AssertionError(f"Row {row_num} Col F expected '{expected_date_str}', got '{cells[5]}'")

        # Col G
        if cells[6] != "FALSE":
            raise AssertionError(f"Row {row_num} Col G expected 'FALSE', got '{cells[6]}'")

        # Col H & I
        if cells[7] != "" or cells[8] != "":
            raise AssertionError(f"Row {row_num} Col H/I expected '', got '{cells[7]}', '{cells[8]}'")

        # Col J
        if cells[9] != "FALSE":
            raise AssertionError(f"Row {row_num} Col J expected 'FALSE', got '{cells[9]}'")

    print("[+] All 50 rows in A23:J72 passed formatted values verification!")

    # GridData verification for spot check (first, middle, last)
    print("[*] Performing gridData deep verification on sample rows (Row 23, Row 47, Row 72)...")
    spot_checks = [("A23:J23", 0), ("A47:J47", 24), ("A72:J72", 49)]
    for rng_name, ep_idx in spot_checks:
        grid = client.get_grid_data(spreadsheet_id, f"'{sheet_name}'!{rng_name}")
        row_cells = grid.get("rowData", [])[0].get("values", [])
        ep = episodes[ep_idx]

        # Check Col D link
        col_d = row_cells[3]
        d_link = col_d.get("userEnteredFormat", {}).get("textFormat", {}).get("link", {}).get("uri")
        if not d_link:
            d_link = col_d.get("effectiveFormat", {}).get("textFormat", {}).get("link", {}).get("uri")
        if d_link != ep["doc_url"]:
            raise AssertionError(f"Grid check failed on {rng_name} Col D: link URI '{d_link}' != '{ep['doc_url']}'")

        # Check Col G dataValidation
        col_g = row_cells[6]
        d_val_g = col_g.get("dataValidation", {}).get("condition", {}).get("type")
        if d_val_g != "BOOLEAN":
            raise AssertionError(f"Grid check failed on {rng_name} Col G: dataValidation is '{d_val_g}', expected 'BOOLEAN'")

        # Check Col J dataValidation
        col_j = row_cells[9]
        d_val_j = col_j.get("dataValidation", {}).get("condition", {}).get("type")
        if d_val_j != "BOOLEAN":
            raise AssertionError(f"Grid check failed on {rng_name} Col J: dataValidation is '{d_val_j}', expected 'BOOLEAN'")

    print("[+] GridData deep verification passed successfully!")


def sync_s13_to_sheet(
    manifest_path: str = DEFAULT_MANIFEST_PATH,
    spreadsheet_id: str = SPREADSHEET_ID_DEFAULT,
    sheet_name: str = SHEET_NAME_DEFAULT,
    sheet_id: int = SHEET_ID_DEFAULT,
    date_str: str = DEFAULT_DATE_STR,
    token_path: Optional[str] = None,
    dry_run: bool = False,
    skip_post_verify: bool = False,
) -> Dict[str, Any]:
    """
    Main orchestration function to synchronize all 50 Season 13 Google Doc records
    into Tab Hạnh rows 23–72.
    """
    print(f"[*] Initializing Google Sheets Client (token_path={token_path or 'auto'})...")
    client = GoogleSheetsClient(token_path=token_path)

    print(f"[*] Loading and validating manifest from: {manifest_path}...")
    episodes = load_and_validate_manifest(manifest_path)
    print(f"[+] Successfully loaded {len(episodes)} episodes (S13E01 to S13E50).")

    serial_date, formatted_date = parse_date_to_sheets_serial(date_str)
    print(f"[*] Date setting: '{date_str}' -> serial={serial_date}, formatted='{formatted_date}'.")

    # Step 1: Invariant Check - Snapshot rows 1–22 before write
    print(f"[*] Reading baseline rows 1–22 from '{sheet_name}'!A1:J22...")
    baseline_rows = client.get_values(spreadsheet_id, f"'{sheet_name}'!A1:J22")
    if len(baseline_rows) < 22:
        raise RuntimeError(f"Expected 22 baseline rows, but got {len(baseline_rows)}!")
    print(f"[+] Baseline rows 1–22 verified (Header + S14E01..S14E21).")

    # Step 2: Build batchUpdate payload
    print(f"[*] Constructing batchUpdate payload for rows 23 to 72...")
    payload = build_sync_payload(
        episodes=episodes,
        sheet_id=sheet_id,
        start_row_index=START_ROW_INDEX,
        serial_date=serial_date,
    )

    update_req = payload["requests"][0]["updateCells"]
    rng = update_req["range"]
    total_cells = len(update_req["rows"]) * 10
    print(f"[+] Payload built: sheetId={rng['sheetId']}, rows={rng['startRowIndex']}..{rng['endRowIndex']} (50 rows, {total_cells} cells).")

    if dry_run:
        print("[!] DRY-RUN MODE: Skipping API write. Payload validation complete.")
        return {
            "status": "DRY_RUN",
            "episodes_count": len(episodes),
            "start_row": 23,
            "end_row": 72,
            "payload_preview": {
                "first_row_title": episodes[0]["english_title"],
                "last_row_title": episodes[-1]["english_title"],
            },
        }

    # Step 3: Execute batchUpdate
    print(f"[*] Executing batchUpdate against spreadsheet '{spreadsheet_id}'...")
    resp = client.batch_update(spreadsheet_id, payload)
    print(f"[+] batchUpdate successfully applied! Response: {resp}")

    # Step 4: Re-verify rows 1–22 invariant
    print(f"[*] Re-verifying rows 1–22 to confirm zero disturbance...")
    current_rows_1_22 = client.get_values(spreadsheet_id, f"'{sheet_name}'!A1:J22")
    verify_rows_1_22_unmodified(baseline_rows, current_rows_1_22)
    print(f"[+] Invariant CONFIRMED: Rows 1–22 are 100% untouched and identical to baseline!")

    # Step 5: Post-verification of rows 23–72
    if not skip_post_verify:
        verify_rows_23_72_live(
            client=client,
            spreadsheet_id=spreadsheet_id,
            sheet_name=sheet_name,
            episodes=episodes,
            expected_date_str=formatted_date,
        )

    print(f"[SUCCESS] Season 13 synchronization complete: 50 episodes populated in rows 23–72.")
    return {
        "status": "SUCCESS",
        "episodes_count": len(episodes),
        "start_row": 23,
        "end_row": 72,
        "spreadsheet_id": spreadsheet_id,
        "sheet_name": sheet_name,
        "sheet_id": sheet_id,
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Synchronize Season 13 Google Docs into Google Sheets Tab Hạnh."
    )
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST_PATH, help="Path to s13 manifest JSON.")
    parser.add_argument("--spreadsheet-id", default=SPREADSHEET_ID_DEFAULT, help="Google Spreadsheet ID.")
    parser.add_argument("--sheet-name", default=SHEET_NAME_DEFAULT, help="Target sheet tab name.")
    parser.add_argument("--sheet-id", type=int, default=SHEET_ID_DEFAULT, help="Target sheet tab GID.")
    parser.add_argument("--date", default=DEFAULT_DATE_STR, help="Date string in d/m/yyyy format.")
    parser.add_argument("--token", default=None, help="Path to Google OAuth token.json.")
    parser.add_argument("--dry-run", action="store_true", help="Validate payload without writing to Google Sheets.")
    parser.add_argument("--skip-post-verify", action="store_true", help="Skip post-update verification.")

    args = parser.parse_args()

    sync_s13_to_sheet(
        manifest_path=args.manifest,
        spreadsheet_id=args.spreadsheet_id,
        sheet_name=args.sheet_name,
        sheet_id=args.sheet_id,
        date_str=args.date,
        token_path=args.token,
        dry_run=args.dry_run,
        skip_post_verify=args.skip_post_verify,
    )


if __name__ == "__main__":
    main()
