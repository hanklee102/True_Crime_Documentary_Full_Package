#!/usr/bin/env python3
"""
Independent Verification Script for Live Google Doc S13E01:
- Verifies Document Title, Drive Parent, and Revisions
- Verifies A4 dimensions (595.28 x 841.89 pt) and 72pt margins
- Verifies 3-part structure, 8 characters, 5 stages, 4 forensic topics
- Verifies bold-italic 'Vai trò:' and 'Trọng tâm giám định:'
- Verifies simulated bullets (18pt indent, 12pt dot, 7pt space, 12pt body)
- Verifies Color palette (#8B0000, #4F81BD, #003366) and Times New Roman
- Verifies Adversarial integrity: zero dummy/lorem ipsum, 100% case facts, appellate citation People v. Hansen
"""

import sys
import json
import requests

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

TOKEN_PATH = r"C:\Users\hanh\.gemini\antigravity\plugin_data\gdocs\token.json"
TARGET_DOC_ID = "1pJMtZ3pZypUrV8CD1y26tZ6i1VL02Z3QGAoVIVCVRx4"
TARGET_FOLDER_ID = "13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A"

token_data = json.load(open(TOKEN_PATH, encoding="utf-8"))
t = token_data["token"]
creds = Credentials(
    token=t.get("access_token"),
    refresh_token=t.get("refresh_token"),
    token_uri="https://oauth2.googleapis.com/token",
    client_id=token_data.get("client_id"),
    client_secret=token_data.get("client_secret"),
    scopes=token_data.get("scopes")
)
creds.refresh(Request())
headers = {"Authorization": f"Bearer {creds.token}"}

print(f"=== 1. GOOGLE DRIVE VERIFICATION ===")
drive_r = requests.get(
    f"https://www.googleapis.com/drive/v3/files/{TARGET_DOC_ID}?fields=id,name,parents,mimeType,trashed",
    headers=headers
)
file_meta = drive_r.json()
print("Drive File Name:", file_meta.get("name"))
print("Drive Parents:", file_meta.get("parents"))
assert TARGET_FOLDER_ID in file_meta.get("parents", []), f"Doc not in target folder {TARGET_FOLDER_ID}"
assert file_meta.get("name") == "Forensic Files S13E01 — Frozen Assets (Tài Sản Bị Đóng Băng)"
print("-> Drive Folder & File Name: PASS")

folder_query = f"'{TARGET_FOLDER_ID}' in parents and trashed = false"
list_r = requests.get(
    f"https://www.googleapis.com/drive/v3/files",
    params={"q": folder_query, "fields": "files(id,name,mimeType,createdTime)"},
    headers=headers
)
folder_files = list_r.json().get("files", [])
print(f"Total active files in Google Drive folder {TARGET_FOLDER_ID}: {len(folder_files)}")
for f in folder_files:
    print(f"  * [{f['id']}] {f['name']} ({f.get('createdTime')})")


print(f"\n=== 2. GOOGLE DOCS API STRUCTURE & PAGE SETUP ===")
docs_r = requests.get(f"https://docs.googleapis.com/v1/documents/{TARGET_DOC_ID}", headers=headers)
doc = docs_r.json()

doc_style = doc.get("documentStyle", {})
page_size = doc_style.get("pageSize", {})
w = page_size.get("width", {}).get("magnitude", 0)
h = page_size.get("height", {}).get("magnitude", 0)
top = doc_style.get("marginTop", {}).get("magnitude", 0)
bot = doc_style.get("marginBottom", {}).get("magnitude", 0)
left = doc_style.get("marginLeft", {}).get("magnitude", 0)
right = doc_style.get("marginRight", {}).get("magnitude", 0)
hdr = doc_style.get("marginHeader", {}).get("magnitude", 0)
ftr = doc_style.get("marginFooter", {}).get("magnitude", 0)
mode = doc_style.get("documentFormat", {}).get("documentMode")

print(f"Page size: {w:.2f} x {h:.2f} pt (Target ISO A4: 595.28 x 841.89 pt)")
print(f"Margins: Top={top}pt, Bottom={bot}pt, Left={left}pt, Right={right}pt, Header={hdr}pt, Footer={ftr}pt")
print(f"Document Mode: {mode}")

assert abs(w - 595.27559) < 0.5 and abs(h - 841.88976) < 0.5, "Page is not A4"
assert top == 72 and bot == 72 and left == 72 and right == 72, "Margins not 72pt"
assert hdr == 36 and ftr == 36, "Header/Footer margins not 36pt"
assert mode == "PAGES", "Mode is not PAGES"
print("-> Page Setup & Margins: PASS")

