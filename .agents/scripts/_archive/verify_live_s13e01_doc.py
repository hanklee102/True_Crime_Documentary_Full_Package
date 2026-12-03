#!/usr/bin/env python3
"""
Empirical Verification Test Suite for Live Google Doc S13E01
===========================================================
Audits Google Doc ID: 1pJMtZ3pZypUrV8CD1y26tZ6i1VL02Z3QGAoVIVCVRx4
Target Parent Drive Folder: 13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A
"""

import json
import math
import os
import sys
from typing import Any, Dict, List, Tuple

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

import requests
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

TOKEN_PATH = r"C:\Users\hanh\.gemini\antigravity\plugin_data\gdocs\token.json"
TARGET_DOC_ID = "1pJMtZ3pZypUrV8CD1y26tZ6i1VL02Z3QGAoVIVCVRx4"
TARGET_FOLDER_ID = "13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A"

EXPECTED_WIDTH_PT = 595.2755905511812
EXPECTED_HEIGHT_PT = 841.8897637795277
EXPECTED_MARGIN_PT = 72.0
EXPECTED_HEADER_FOOTER_MARGIN_PT = 36.0

# Colors (normalized rgb: 0..1)
# #8B0000 -> 139/255 = 0.545098, 0, 0
# #4F81BD -> 79/255 = 0.3098, 129/255 = 0.50588, 189/255 = 0.741176
# #003366 -> 0, 51/255 = 0.2, 102/255 = 0.4
COLOR_RED = (0.54509807, 0.0, 0.0)
COLOR_BORDER_BLUE = (0.30980393, 0.5058824, 0.7411765)
COLOR_NAVY = (0.0, 0.2, 0.4)


def color_distance(c1: Tuple[float, float, float], c2: Tuple[float, float, float]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))


def extract_rgb(color_dict: Dict[str, Any]) -> Tuple[float, float, float]:
    """Handles both direct rgbColor and nested color.rgbColor structures."""
    if not color_dict:
        return (0.0, 0.0, 0.0)
    # Check if nested under another 'color' key
    c = color_dict.get("color", color_dict)
    if "color" in c:
        c = c.get("color", c)
    rgb = c.get("rgbColor", {})
    return (
        rgb.get("red", 0.0),
        rgb.get("green", 0.0),
        rgb.get("blue", 0.0)
    )


def get_authenticated_session() -> requests.Session:
    with open(TOKEN_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    t = data.get("token", {})
    creds = Credentials(
        token=t.get("access_token"),
        refresh_token=t.get("refresh_token"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=data.get("client_id"),
        client_secret=data.get("client_secret"),
        scopes=data.get("scopes"),
    )
    creds.refresh(Request())
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {creds.token}",
        "Content-Type": "application/json",
    })
    return session


def audit_document() -> Dict[str, Any]:
    session = get_authenticated_session()

    results = {
        "doc_id": TARGET_DOC_ID,
        "gates": {},
        "overall_status": "PENDING",
        "details": {}
    }

    # -------------------------------------------------------------
    # Gate 1: Drive File Metadata & Folder Check
    # -------------------------------------------------------------
    print("--- [Gate 1: Drive File Metadata & Parent Folder] ---")
    drive_url = f"https://www.googleapis.com/drive/v3/files/{TARGET_DOC_ID}?fields=id,name,parents,mimeType,trashed"
    drive_resp = session.get(drive_url, timeout=20)
    if drive_resp.status_code != 200:
        results["gates"]["gate1_drive_metadata"] = {
            "status": "FAIL",
            "error": f"Drive API returned {drive_resp.status_code}: {drive_resp.text}"
        }
        return results

    drive_file = drive_resp.json()
    doc_title = drive_file.get("name", "")
    parents = drive_file.get("parents", [])
    mime_type = drive_file.get("mimeType", "")
    trashed = drive_file.get("trashed", False)

    in_target_folder = TARGET_FOLDER_ID in parents
    is_doc_mime = (mime_type == "application/vnd.google-apps.document")
    not_trashed = (trashed is False)

    gate1_pass = in_target_folder and is_doc_mime and not_trashed
    results["gates"]["gate1_drive_metadata"] = {
        "status": "PASS" if gate1_pass else "FAIL",
        "title": doc_title,
        "parents": parents,
        "in_target_folder": in_target_folder,
        "mime_type": mime_type,
        "trashed": trashed
    }
    print(f"Title: {doc_title}")
    print(f"Parent folder matches {TARGET_FOLDER_ID}: {in_target_folder} (parents={parents})")
    print(f"MimeType: {mime_type}, Trashed: {trashed} -> Gate 1: {results['gates']['gate1_drive_metadata']['status']}")

    # -------------------------------------------------------------
    # Fetch Docs API AST
    # -------------------------------------------------------------
    print("\n--- Fetching Docs API AST ---")
    docs_url = f"https://docs.googleapis.com/v1/documents/{TARGET_DOC_ID}"
    docs_resp = session.get(docs_url, timeout=20)
    if docs_resp.status_code != 200:
        results["gates"]["gate2_docs_fetch"] = {
            "status": "FAIL",
            "error": f"Docs API returned {docs_resp.status_code}: {docs_resp.text}"
        }
        return results

    doc = docs_resp.json()
    doc_style = doc.get("documentStyle", {})
    body = doc.get("body", {})
    elements = body.get("content", [])

    # -------------------------------------------------------------
    # Gate 2: Page Geometry & Document Setup
    # -------------------------------------------------------------
    print("\n--- [Gate 2: Page Geometry & Margins] ---")
    doc_mode = doc_style.get("documentFormat", {}).get("documentMode")
    page_size = doc_style.get("pageSize", {})
    width = page_size.get("width", {}).get("magnitude", 0.0)
    height = page_size.get("height", {}).get("magnitude", 0.0)
    m_top = doc_style.get("marginTop", {}).get("magnitude", 0.0)
    m_bottom = doc_style.get("marginBottom", {}).get("magnitude", 0.0)
    m_left = doc_style.get("marginLeft", {}).get("magnitude", 0.0)
    m_right = doc_style.get("marginRight", {}).get("magnitude", 0.0)
    m_header = doc_style.get("marginHeader", {}).get("magnitude", 0.0)
    m_footer = doc_style.get("marginFooter", {}).get("magnitude", 0.0)

    mode_pass = (doc_mode == "PAGES")
    width_pass = abs(width - EXPECTED_WIDTH_PT) < 0.1
    height_pass = abs(height - EXPECTED_HEIGHT_PT) < 0.1
    margins_pass = (
        abs(m_top - EXPECTED_MARGIN_PT) < 0.01 and
        abs(m_bottom - EXPECTED_MARGIN_PT) < 0.01 and
        abs(m_left - EXPECTED_MARGIN_PT) < 0.01 and
        abs(m_right - EXPECTED_MARGIN_PT) < 0.01
    )
    hf_pass = (
        abs(m_header - EXPECTED_HEADER_FOOTER_MARGIN_PT) < 0.01 and
        abs(m_footer - EXPECTED_HEADER_FOOTER_MARGIN_PT) < 0.01
    )

    gate2_pass = mode_pass and width_pass and height_pass and margins_pass and hf_pass
    results["gates"]["gate2_page_geometry"] = {
        "status": "PASS" if gate2_pass else "FAIL",
        "document_mode": doc_mode,
        "mode_pass": mode_pass,
        "width_pt": width,
        "expected_width_pt": EXPECTED_WIDTH_PT,
        "width_pass": width_pass,
        "height_pt": height,
        "expected_height_pt": EXPECTED_HEIGHT_PT,
        "height_pass": height_pass,
        "margins_pt": {"top": m_top, "bottom": m_bottom, "left": m_left, "right": m_right},
        "margins_pass": margins_pass,
        "header_footer_margins_pt": {"header": m_header, "footer": m_footer},
        "hf_pass": hf_pass
    }
    print(f"Document Mode: {doc_mode} (PASS={mode_pass})")
    print(f"Width: {width:.4f} pt (Expected: {EXPECTED_WIDTH_PT:.4f}, PASS={width_pass})")
    print(f"Height: {height:.4f} pt (Expected: {EXPECTED_HEIGHT_PT:.4f}, PASS={height_pass})")
    print(f"Margins (T, B, L, R): {m_top}, {m_bottom}, {m_left}, {m_right} pt (PASS={margins_pass})")
    print(f"Header/Footer Margins: {m_header}, {m_footer} pt (PASS={hf_pass})")
    print(f"-> Gate 2: {results['gates']['gate2_page_geometry']['status']}")

    # -------------------------------------------------------------
    # Traverse Body Paragraphs & Text Runs
    # -------------------------------------------------------------
    total_characters = 0
    non_ws_characters = 0
    total_paragraphs = 0
    total_text_runs = 0

    non_tnr_runs = []
    bullet_paragraphs = []
    heading1_paragraphs = []
    heading2_paragraphs = []
    title_banner = None
    subtitle_banner = None
    info_lines = []

    full_text_list = []

    for elem in elements:
        if "paragraph" not in elem:
            continue
        total_paragraphs += 1
        para = elem["paragraph"]
        p_style = para.get("paragraphStyle", {})
        p_elements = para.get("elements", [])
        named_style = p_style.get("namedStyleType", "")

        para_text = ""
        para_runs = []

        for p_elem in p_elements:
            if "textRun" in p_elem:
                tr = p_elem["textRun"]
                content = tr.get("content", "")
                para_text += content
                total_characters += len(content)
                non_ws_characters += len(content.strip())
                total_text_runs += 1

                t_style = tr.get("textStyle", {})
                font_fam = t_style.get("weightedFontFamily", {}).get("fontFamily")
                # Check font family (excluding structural terminal paragraph)
                is_terminal_elem = (elem == elements[-1] and content == "\n")
                if is_terminal_elem:
                    pass
                elif font_fam != "Times New Roman":
                    non_tnr_runs.append({
                        "content": repr(content),
                        "fontFamily": font_fam,
                        "style": t_style
                    })

                para_runs.append({
                    "content": content,
                    "style": t_style,
                    "startIndex": p_elem.get("startIndex"),
                    "endIndex": p_elem.get("endIndex")
                })

        full_text_list.append(para_text)

        # Categorize paragraph
        if total_paragraphs == 1:
            title_banner = {"text": para_text, "p_style": p_style, "runs": para_runs}
        elif total_paragraphs == 2:
            subtitle_banner = {"text": para_text, "p_style": p_style, "runs": para_runs}

        if named_style == "HEADING_1":
            heading1_paragraphs.append({"text": para_text.strip(), "p_style": p_style, "runs": para_runs})
        elif named_style == "HEADING_2":
            heading2_paragraphs.append({"text": para_text.strip(), "p_style": p_style, "runs": para_runs})

        if para_text.startswith("Vai trò: ") or para_text.startswith("Trọng tâm giám định: "):
            info_lines.append({"text": para_text.strip(), "p_style": p_style, "runs": para_runs})

        if para_text.startswith("·"):
            bullet_paragraphs.append({"text": para_text.strip(), "p_style": p_style, "runs": para_runs})

    full_document_text = "".join(full_text_list)

    # -------------------------------------------------------------
    # Gate 3: Character Quota (23,000–32,000)
    # -------------------------------------------------------------
    print("\n--- [Gate 3: Character Quota Verification] ---")
    gate3_pass = 23000 <= total_characters <= 32000
    results["gates"]["gate3_character_quota"] = {
        "status": "PASS" if gate3_pass else "FAIL",
        "total_characters": total_characters,
        "non_whitespace_characters": non_ws_characters,
        "min_quota": 23000,
        "max_quota": 32000,
        "within_bounds": gate3_pass
    }
    print(f"Total Character Count: {total_characters}")
    print(f"Non-whitespace Character Count: {non_ws_characters}")
    print(f"Allowed Bounds: [23,000, 32,000] -> Gate 3: {results['gates']['gate3_character_quota']['status']}")

    # -------------------------------------------------------------
    # Gate 4: Typography / Universal Times New Roman
    # -------------------------------------------------------------
    print("\n--- [Gate 4: Universal Times New Roman Font] ---")
    # All text runs must have Times New Roman
    gate4_pass = len(non_tnr_runs) == 0
    results["gates"]["gate4_font_family"] = {
        "status": "PASS" if gate4_pass else "FAIL",
        "total_text_runs": total_text_runs,
        "non_tnr_runs_count": len(non_tnr_runs),
        "non_tnr_samples": non_tnr_runs[:5]
    }
    print(f"Total Text Runs Audited: {total_text_runs}")
    print(f"Non-TNR Text Runs Found: {len(non_tnr_runs)}")
    if non_tnr_runs:
        for r in non_tnr_runs[:5]:
            print(f"  Violation: {r}")
    print(f"-> Gate 4: {results['gates']['gate4_font_family']['status']}")

    # -------------------------------------------------------------
    # Gate 5: Color Conformance & Title Banner
    # -------------------------------------------------------------
    print("\n--- [Gate 5: Color Palette & Title Banner] ---")
    # Title banner check
    tb_pass = False
    tb_details = {}
    if title_banner:
        tb_text_pass = "HỒ SƠ PHÂN TÍCH VỤ ÁN & KỊCH BẢN TRUE CRIME" in title_banner["text"]
        tb_align = title_banner["p_style"].get("alignment") == "CENTER"
        tb_space_above = title_banner["p_style"].get("spaceAbove", {}).get("magnitude") == 26
        tb_space_below = title_banner["p_style"].get("spaceBelow", {}).get("magnitude") == 15

        border_bottom = title_banner["p_style"].get("borderBottom", {})
        border_width = border_bottom.get("width", {}).get("magnitude") == 0.75
        border_dash = border_bottom.get("dashStyle") == "SOLID"
        border_rgb = extract_rgb(border_bottom)
        border_color_dist = color_distance(border_rgb, COLOR_BORDER_BLUE)
        border_color_pass = border_color_dist < 0.05

        first_run = title_banner["runs"][0] if title_banner["runs"] else {}
        fr_style = first_run.get("style", {})
        tb_font_size = fr_style.get("fontSize", {}).get("magnitude") == 18
        tb_bold = fr_style.get("bold") is True
        tb_rgb = extract_rgb(fr_style.get("foregroundColor", {}))
        tb_color_dist = color_distance(tb_rgb, COLOR_RED)
        tb_color_pass = tb_color_dist < 0.05

        tb_pass = (
            tb_text_pass and tb_align and tb_space_above and tb_space_below and
            border_width and border_dash and border_color_pass and
            tb_font_size and tb_bold and tb_color_pass
        )
        tb_details = {
            "text_pass": tb_text_pass,
            "align_center": tb_align,
            "border_width_0_75": border_width,
            "border_dash_solid": border_dash,
            "border_color_dist": border_color_dist,
            "border_rgb": border_rgb,
            "font_size_18": tb_font_size,
            "bold": tb_bold,
            "title_rgb": tb_rgb,
            "title_color_dist": tb_color_dist,
            "title_banner_pass": tb_pass
        }
        print(f"Title Banner: text_pass={tb_text_pass}, align={tb_align}, border_width={border_width}, border_color_dist={border_color_dist:.4f}, title_color_dist={tb_color_dist:.4f}")

    # Heading 1 checks (#003366, bold 14pt)
    h1_passes = 0
    for h1 in heading1_paragraphs:
        r = h1["runs"][0] if h1["runs"] else {}
        s = r.get("style", {})
        bold = s.get("bold") is True
        fs = s.get("fontSize", {}).get("magnitude") == 14
        rgb = extract_rgb(s.get("foregroundColor", {}))
        dist = color_distance(rgb, COLOR_NAVY)
        if bold and fs and dist < 0.05:
            h1_passes += 1
    h1_all_pass = (h1_passes == len(heading1_paragraphs) == 3)
    print(f"Heading 1: {h1_passes}/3 compliant with #003366, 14pt bold")

    # Heading 2 checks (#8B0000, bold 13.5pt)
    h2_passes = 0
    for h2 in heading2_paragraphs:
        r = h2["runs"][0] if h2["runs"] else {}
        s = r.get("style", {})
        bold = s.get("bold") is True
        fs = s.get("fontSize", {}).get("magnitude") == 13.5
        rgb = extract_rgb(s.get("foregroundColor", {}))
        dist = color_distance(rgb, COLOR_RED)
        if bold and fs and dist < 0.05:
            h2_passes += 1
    h2_all_pass = (h2_passes == len(heading2_paragraphs) and len(heading2_paragraphs) >= 15)
    print(f"Heading 2: {h2_passes}/{len(heading2_paragraphs)} compliant with #8B0000, 13.5pt bold")

    gate5_pass = tb_pass and h1_all_pass and h2_all_pass
    results["gates"]["gate5_color_and_headings"] = {
        "status": "PASS" if gate5_pass else "FAIL",
        "title_banner": tb_details,
        "h1_count": len(heading1_paragraphs),
        "h1_compliant": h1_passes,
        "h2_count": len(heading2_paragraphs),
        "h2_compliant": h2_passes
    }
    print(f"-> Gate 5: {results['gates']['gate5_color_and_headings']['status']}")

    # -------------------------------------------------------------
    # Gate 6: Bullet Paragraphs & Indents (18pt)
    # -------------------------------------------------------------
    print("\n--- [Gate 6: Bullet Paragraphs & 18pt Indents] ---")
    bullet_indent_passes = 0
    bullet_runs_passes = 0
    total_bullets = len(bullet_paragraphs)

    for bp in bullet_paragraphs:
        ps = bp["p_style"]
        ind_start = ps.get("indentStart", {}).get("magnitude", 0.0)
        ind_first = ps.get("indentFirstLine", {}).get("magnitude", 0.0)
        indent_ok = (abs(ind_start - 18.0) < 0.01 and abs(ind_first - 18.0) < 0.01)
        if indent_ok:
            bullet_indent_passes += 1

        runs = bp["runs"]
        # run 0: dot 12pt, run 1: space 7pt, run 2: body 12pt
        if len(runs) >= 3:
            dot_ok = (runs[0]["content"] == "·" and runs[0]["style"].get("fontSize", {}).get("magnitude") == 12)
            sp_ok = (runs[1]["content"] == " " and runs[1]["style"].get("fontSize", {}).get("magnitude") == 7)
            body_ok = (runs[2]["style"].get("fontSize", {}).get("magnitude") == 12)
            if dot_ok and sp_ok and body_ok:
                bullet_runs_passes += 1

    gate6_pass = (total_bullets >= 50 and bullet_indent_passes == total_bullets and bullet_runs_passes == total_bullets)
    results["gates"]["gate6_bullets_and_indents"] = {
        "status": "PASS" if gate6_pass else "FAIL",
        "total_bullets": total_bullets,
        "indent_18pt_passes": bullet_indent_passes,
        "simulated_structure_passes": bullet_runs_passes
    }
    print(f"Total Bullet Paragraphs: {total_bullets}")
    print(f"18pt Indents: {bullet_indent_passes}/{total_bullets}")
    print(f"Simulated Bullet Structure (12pt dot + 7pt space + 12pt body): {bullet_runs_passes}/{total_bullets}")
    print(f"-> Gate 6: {results['gates']['gate6_bullets_and_indents']['status']}")

    # -------------------------------------------------------------
    # Gate 7: Info Lines (Vai trò: & Trọng tâm giám định:)
    # -------------------------------------------------------------
    print("\n--- [Gate 7: Info Lines Bold-Italic Formatting] ---")
    info_line_passes = 0
    for il in info_lines:
        runs = il["runs"]
        if len(runs) >= 2:
            lbl_run = runs[0]
            body_run = runs[1]
            lbl_bold = lbl_run["style"].get("bold") is True
            lbl_not_italic = (lbl_run["style"].get("italic") in (None, False))
            body_italic = body_run["style"].get("italic") is True
            if lbl_bold and lbl_not_italic and body_italic:
                info_line_passes += 1

    gate7_pass = (len(info_lines) >= 11 and info_line_passes == len(info_lines))
    results["gates"]["gate7_info_lines"] = {
        "status": "PASS" if gate7_pass else "FAIL",
        "total_info_lines": len(info_lines),
        "compliant_info_lines": info_line_passes
    }
    print(f"Total Info Lines: {len(info_lines)}")
    print(f"Compliant Info Lines (Bold label + Italic body): {info_line_passes}/{len(info_lines)}")
    print(f"-> Gate 7: {results['gates']['gate7_info_lines']['status']}")

    # -------------------------------------------------------------
    # Gate 8: Authentic Legal Facts & Zero Placeholders
    # -------------------------------------------------------------
    print("\n--- [Gate 8: Content Authenticity & Placeholder Veto] ---")
    required_keywords = [
        "Mary Ann Clibbery",
        "George Hansen",
        "Al Zullo Remodeling",
        "Loves Park",
        "Winnebago County",
        "sông Rock",
        "Sandra Polcyn",
        "Dr. Mark Peters",
        "People v. Hansen",
        "2011 IL App (2d) 081226-U"
    ]
    missing_keywords = [kw for kw in required_keywords if kw not in full_document_text]

    forbidden_tokens = [
        "TODO", "TBD", "[placeholder]", "lorem ipsum", "xxx", "Lorem Ipsum", "PLACEHOLDER"
    ]
    found_forbidden = [tok for tok in forbidden_tokens if tok in full_document_text]

    part1_present = "PHẦN 1: PHÂN TÍCH CÁC NHÂN VẬT TRONG VIDEO" in full_document_text
    part2_present = "PHẦN 2: TÓM TẮT DIỄN BIẾN VỤ ÁN THEO TRÌNH TỰ THỜI GIAN" in full_document_text
    part3_present = "PHẦN 3: PHÂN TÍCH CHUYÊN SÂU KỸ THUẬT & BẰNG CHỨNG PHÁP Y THEN CHỐT" in full_document_text
    all_parts_present = part1_present and part2_present and part3_present

    gate8_pass = (len(missing_keywords) == 0 and len(found_forbidden) == 0 and all_parts_present)
    results["gates"]["gate8_content_authenticity"] = {
        "status": "PASS" if gate8_pass else "FAIL",
        "missing_keywords": missing_keywords,
        "found_forbidden": found_forbidden,
        "all_parts_present": all_parts_present,
        "part1_present": part1_present,
        "part2_present": part2_present,
        "part3_present": part3_present
    }
    print(f"Required Keywords Missing: {missing_keywords} (0 expected)")
    print(f"Forbidden Placeholders Found: {found_forbidden} (0 expected)")
    print(f"All 3 Parts Present: {all_parts_present}")
    print(f"-> Gate 8: {results['gates']['gate8_content_authenticity']['status']}")

    # -------------------------------------------------------------
    # Overall Verdict
    # -------------------------------------------------------------
    all_gates = [
        gate1_pass, gate2_pass, gate3_pass, gate4_pass,
        gate5_pass, gate6_pass, gate7_pass, gate8_pass
    ]
    results["overall_status"] = "APPROVE" if all(all_gates) else "FAIL"
    print(f"\n=======================================================")
    print(f"FINAL AUDIT VERDICT: {results['overall_status']}")
    print(f"=======================================================")

    return results


if __name__ == "__main__":
    res = audit_document()
    with open("live_s13e01_audit_result.json", "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2, ensure_ascii=False)
    print("\nDetailed results saved to live_s13e01_audit_result.json")
    if res["overall_status"] != "APPROVE":
        sys.exit(1)
    else:
        sys.exit(0)