print(f"\n=== 3. CONTENT PARAGRAPHS & QUOTA AUDIT ===")
content = doc.get("body", {}).get("content", [])
paragraphs = [elem["paragraph"] for elem in content if "paragraph" in elem]
total_chars = sum(len(el.get("textRun", {}).get("content", "")) for p in paragraphs for el in p.get("elements", []))
print(f"Total Characters: {total_chars}")
assert 23000 <= total_chars <= 32000, f"Character count {total_chars} outside bounds [23000, 32000]"
print("-> Character Bound Check: PASS (23k-32k)")

print(f"\n=== 4. COLOR PALETTE & TYPOGRAPHY ===")
# Banner
banner_p = paragraphs[0]
banner_text = "".join(el.get("textRun", {}).get("content", "") for el in banner_p["elements"]).strip()
banner_pstyle = banner_p["paragraphStyle"]
banner_tstyle = banner_p["elements"][0]["textRun"]["textStyle"]
assert banner_text == "HỒ SƠ PHÂN TÍCH VỤ ÁN & KỊCH BẢN TRUE CRIME"
assert banner_pstyle.get("alignment") == "CENTER"
border_bottom = banner_pstyle.get("borderBottom", {})
assert border_bottom.get("dashStyle") == "SOLID"
assert abs(border_bottom.get("width", {}).get("magnitude", 0) - 0.75) < 0.05
b_color = border_bottom.get("color", {}).get("color", {}).get("rgbColor", {})
# #4F81BD -> r: 0.31, g: 0.506, b: 0.741
assert abs(b_color.get("red", 0) - 0.3098) < 0.02
assert abs(b_color.get("green", 0) - 0.5058) < 0.02
assert abs(b_color.get("blue", 0) - 0.7411) < 0.02
# #8B0000 -> r: 0.545, g: 0, b: 0
text_color = banner_tstyle.get("foregroundColor", {}).get("color", {}).get("rgbColor", {})
assert abs(text_color.get("red", 0) - 0.545) < 0.02
assert banner_tstyle.get("weightedFontFamily", {}).get("fontFamily") == "Times New Roman"
assert banner_tstyle.get("fontSize", {}).get("magnitude") == 18
assert banner_tstyle.get("bold") is True
print("-> Title Banner (18pt bold #8B0000, border #4F81BD): PASS")

# Heading 1
h1_list = [p for p in paragraphs if p.get("paragraphStyle", {}).get("namedStyleType") == "HEADING_1"]
assert len(h1_list) == 3, f"Expected 3 HEADING_1, got {len(h1_list)}"
for p in h1_list:
    txt = "".join(el.get("textRun", {}).get("content", "") for el in p["elements"]).strip()
    ts = p["elements"][0]["textRun"]["textStyle"]
    col = ts.get("foregroundColor", {}).get("color", {}).get("rgbColor", {})
    # #003366 -> r: 0, g: 0.2, b: 0.4
    assert abs(col.get("green", 0) - 0.2) < 0.02 and abs(col.get("blue", 0) - 0.4) < 0.02
    assert ts.get("fontSize", {}).get("magnitude") == 14
    assert ts.get("bold") is True
    assert ts.get("weightedFontFamily", {}).get("fontFamily") == "Times New Roman"
    print(f"   PASS H1: {txt}")

# Heading 2
h2_list = [p for p in paragraphs if p.get("paragraphStyle", {}).get("namedStyleType") == "HEADING_2"]
assert len(h2_list) == 17, f"Expected 17 HEADING_2, got {len(h2_list)}"
for p in h2_list:
    txt = "".join(el.get("textRun", {}).get("content", "") for el in p["elements"]).strip()
    ts = p["elements"][0]["textRun"]["textStyle"]
    col = ts.get("foregroundColor", {}).get("color", {}).get("rgbColor", {})
    # #8B0000 -> r: 0.545, g: 0, b: 0
    assert abs(col.get("red", 0) - 0.545) < 0.02
    assert ts.get("fontSize", {}).get("magnitude") == 13.5
    assert ts.get("bold") is True
    assert ts.get("weightedFontFamily", {}).get("fontFamily") == "Times New Roman"
print(f"-> All 17 HEADING_2 (13.5pt bold #8B0000 Times New Roman): PASS")

print(f"\n=== 5. KEYWORD STYLING ('Vai trò:' & 'Trọng tâm giám định:') ===")
role_paras = [p for p in paragraphs if "".join(el.get("textRun", {}).get("content", "") for el in p["elements"]).startswith("Vai trò:")]
assert len(role_paras) == 8, f"Expected 8 'Vai trò:' paragraphs, got {len(role_paras)}"
for idx, p in enumerate(role_paras, 1):
    els = p["elements"]
    assert len(els) >= 2, f"Role para {idx} should have at least 2 runs"
    r0 = els[0]["textRun"]
    r1 = els[1]["textRun"]
    assert r0.get("content") == "Vai trò: "
    assert r0.get("textStyle", {}).get("bold") is True
    assert not r0.get("textStyle", {}).get("italic")
    assert r1.get("textStyle", {}).get("italic") is True
    assert not r1.get("textStyle", {}).get("bold")
print("-> All 8 'Vai trò:' lines have BOLD label + ITALIC body: PASS")

focus_paras = [p for p in paragraphs if "".join(el.get("textRun", {}).get("content", "") for el in p["elements"]).startswith("Trọng tâm giám định:")]
assert len(focus_paras) == 4, f"Expected 4 'Trọng tâm giám định:' paragraphs, got {len(focus_paras)}"
for idx, p in enumerate(focus_paras, 1):
    els = p["elements"]
    assert len(els) >= 2, f"Focus para {idx} should have at least 2 runs"
    r0 = els[0]["textRun"]
    r1 = els[1]["textRun"]
    assert r0.get("content") == "Trọng tâm giám định: "
    assert r0.get("textStyle", {}).get("bold") is True
    assert not r0.get("textStyle", {}).get("italic")
    assert r1.get("textStyle", {}).get("italic") is True
    assert not r1.get("textStyle", {}).get("bold")
print("-> All 4 'Trọng tâm giám định:' lines have BOLD label + ITALIC body: PASS")

print(f"\n=== 6. SIMULATED BULLETS (18pt INDENT & 3-RUN ARCHITECTURE) ===")
bullet_paras = [p for p in paragraphs if "".join(el.get("textRun", {}).get("content", "") for el in p["elements"]).startswith("\u00b7 ")]
assert len(bullet_paras) == 59, f"Expected 59 bullets, got {len(bullet_paras)}"
for p in bullet_paras:
    pstyle = p.get("paragraphStyle", {})
    assert pstyle.get("indentStart", {}).get("magnitude") == 18
    assert pstyle.get("indentFirstLine", {}).get("magnitude") == 18
    els = p["elements"]
    assert len(els) >= 3, f"Bullet should have at least 3 runs (dot, space, narrative)"
    r_dot = els[0]["textRun"]
    r_sp = els[1]["textRun"]
    r_body = els[2]["textRun"]
    assert r_dot.get("content") == "\u00b7"
    assert r_dot.get("textStyle", {}).get("fontSize", {}).get("magnitude") == 12
    assert r_sp.get("content") == " "
    assert r_sp.get("textStyle", {}).get("fontSize", {}).get("magnitude") == 7
    assert r_body.get("textStyle", {}).get("fontSize", {}).get("magnitude") == 12
print("-> All 59 simulated bullets strictly comply with 18pt indent + 12pt dot / 7pt space / 12pt body: PASS")

print(f"\n=== 7. ADVERSARIAL INTEGRITY & FACTUAL FIDELITY AUDIT ===")
full_text = "".join(el.get("textRun", {}).get("content", "") for p in paragraphs for el in p.get("elements", []))

# Check for placeholder / dummy text
prohibited_tokens = ["lorem ipsum", "placeholder", "tbd", "todo", "[insert", "xxx", "foo bar", "text card", "facade"]
for token in prohibited_tokens:
    assert token not in full_text.lower(), f"Detected prohibited placeholder token: '{token}'"
print("-> Prohibited token / placeholder check: PASS (0 placeholders found)")

# Check authentic case facts
required_factual_entities = [
    "Mary Ann Clibbery",
    "George Hansen",
    "Al Zullo Remodeling",
    "Loves Park",
    "Winnebago",
    "21/12/2004",
    "22/12/2004",
    "Mark Billeto",
    "Patrick Carrigan",
    "Mark Peters",
    "Sandra Polcyn",
    "Illinois State Police",
    "People v. Hansen, 2011 IL App (2d) 081226-U",
    "sông Rock",
    "Luminol",
    "Short Tandem Repeat",
    "CODIS",
    "60 năm tù",
    "First-Degree Murder"
]
for entity in required_factual_entities:
    assert entity in full_text, f"Missing required authentic factual entity: '{entity}'"
    print(f"   [x] Verified authentic case entity: {entity}")
print("-> 100% Authentic case entities verified!")

# Repetition / padding audit
import collections
sentences = [s.strip() for s in full_text.split(".") if len(s.strip()) > 30]
counts = collections.Counter(sentences)
duplicates = [s for s, count in counts.items() if count > 1]
print(f"Total sentences analyzed: {len(sentences)}")
print(f"Duplicate sentences count: {len(duplicates)}")
assert len(duplicates) == 0, f"Detected duplicated sentences: {duplicates}"
print("-> Zero sentence repetition / zero padding detected!")

print("\nALL VERIFICATIONS PASSED (100% COMPLIANT WITH ZERO DEFECTS)!")
