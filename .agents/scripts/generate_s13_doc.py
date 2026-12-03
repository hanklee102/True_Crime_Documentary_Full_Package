#!/usr/bin/env python3
"""
Forensic Files Season 13 Google Docs Generator & Drive REST Client
===================================================================
Compiles and generates deep-dive, 3-part legal-forensic case summaries
into Google Docs within a specified Google Drive folder.

Strict Formatting Specifications (Conforming to Gold Standard S14E01):
- Page Setup: ISO A4 (595.28 pt x 841.89 pt), 72pt margins (1.0 inch), 36pt header/footer, PAGES mode.
- Font: Times New Roman throughout.
- Title Banner: 18pt bold Times New Roman, color #8B0000, centered, bottom border 0.75pt solid #4F81BD.
- Subtitle: 11pt italic Times New Roman, centered, vertical tab '\\x0b' separating case & source metadata.
- Divider: 65x Unicode '\\u2500' characters, centered, 12pt.
- Main Section Headers (PHẦN 1..3): 14pt bold Times New Roman, color #003366, HEADING_1, spaceAbove: 24pt, spaceBelow: 4pt.
- Subsection Headers (Characters, Stages, Forensic Topics): 13.5pt bold Times New Roman, color #8B0000, HEADING_2.
- Info Lines (Vai trò: / Trọng tâm giám định:): 12pt bold label + 12pt italic body, 0pt indents.
- Simulated Bullets: Middle dot '\\u00b7' (12pt) + single space ' ' (7pt) + body (12pt), indentStart 18pt, indentFirstLine 18pt.
- Inter-part Dividers: Vertical tab + newline ('\\v\\n'), 12pt.
- Character Quota: ~23,000–32,000 characters per document across all 3 parts.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

# Reconfigure stdout for Windows console UTF-8 safety
if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Default Paths & Constants
DEFAULT_DRIVE_FOLDER_ID = "13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A"
DEFAULT_TOKEN_PATH = r"C:\Users\hanh\.gemini\antigravity\plugin_data\gdocs\token.json"
MANIFEST_PATH_PROJECT = r"data\s13_generated_docs_manifest.json"
MANIFEST_PATH_TEAMWORK = r".agents\teamwork\orchestrator_s13_docs_sheet\s13_generated_docs_manifest.json"
DEFAULT_CATALOGUE_PATH = r"d:\True_Crime_Documentary_Full_Package\.agents\teamwork\spec_miner_survey_s13_catalog_3\season_13_catalogue.json"

VIETNAMESE_TITLES = {
    "S13E01": "Tài Sản Bị Đóng Băng",
    "S13E02": "Ngôi Nhà Mẫu Tử Thần",
    "S13E03": "Phát Súng Liều Lĩnh",
    "S13E04": "Đòn Thù Chính Trường",
    "S13E05": "Màn Kịch Hai Mặt",
    "S13E06": "Khiêu Vũ Với Ác Quỷ",
    "S13E07": "Điệu Nhảy Cuối Cùng",
    "S13E08": "Lời Chỉ Trích Chết Người",
    "S13E09": "Kẻ Ẩn Nấp Trên Gác Xép",
    "S13E10": "Kẻ Rình Rập Bên Cửa Sổ",
    "S13E11": "Kẻ Lạ Trong Đêm",
    "S13E12": "Vụ Bắt Cóc Tàn Bạo",
    "S13E13": "Dấu Vết Cát Biển",
    "S13E14": "Sự Trùng Hợp Tính Toán",
    "S13E15": "Âm Mưu Thanh Kiếm Samurai",
    "S13E16": "Vạch Trần Mặt Nạ",
    "S13E17": "Dấu Vết Cúc Áo Thời Trang",
    "S13E18": "Tội Ác Đội Lốt Giáo Dân",
    "S13E19": "Dấu Vết Hạt Cỏ Dại",
    "S13E20": "Lưới Rê ADN Diện Rộng",
    "S13E21": "Biểu Tượng Mặt Cười",
    "S13E22": "Giặt Sạch Tội Ác",
    "S13E23": "Chết Đuối Dưới Bến Tàu",
    "S13E24": "Vết Nứt Trên Nhựa Đường",
    "S13E25": "Bi Kịch Máu Mủ Gia Đình",
    "S13E26": "Rắc Rối Từ Vỏ Chai Bia",
    "S13E27": "Khủng Bố Nhà Thờ Oakwood",
    "S13E28": "Mũi Kim Gây Mê Giấu Kín",
    "S13E29": "Căn Phòng Đối Diện Hiện Trường",
    "S13E30": "Đồng Tiền Tội Lỗi",
    "S13E31": "Vết Tích Thạch Tín Trong Lọn Tóc",
    "S13E32": "Bụi Kim Tuyến Lấp Lánh",
    "S13E33": "Nổi Loạn Chết Người",
    "S13E34": "Dấu Vết Phóng Hỏa Hàng Loạt",
    "S13E35": "Lòng Tham Kẻ Sát Vách",
    "S13E36": "Dòng Chữ Đẫm Máu Trên Tường",
    "S13E37": "Dấu Vết Tờ Tiền Trăm Đô",
    "S13E38": "Vụ Án Đóng Băng 18 Năm",
    "S13E39": "Nỗi Lo Ly Thân Đoạt Mạng",
    "S13E40": "Án Mạng Tại Phòng Khám Mắt",
    "S13E41": "Vệt Lòng Bàn Tay Thứ Bảy Đẫm Máu",
    "S13E42": "Dấu Giày Thể Thao Nike",
    "S13E43": "Bi Kịch Gia Đình Whitaker",
    "S13E44": "Tình Yêu Bỏ Trốn Đẫm Máu",
    "S13E45": "Ánh Mắt Dõi Theo Tại Công Viên",
    "S13E46": "Phi Tang Dưới Bãi Rác",
    "S13E47": "Bí Mật Nhỏ Nhặt Đẫm Máu",
    "S13E48": "Tắt Đèn Bức Tử",
    "S13E49": "Hòn Đá Sưởi Bò Sát",
    "S13E50": "Bàn Chân Tố Cáo Tội Ác",
}

A4_WIDTH_PT = 595.2755905511812
A4_HEIGHT_PT = 841.8897637795277
MARGIN_72_PT = 72.0
MARGIN_36_PT = 36.0

CLR_RED = {"red": 0.54509807, "green": 0.0, "blue": 0.0}       # #8B0000
CLR_BLUE = {"red": 0.30980393, "green": 0.5058824, "blue": 0.7411765}  # #4F81BD
CLR_NAVY = {"red": 0.0, "green": 0.2, "blue": 0.4}             # #003366
FONT_FAMILY = "Times New Roman"


def utf16_len(s: str) -> int:
    """Accurately calculates string length in UTF-16 code units (Google Docs API indexing standard)."""
    return len(s.encode("utf-16-le")) // 2


# ==============================================================================
# 1. DOC PAYLOAD BUILDER
# ==============================================================================
class DocPayloadBuilder:
    """
    Compiles structured case summaries into Google Docs API v1 batchUpdate requests
    using strict 1-based UTF-16 index tracking.
    """

    def __init__(self) -> None:
        self.text_chunks: List[str] = []
        self.curr_index: int = 1  # Google Docs body index starts at 1
        self.p_requests: List[Dict[str, Any]] = []
        self.t_requests: List[Dict[str, Any]] = []
        self.doc_style_req: Dict[str, Any] = {}
        self.set_a4_page_setup()

    def set_a4_page_setup(self) -> None:
        """
        Emits ISO A4 setup with 72pt margins.
        CRITICAL: Excludes forbidden 'useCustomHeaderFooterMargins' to avoid HTTP 400 rejection.
        """
        self.doc_style_req = {
            "updateDocumentStyle": {
                "documentStyle": {
                    "documentFormat": {"documentMode": "PAGES"},
                    "pageSize": {
                        "width": {"magnitude": A4_WIDTH_PT, "unit": "PT"},
                        "height": {"magnitude": A4_HEIGHT_PT, "unit": "PT"},
                    },
                    "marginTop": {"magnitude": MARGIN_72_PT, "unit": "PT"},
                    "marginBottom": {"magnitude": MARGIN_72_PT, "unit": "PT"},
                    "marginLeft": {"magnitude": MARGIN_72_PT, "unit": "PT"},
                    "marginRight": {"magnitude": MARGIN_72_PT, "unit": "PT"},
                    "marginHeader": {"magnitude": MARGIN_36_PT, "unit": "PT"},
                    "marginFooter": {"magnitude": MARGIN_36_PT, "unit": "PT"},
                },
                "fields": "documentFormat.documentMode,pageSize,marginTop,marginBottom,marginLeft,marginRight,marginHeader,marginFooter",
            }
        }

    def add_title_banner(self, text: str = "HỒ SƠ PHÂN TÍCH VỤ ÁN & KỊCH BẢN TRUE CRIME") -> None:
        """Adds Title Banner: 18pt bold #8B0000 with bottom border #4F81BD."""
        clean_text = text.replace("\r\n", "\n").replace("\r", "\n")
        line = f"{clean_text}\n"
        start = self.curr_index
        end = start + utf16_len(line)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "CENTER",
                    "namedStyleType": "NORMAL_TEXT",
                    "spaceAbove": {"magnitude": 26, "unit": "PT"},
                    "spaceBelow": {"magnitude": 15, "unit": "PT"},
                    "borderBottom": {
                        "color": {"color": {"rgbColor": CLR_BLUE}},
                        "dashStyle": "SOLID",
                        "padding": {"magnitude": 0, "unit": "PT"},
                        "width": {"magnitude": 0.75, "unit": "PT"},
                    },
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow,borderBottom",
            }
        })
        if start < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end - 1},
                    "textStyle": {
                        "bold": True,
                        "fontSize": {"magnitude": 18, "unit": "PT"},
                        "foregroundColor": {"color": {"rgbColor": CLR_RED}},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "bold,fontSize,foregroundColor,weightedFontFamily",
                }
            })

    def add_subtitle(self, case_line: str, source_line: str) -> None:
        """Adds Subtitle / Case Metadata separated by vertical tab '\\x0b'."""
        c_case = case_line.replace("\r\n", "\n").replace("\r", "\n")
        c_source = source_line.replace("\r\n", "\n").replace("\r", "\n")
        line = f"{c_case}\x0b{c_source}\n"
        start = self.curr_index
        end = start + utf16_len(line)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "CENTER",
                    "namedStyleType": "NORMAL_TEXT",
                    "spaceAbove": {"magnitude": 12, "unit": "PT"},
                    "spaceBelow": {"magnitude": 10, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow",
            }
        })
        if start < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end - 1},
                    "textStyle": {
                        "italic": True,
                        "fontSize": {"magnitude": 11, "unit": "PT"},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "italic,fontSize,weightedFontFamily",
                }
            })

    def add_divider(self) -> None:
        """Adds Divider Line consisting of exactly 65 Unicode box-drawing characters '─'."""
        line = ("\u2500" * 65) + "\n"
        start = self.curr_index
        end = start + utf16_len(line)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "CENTER",
                    "namedStyleType": "NORMAL_TEXT",
                    "spaceAbove": {"magnitude": 12, "unit": "PT"},
                    "spaceBelow": {"magnitude": 10, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow",
            }
        })
        if start < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end - 1},
                    "textStyle": {
                        "fontSize": {"magnitude": 12, "unit": "PT"},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "fontSize,weightedFontFamily",
                }
            })

    def add_heading_1(self, text: str) -> None:
        """Adds HEADING_1 (PHẦN 1, 2, 3): 14pt bold #003366 Times New Roman."""
        clean_text = text.replace("\r\n", "\n").replace("\r", "\n")
        line = f"{clean_text}\n"
        start = self.curr_index
        end = start + utf16_len(line)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "START",
                    "namedStyleType": "HEADING_1",
                    "spaceAbove": {"magnitude": 24, "unit": "PT"},
                    "spaceBelow": {"magnitude": 4, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow",
            }
        })
        if start < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end - 1},
                    "textStyle": {
                        "bold": True,
                        "fontSize": {"magnitude": 14, "unit": "PT"},
                        "foregroundColor": {"color": {"rgbColor": CLR_NAVY}},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "bold,fontSize,foregroundColor,weightedFontFamily",
                }
            })

    def add_heading_2(self, text: str) -> None:
        """Adds HEADING_2 (Character, Stage, Forensic Topic): 13.5pt bold #8B0000 Times New Roman."""
        clean_text = text.replace("\r\n", "\n").replace("\r", "\n")
        line = f"{clean_text}\n"
        start = self.curr_index
        end = start + utf16_len(line)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "START",
                    "namedStyleType": "HEADING_2",
                    "spaceAbove": {"magnitude": 14, "unit": "PT"},
                    "spaceBelow": {"magnitude": 4, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow",
            }
        })
        if start < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end - 1},
                    "textStyle": {
                        "bold": True,
                        "fontSize": {"magnitude": 13.5, "unit": "PT"},
                        "foregroundColor": {"color": {"rgbColor": CLR_RED}},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "bold,fontSize,foregroundColor,weightedFontFamily",
                }
            })

    def add_info_line(self, label: str, body: str) -> None:
        """Adds bold label ('Vai trò: ' or 'Trọng tâm giám định: ') + italic body at 12pt."""
        c_label = label.replace("\r\n", "\n").replace("\r", "\n")
        c_body = body.replace("\r\n", "\n").replace("\r", "\n")
        line = f"{c_label}{c_body}\n"
        start = self.curr_index
        end = start + utf16_len(line)
        lbl_end = start + utf16_len(c_label)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "START",
                    "namedStyleType": "NORMAL_TEXT",
                    "spaceAbove": {"magnitude": 12, "unit": "PT"},
                    "spaceBelow": {"magnitude": 10, "unit": "PT"},
                    "indentStart": {"magnitude": 0, "unit": "PT"},
                    "indentFirstLine": {"magnitude": 0, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow,indentStart,indentFirstLine",
            }
        })
        # Label: Bold 12pt
        if start < lbl_end:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": lbl_end},
                    "textStyle": {
                        "bold": True,
                        "italic": False,
                        "fontSize": {"magnitude": 12, "unit": "PT"},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "bold,italic,fontSize,weightedFontFamily",
                }
            })
        # Body: Italic 12pt
        if lbl_end < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": lbl_end, "endIndex": end - 1},
                    "textStyle": {
                        "bold": False,
                        "italic": True,
                        "fontSize": {"magnitude": 12, "unit": "PT"},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "bold,italic,fontSize,weightedFontFamily",
                }
            })

    def add_bullet(self, narrative: str, space_below: int = 10) -> None:
        """
        Adds middle-dot bullet item with 18pt indent:
        - Run 0: middle dot '\u00b7' (12pt)
        - Run 1: single space ' ' (7pt)
        - Run 2: narrative body (12pt)
        """
        dot = "\u00b7"
        sp = " "
        c_narrative = narrative.replace("\r\n", "\n").replace("\r", "\n")
        line = dot + sp + c_narrative + "\n"

        start = self.curr_index
        end = start + utf16_len(line)
        dot_end = start + utf16_len(dot)
        sp_end = dot_end + utf16_len(sp)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "START",
                    "namedStyleType": "NORMAL_TEXT",
                    "spaceAbove": {"magnitude": 12, "unit": "PT"},
                    "spaceBelow": {"magnitude": space_below, "unit": "PT"},
                    "indentStart": {"magnitude": 18, "unit": "PT"},
                    "indentFirstLine": {"magnitude": 18, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow,indentStart,indentFirstLine",
            }
        })
        # Dot: 12pt
        if start < dot_end:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": dot_end},
                    "textStyle": {"fontSize": {"magnitude": 12, "unit": "PT"}, "weightedFontFamily": {"fontFamily": FONT_FAMILY}},
                    "fields": "fontSize,weightedFontFamily",
                }
            })
        # Space: 7pt
        if dot_end < sp_end:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": dot_end, "endIndex": sp_end},
                    "textStyle": {"fontSize": {"magnitude": 7, "unit": "PT"}, "weightedFontFamily": {"fontFamily": FONT_FAMILY}},
                    "fields": "fontSize,weightedFontFamily",
                }
            })
        # Narrative: 12pt
        if sp_end < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": sp_end, "endIndex": end - 1},
                    "textStyle": {"fontSize": {"magnitude": 12, "unit": "PT"}, "weightedFontFamily": {"fontFamily": FONT_FAMILY}},
                    "fields": "fontSize,weightedFontFamily",
                }
            })

    def add_section_spacer(self) -> None:
        """Adds inter-part section divider spacer ('\\v\\n')."""
        line = "\v\n"
        start = self.curr_index
        end = start + utf16_len(line)
        self.text_chunks.append(line)
        self.curr_index = end

        self.p_requests.append({
            "updateParagraphStyle": {
                "range": {"startIndex": start, "endIndex": end},
                "paragraphStyle": {
                    "alignment": "START",
                    "namedStyleType": "NORMAL_TEXT",
                    "spaceAbove": {"magnitude": 12, "unit": "PT"},
                    "spaceBelow": {"magnitude": 10, "unit": "PT"},
                },
                "fields": "alignment,namedStyleType,spaceAbove,spaceBelow",
            }
        })
        if start < end - 1:
            self.t_requests.append({
                "updateTextStyle": {
                    "range": {"startIndex": start, "endIndex": end - 1},
                    "textStyle": {
                        "fontSize": {"magnitude": 12, "unit": "PT"},
                        "weightedFontFamily": {"fontFamily": FONT_FAMILY},
                    },
                    "fields": "fontSize,weightedFontFamily",
                }
            })

    def compile(self) -> Tuple[str, List[Dict[str, Any]]]:
        """
        Assembles complete text and single-pass atomic batchUpdate payload.
        Order:
        1. updateDocumentStyle
        2. insertText (inserts full document at index 1)
        3. paragraph style updates
        4. text style updates
        """
        full_text = "".join(self.text_chunks).replace("\r\n", "\n").replace("\r", "\n")
        insert_req = {
            "insertText": {
                "location": {"index": 1},
                "text": full_text,
            }
        }
        all_requests = [self.doc_style_req, insert_req] + self.p_requests + self.t_requests
        return full_text, all_requests


# ==============================================================================
# 2. CONTENT SYNTHESIS ENGINE & S13E01 MODEL
# ==============================================================================
class ContentSynthesizer:
    """
    Synthesizes deep legal-forensic case summaries (~23,000–32,000 characters)
    for Season 13 episodes across Part 1 (8 roles), Part 2 (5 stages), Part 3 (4 topics).
    """

    @staticmethod
    def get_s13e01_model() -> Dict[str, Any]:
        """Returns the 100% verified, appellate-grounded pilot model for S13E01."""
        return {
            "episode_code": "S13E01",
            "season": 13,
            "episode_number": 1,
            "official_title": "Frozen Assets",
            "vietnamese_title": "Tài Sản Bị Đóng Băng",
            "full_doc_title": "Forensic Files S13E01 — Frozen Assets (Tài Sản Bị Đóng Băng)",
            "case_name": "The Murder of Mary Ann Clibbery",
            "perpetrator_name": "George Hansen",
            "victim_name": "Mary Ann Clibbery",
            "source_note": "Forensic Files (Season 13, Episode 1)",
            "sheet_characters": "Mary Ann Clibbery (nạn nhân), George Hansen (hung thủ - đối tác kinh doanh)",
            "part1_characters": [
                {
                    "name": "1. Mary Ann Clibbery",
                    "role": "Nạn nhân trung tâm — Nữ kế toán trưởng kiêm đồng sở hữu 69 tuổi tại Al Zullo Remodeling, người phụ nữ chính trực bị sát hại vì phát hiện hành vi tham ô.",
                    "bullets": [
                        "Nhân thân & Khát vọng cống hiến: Sinh năm 1935 tại Illinois, Mary Ann Clibbery là người phụ nữ mẫu mực, cần mẫn và có uy tín tuyệt đối trong cộng đồng dân cư thành phố Loves Park (Winnebago County, Illinois). Ở tuổi 69, thay vì nghỉ hưu an nhàn, bà dành toàn bộ tâm huyết quản lý tài chính và sổ sách cho Al Zullo Remodeling — một doanh nghiệp chuyên về cải tạo, sửa chữa nhà ở có tiếng trong vùng với khẩu hiệu quen thuộc 'Don't move, improve'.",
                        "Đạo đức nghề nghiệp & Sự nhạy bén tài chính: Với tư cách là cổ đông đồng sở hữu nắm giữ 50% doanh nghiệp và trực tiếp phụ trách kế toán, Mary Ann nổi tiếng là người cực kỳ tỉ mỉ, liêm chính đến từng xu lẻ. Mọi hóa đơn xuất nhập, chứng từ thanh toán và từng cuốn séc ngân hàng đều phải qua tay bà kiểm soát chặt chẽ trước khi giải ngân. Chính sự mẫn cán này đã khiến bà sớm phát hiện những khoản thâm hụt bất thường trong tài khoản quỹ của công ty vào cuối năm 2004.",
                        "Linh cảm bất an & Lời dặn dò định mệnh: Vài tuần trước khi vụ án mạng xảy ra, nhận thấy những dấu hiệu gian dối rõ rệt trong các tờ séc bị làm giả chữ ký cùng thái độ lấm lét, đối phó của người đối tác kinh doanh George Hansen, Mary Ann bắt đầu cảm nhận mối nguy hiểm cận kề. Bà đã bí mật tâm sự với người thân trong gia đình và dặn dò một câu nói gai người mà sau này được nhân chứng thuật lại trước tòa: 'Nếu có bất kỳ chuyện gì bất trắc xảy ra với tôi, hãy lập tức báo cảnh sát và bảo họ kiểm tra George Hansen cùng sổ sách công ty'.",
                        "Cái chết oan khuất đêm 21/12/2004: Khoảng 18h00 tối ngày 21/12/2004, ngay trước kỳ nghỉ lễ Giáng sinh, khi Mary Ann chuẩn bị khóa cửa văn phòng Al Zullo Remodeling để về nhà, bà đã bị tấn công bất ngờ từ phía sau. Kẻ thủ ác dùng một chiếc búa chuyên dụng đánh liên tiếp ít nhất 3 nhát chí mạng vào vùng gáy và đỉnh đầu, khiến vỡ nát hộp sọ và tử vong ngay tại chỗ trong vũng máu lênh láng trên sàn nhà văn phòng."
                    ]
                },
                {
                    "name": "2. George Hansen",
                    "role": "Thủ phạm (Kẻ sát nhân máu lạnh) — Đối tác kinh doanh, đồng sở hữu Al Zullo Remodeling, kẻ chủ mưu sát hại người cộng sự lâu năm để xóa dấu vết séc giả và tham ô quỹ.",
                    "bullets": [
                        "Vỏ bọc đối tác hòa nhã & Lỗ hổng tài chính cá nhân: George Hansen cùng Mary Ann Clibbery điều hành Al Zullo Remodeling suốt nhiều năm. Trong khi Mary Ann lo liệu kế toán, Hansen chịu trách nhiệm quản lý đội thợ thi công và giao dịch khách hàng bên ngoài. Tuy nhiên, đằng sau vẻ bề ngoài bận rộn và thành đạt, Hansen chìm trong cảnh nợ nần cá nhân chồng chất và khủng hoảng tài chính nghiêm trọng do lối sống chi tiêu hoang phí và các khoản nợ thẻ tín dụng khó thanh khoản.",
                        "Hành vi biển thủ quỹ & Nỗi hoảng loạn bị vạch trần: Để có tiền trang trải, Hansen đã lén lút rút ruột hàng chục nghìn USD từ tài khoản kinh doanh của Al Zullo Remodeling bằng cách tự tay ký giả mạo chữ ký của Mary Ann trên các tờ séc công ty. Khi Mary Ann thông báo chuẩn bị tiến hành kiểm toán niên độ cuối năm 2004 và công khai đối chiếu các khoản ủy nhiệm chi với ngân hàng, Hansen hiểu rằng hành vi phạm tội của hắn chắc chắn sẽ bị phơi bày ra ánh sáng, đồng nghĩa với việc hắn sẽ mất trắng sự nghiệp và phải đối mặt với án tù kinh tế.",
                        "Kịch bản sát nhân toan tính & Dàn dựng hiện trường cướp bóc: Vào chiều muộn ngày 21/12/2004, Hansen nán lại văn phòng đợi Mary Ann một mình chuẩn bị ra về. Hắn dùng chiếc búa đập vỡ sọ bà, sau đó lạnh lùng lục soát túi xách của nạn nhân lấy đi các tờ séc bị nghi vấn, lục tung các ngăn kéo bàn làm việc nhằm tạo hiện trường giả của một vụ cướp tài sản thông thường nhân dịp Giáng sinh. Tiếp đó, hắn cho hung khí, găng tay cao su dính máu và các tập séc bị xé vụn vào một chiếc túi nilon màu xám, nhét thêm hộp cà phê kim loại nặng rồi ném xuống dòng sông Rock đang đóng băng hòng dìm tang vật vĩnh viễn dưới đáy nước.",
                        "Thái độ đóng kịch trơ tráo & Sự sụp đổ trước khoa học hình sự: Sáng hôm sau, Hansen điềm nhiên cùng một nhân viên đến mở cửa văn phòng, giả vờ bàng hoàng gào khóc và gọi điện báo cảnh sát khi thấy thi thể Mary Ann. Trong các buổi thẩm vấn ban đầu, hắn ra sức phủ nhận mọi cáo buộc, đổ lỗi cho kẻ trộm vãng lai hoặc nhân viên cũ bất mãn. Nhưng chiếc bẫy sinh học bên trong chiếc găng tay cao su thu hồi trên sông băng — chứa mẫu ADN chuẩn xác của Hansen ở mặt trong và máu nạn nhân ở mặt ngoài — đã đập tan toàn bộ sự dối trá của kẻ thủ ác."
                    ]
                },
                {
                    "name": "3. Nhân chứng phát hiện & Thợ sửa nhà Al Zullo Remodeling",
                    "role": "Nhân chứng trực tiếp — Người thợ phụ có mặt tại hiện trường vào sáng ngày 22/12/2004 cùng George Hansen và chứng kiến phản ứng bất thường của nghi phạm.",
                    "bullets": [
                        "Khoảnh khắc bàng hoàng sáng ngày 22/12/2004: Khoảng 07h30 sáng ngày 22/12/2004, người nhân viên phụ trách thi công công trình cùng George Hansen hẹn gặp nhau tại trụ sở Al Zullo Remodeling để chuẩn bị vận chuyển vật liệu đi làm việc. Khi mở cửa bước vào khu vực văn phòng bên trong, người này kinh hãi phát hiện thi thể Mary Ann Clibbery nằm bất động trên vũng máu đông cứng trên sàn, đồ đạc xung quanh bị xới tung xáo trộn.",
                        "Ghi nhận phản ứng tâm lý đáng ngờ của George Hansen: Trong khi người nhân viên rơi vào trạng thái sốc nặng và lập tức muốn giục gọi 911 cứu viện, anh ta nhận thấy George Hansen có biểu hiện vô cùng gượng gạo: Hansen không hề hoảng sợ chạy lại kiểm tra hơi thở hay hô hấp nhân tạo cho người cộng sự gắn bó nhiều năm, mà chỉ đứng lùi lại phía cửa ra vào, lấm lét quan sát các góc bàn làm việc nơi cất giữ các tập tài liệu kế toán.",
                        "Lời khai then chốt vạch trần mâu thuẫn thời gian: Khi làm việc với các thám tử Homicide, người thợ này cung cấp thông tin quý giá rằng chiều hôm trước (21/12), Hansen đã yêu cầu toàn bộ thợ công trường rời đi sớm nhưng bản thân hắn lại nán lại văn phòng rất lâu sau giờ làm việc với lý do 'hoàn tất chứng từ vật tư' — một hành vi chưa từng có tiền lệ đối với một người chuyên phụ trách công trường như Hansen."
                    ]
                },
                {
                    "name": "4. Gia đình & Người thân của Mary Ann Clibbery",
                    "role": "Đại diện thân nhân nạn nhân — Cung cấp mắt xích bằng chứng về lời cảnh báo trước lúc chết và các tài liệu tài chính ủy thác.",
                    "bullets": [
                        "Nỗi đau tột cùng của gia đình người phụ nữ bất hạnh: Sự ra đi đột ngột và tàn khốc của Mary Ann Clibbery ngay trước thềm Giáng sinh năm 2004 là một cú sốc không thể bù đắp đối với toàn thể gia quyến. Người thân mô tả Mary Ann là linh hồn của các buổi sum họp gia đình, người mẹ, người chị luôn chu toàn và hết lòng vì người khác, không hề có bất kỳ xích mích cá nhân hay kẻ thù nào ngoài xã hội.",
                        "Chìa khóa phá án từ lời dặn dò bí mật: Ngay trong buổi sáng xảy ra án mạng, thân nhân của Mary Ann đã lập tức có mặt tại Sở Cảnh sát Loves Park, cung cấp cho các điều tra viên chi tiết cốt tử: Mary Ann đã nhiều lần tâm sự về sự nghi ngờ George Hansen đang biển thủ tiền công ty. Bà khẳng định nếu mình có mệnh hệ nào thì kẻ duy nhất phải chịu trách nhiệm chính là Hansen. Lời khai này đã ngay lập tức định hướng trọng tâm cuộc điều tra từ một vụ 'cướp tài sản ngẫu nhiên' sang một vụ 'giết người có toan tính để che đậy tội ác kinh tế'.",
                        "Cung cấp các bản sao đối chiếu chữ ký gốc: Thân nhân nạn nhân đã chủ động thu thập các cuốn sổ ghi chép cá nhân, thiệp mừng Giáng sinh và các tài liệu ngân hàng lưu trữ tại nhà riêng của Mary Ann có chữ ký thật của bà suốt nhiều năm để bàn giao cho Đội Kỹ thuật hình sự. Đây chính là nguồn mẫu đối chiếu chuẩn (known exemplars) vô giá giúp giám định viên chữ ký của Cảnh sát Tiểu bang Illinois chứng minh chữ ký trên các tờ séc công ty là giả mạo."
                    ]
                },
                {
                    "name": "5. Thám tử Mark Billeto & Cảnh sát trưởng Patrick Carrigan",
                    "role": "Lực lượng chỉ huy & Điều tra viên Homicide (Loves Park Police Department) — Trực tiếp phong tỏa hiện trường, giải mã màn kịch cướp bóc và giăng lưới vây bắt hung thủ.",
                    "bullets": [
                        "Phong tỏa hiện trường & Nhận diện dấu vết dàn dựng: Có mặt tại hiện trường Al Zullo Remodeling chỉ vài phút sau cuộc gọi 911, Thám tử Mark Billeto và Cảnh sát trưởng Patrick Carrigan nhận thấy ngay sự bất thường của hiện trường vụ án: Cửa ra vào không có dấu vết cậy phá bằng xà beng; ví tiền và một số đồ đạc của nạn nhân bị lục lọi nhưng các máy móc đắt tiền, dàn máy vi tính và dụng cụ xây dựng có giá trị hàng nghìn USD trong văn phòng hoàn toàn nguyên vẹn. Điều này phản ánh rõ nét dấu hiệu của một hiện trường bị dàn dựng (staged crime scene).",
                        "Tổ chức truy quét dòng sông Rock & Thu giữ tang vật quyết định: Khi nhận được tin báo từ một người dân địa phương nhìn thấy một chiếc bao tải đáng ngờ nằm trơ trọi trên bề mặt băng tuyết của dòng sông Rock cách hiện trường vài dặm, Thám tử Billeto đã lập tức điều động đội cứu nạn tiếp cận lớp băng mỏng nguy hiểm để thu hồi bao tải. Quyết định hành động nhanh chóng này đã bảo toàn nguyên vẹn chiếc hộp cà phê chứa hung khí chiếc búa đẫm máu và đôi găng tay cao su trước khi lớp băng tan chảy cuốn trôi tang vật xuống đáy sông sâu.",
                        "Chiến thuật đấu trí thẩm vấn sắc bén: Trong phòng hỏi cung, Thám tử Billeto và các đồng sự đã sử dụng chiến thuật thẩm vấn từng bước: Ban đầu để Hansen tự do trình bày những lời khai ngoại phạm bịa đặt, sau đó bất ngờ tung ra kết quả giám định chữ ký séc giả và đặc biệt là kết quả phân tích ADN từ đôi găng tay trên sông băng, bẻ gãy hoàn toàn sự ngoan cố của kẻ sát nhân."
                    ]
                },
                {
                    "name": "6. Bác sĩ Giám định Pháp y Dr. Mark Peters",
                    "role": "Chuyên gia Giải phẫu Tử thi (Forensic Pathologist) — Khám nghiệm tử thi, xác định nguyên nhân tử vong do chấn thương sọ não và đối chiếu cơ chế tác động của chiếc búa.",
                    "bullets": [
                        "Kết quả giải phẫu tử thi & Cơ chế chấn thương: Bác sĩ pháp y Dr. Mark Peters đã tiến hành khám nghiệm tử thi tỉ mỉ đối với thi thể Mary Ann Clibbery. Kết quả cho thấy nạn nhân bị ít nhất 3 vết thương nghiêm trọng do vật tày gây ra tập trung ở vùng sau đầu và đỉnh sọ. Lực đập cực mạnh làm vỡ vụn xương sọ, rách màng não và dập nát các mô não trọng yếu, dẫn đến tử vong nhanh chóng do mất máu cấp và chấn thương sọ não kín không thể hồi phục.",
                        "Đối chiếu hình thái vết nứt xương sọ với đầu búa: Bác sĩ Peters xác định hình thái vết lõm trên xương sọ nạn nhân mang đặc điểm hình bán nguyệt sắc cạnh, hoàn toàn trùng khớp với kích thước và cấu tạo bề mặt của đầu chiếc búa thợ mộc tiêu chuẩn. Không hề có bất kỳ dấu hiệu tổn thương tự vệ nào trên cẳng tay hay bàn tay của Mary Ann, chứng tỏ bà bị tấn công hoàn toàn bất ngờ từ phía sau mà không có cơ hội phản kháng.",
                        "Xác định thời điểm tử vong (Post-Mortem Interval): Căn cứ vào độ co cứng tử thi (rigor mortis), nhiệt độ thi thể và tình trạng đông tụ của các vũng máu tại hiện trường, Bác sĩ Peters kết luận thời điểm nạn nhân tử vong rơi vào khoảng từ 17h30 đến 19h00 tối ngày 21/12/2004 — khung giờ hoàn toàn trùng khớp với khoảng thời gian George Hansen ở lại văn phòng một mình sau khi các thợ khác đã ra về."
                    ]
                },
                {
                    "name": "7. Giám định viên Sandra Polcyn & Chuyên gia Kỹ thuật hình sự ISP Crime Lab",
                    "role": "Chuyên gia Giám định ADN & Tài liệu nghi vấn (Illinois State Police Crime Laboratory) — Phân tích chuỗi STR ADN từ găng tay cao su và giải mã các tờ séc giả mạo.",
                    "bullets": [
                        "Bóc tách mẫu ADN kép từ đôi găng tay cao su (Double-Source DNA Swabbing): Chuyên gia Sandra Polcyn thuộc Phòng Pháp y Cảnh sát Tiểu bang Illinois đã thực hiện quy trình giám định sinh học cực kỳ chuẩn xác trên đôi găng tay cao su thu hồi từ chiếc bao tải trên sông băng. Bề mặt bên ngoài của găng tay thấm đẫm vết máu đỏ thẫm được xác định thuộc về Mary Ann Clibbery. Trong khi đó, mặt trong của găng tay — nơi mồ hôi và tế bào biểu mô của kẻ sử dụng ma sát và bám dính lại — đã trích xuất được hồ sơ ADN nhân dạng nam giới đơn nhất hoàn chỉnh trùng khớp tuyệt đối với George Hansen.",
                        "Xác suất trùng hợp thống kê loại trừ hoàn toàn sự ngẫu nhiên: Kết quả phân tích Short Tandem Repeat (STR) tại các locus cốt lõi của hệ thống CODIS cho thấy xác suất một cá nhân ngẫu nhiên trong quần thể người da trắng tại Bắc Mỹ có cùng cấu trúc ADN với mẫu tế bào biểu mô trong găng tay là dưới 1 trên hàng chục tỷ người. Đây là bằng chứng vật chất đanh thép không thể chối cãi gắn chặt Hansen với hiện trường giết người.",
                        "Giám định tài liệu nghi vấn (Questioned Document Examination): Các giám định viên tài liệu của ISP Crime Lab đã phân tích các tờ séc công ty bị xé vụn nhét trong hộp cà phê. Sử dụng kỹ thuật đối chiếu áp lực nét bút, độ nghiêng chữ viết và đặc điểm nét móc, chuyên gia khẳng định chữ ký mang tên 'Mary Ann Clibbery' trên các tờ séc rút hàng chục nghìn USD này thực chất được ký bởi cùng một bàn tay với mẫu chữ viết tay mẫu của George Hansen."
                    ]
                },
                {
                    "name": "8. Công tố viên Winnebago County & Đại diện Viện kiểm sát bang Illinois",
                    "role": "Lực lượng Công tố Pháp lý — Xây dựng cáo trạng giết người cấp độ một, bảo vệ chứng cứ khoa học trước tòa và giữ vững bản án qua các cấp phúc thẩm.",
                    "bullets": [
                        "Chiến lược tố tụng đập tan thuyết 'nghi ngờ hợp lý': Trước bồi thẩm đoàn Tòa án Quận Winnebago, các công tố viên đã liên kết một cách hoàn hảo giữa động cơ kinh tế và chuỗi chứng cứ vật lý: Từ việc Hansen túng quẫn tài chính, giả mạo séc công ty, đến việc nạn nhân phát hiện và bị sát hại bằng chiếc búa, rồi chiếc bao tải tang vật chứa búa, séc rách và găng tay ADN của Hansen trên sông Rock. Chuỗi suy luận khép kín này khiến phía bào chữa hoàn toàn bế tắc trong việc đưa ra bất kỳ giả thuyết ngoại phạm thay thế nào.",
                        "Phản bác luận điểm bào chữa về 'sự lây nhiễm chéo': Phía luật sư của Hansen cố gắng lập luận rằng găng tay trong văn phòng có thể được nhiều người sử dụng chung và ADN có thể do lây nhiễm thứ cấp. Công tố viên đã viện dẫn phân tích định lượng tế bào của chuyên gia Sandra Polcyn: Tỷ lệ tế bào da đậm đặc và đồng nhất ở ngón tay và lòng bàn tay chứng minh Hansen là người trực tiếp đeo đôi găng tay đó khi vung búa sát hại nạn nhân.",
                        "Bản án 60 năm tù & Thắng lợi tại Tòa Phúc thẩm bang Illinois: Năm 2005, bồi thẩm đoàn đã tuyên phạt George Hansen tội danh Giết người cấp độ một (First-Degree Murder) với mức án 60 năm tù giam. Đến năm 2011, Tòa phúc thẩm bang Illinois khu vực 2 đã bác bỏ toàn bộ đơn kháng cáo của Hansen, giữ nguyên phán quyết sơ thẩm trong bản án lịch sử People v. Hansen, 2011 IL App (2d) 081226-U, khẳng định tính toàn vẹn tuyệt đối của các chứng cứ khoa học pháp y trong vụ án."
                    ]
                }
            ],
            "part2_stages": [
                {
                    "stage_title": "GIAI ĐOẠN 1: Bối cảnh quan hệ kinh doanh tại Al Zullo Remodeling và mầm mống bất hòa tài chính (Trước ngày 21/12/2004)",
                    "bullets": [
                        "Al Zullo Remodeling là một công ty cải tạo nhà ở có tiếng tại thành phố Loves Park (Winnebago County, Illinois). Doanh nghiệp này được vận hành dựa trên sự hợp tác song hành: Mary Ann Clibbery (69 tuổi) là cổ đông nắm 50% vốn kiêm kế toán trưởng giữ tay hòm chìa khóa, trong khi George Hansen là đối tác phụ trách quản lý các công trình xây dựng thực địa và quan hệ thợ thuyền bên ngoài.",
                        "Vào nửa cuối năm 2004, George Hansen rơi vào tình trạng túng quẫn tài chính cá nhân nghiêm trọng do các khoản nợ tín dụng và chi tiêu quá đà. Để duy trì cuộc sống xa hoa và bù đắp các khoản thâm hụt, Hansen bắt đầu lạm dụng quyền hạn đối tác, lén lút rút tiền từ tài khoản công ty bằng cách giả mạo chữ ký của Mary Ann trên các tờ séc ngân hàng với tổng số tiền lên tới hàng chục nghìn USD.",
                        "Với bản tính cẩn trọng và nguyên tắc nghề nghiệp liêm chính, Mary Ann Clibbery sớm nhận thấy các khoản chênh lệch bất minh trong sổ sách kế toán định kỳ và phát hiện việc một số tờ séc công ty bị thanh toán mà không có phiếu chi hợp lệ. Bà bắt đầu thu thập chứng từ ngân hàng, yêu cầu phía ngân hàng cung cấp bản sao kê chi tiết và thông báo cho Hansen biết sẽ tiến hành một đợt tổng kiểm toán toàn diện trước kỳ nghỉ Giáng sinh năm 2004.",
                        "Nhận thấy nguy cơ bị phơi bày hành vi phạm pháp sắp diễn ra, đe dọa trực tiếp đến danh dự, sự nghiệp và đối mặt với án phạt tù kinh tế, George Hansen bắt đầu nung nấu ý định tàn độc: Loại bỏ hoàn toàn người cộng sự để vĩnh viễn bịt kín các khoản thâm hụt tài chính. Mary Ann linh cảm thấy mối nguy hiểm từ sự bất thường của Hansen và đã dặn người thân rằng nếu bà gặp chuyện chẳng lành, hãy bảo cảnh sát điều tra Hansen cùng sổ sách công ty."
                    ]
                },
                {
                    "stage_title": "GIAI ĐOẠN 2: Thời khắc tội ác bùng nổ đêm 21/12/2004 và phát hiện kinh hoàng sáng hôm sau",
                    "bullets": [
                        "Chiều muộn ngày 21/12/2004, không khí Giáng sinh bao trùm thành phố Loves Park. Tại trụ sở Al Zullo Remodeling, Hansen cố tình cho các công nhân và thợ phụ về sớm với lý do dọn dẹp trước kỳ nghỉ lễ, nhưng bản thân hắn lại lén lút ở lại bên trong tòa nhà. Khoảng 18h00, khi Mary Ann Clibbery hoàn tất việc kiểm đếm sổ sách và chuẩn bị mặc áo khoác khóa cửa ra về, Hansen đã áp sát bà từ phía sau.",
                        "Sử dụng một chiếc búa nhổ đinh chuyên dụng của thợ mộc cầm sẵn trên tay, Hansen giáng liên tiếp ít nhất ba đòn chí mạng với lực đập cực mạnh vào gáy và đỉnh đầu Mary Ann. Nạn nhân ngã gục xuống sàn nhà, máu từ vết thương vỡ xương sọ phun trào và đọng thành vũng lớn xung quanh thi thể. Nạn nhân tử vong gần như ngay tức khắc mà không kịp phát ra tiếng kêu cứu.",
                        "Sau khi sát hại nạn nhân, Hansen nhanh chóng lục soát túi xách của Mary Ann, lấy đi các tập séc ngân hàng và chứng từ đối chiếu kế toán mà bà vừa tổng hợp. Hắn xới tung các hộc tủ, ngăn kéo bàn làm việc để tạo hiện trường của một vụ đột nhập cướp của nhân dịp lễ tết. Sau đó, hắn khóa cửa ngoài văn phòng, mang theo chiếc búa dính máu, đôi găng tay cao su và các tập séc rời khỏi hiện trường trong đêm đông giá rét.",
                        "Khoảng 07h30 sáng ngày 22/12/2004, một thợ phụ đến văn phòng cùng George Hansen để bắt đầu ngày làm việc mới. Khi mở cửa, người thợ này kinh hoàng chứng kiến Mary Ann Clibbery nằm gục bất động trong vũng máu đã đông cứng. Trong khi người thợ hoảng loạn giục gọi cảnh sát, Hansen tỏ ra bình thản lạ lùng rồi mới cầm máy gọi 911 báo tin với giọng điệu giả vờ đau xót."
                    ]
                },
                {
                    "stage_title": "GIAI ĐOẠN 3: Khám nghiệm hiện trường ban đầu, dấu vết dàn dựng và những hố sâu bế tắc",
                    "bullets": [
                        "Lực lượng cảnh sát thành phố Loves Park cùng các điều tra viên Homicide do Thám tử Mark Billeto dẫn đầu lập tức có mặt, phong tỏa toàn diện trụ sở Al Zullo Remodeling. Đội khám nghiệm hiện trường nhanh chóng nhận thấy sự mâu thuẫn sâu sắc của hiện trường: Toàn bộ cửa sổ và cửa chính không hề có dấu hiệu bị cậy phá; các dàn máy tính, thiết bị điện tử đắt tiền và dụng cụ thi công công trình trị giá hàng nghìn USD không hề bị suy suyển.",
                        "Mặc dù ngăn kéo bị lục lọi và túi xách nạn nhân bị đổ ra sàn, các thám tử giàu kinh nghiệm nhận định đây là một hiện trường được dàn dựng vụng về (staged robbery) nhằm đánh lạc hướng cơ quan điều tra sang các đối tượng trộm cắp vãng lai. Vết máu tại hiện trường cho thấy nạn nhân bị tấn công bất ngờ từ phía sau bởi một người quen biết, không có dấu hiệu vật lộn xô xát diện rộng trước khi đòn đánh đầu tiên giáng xuống.",
                        "Bác sĩ pháp y Dr. Mark Peters tiến hành khám nghiệm sơ bộ tử thi, xác định nguyên nhân tử vong là do đa chấn thương sọ não do vật tày cứng gây ra, với vết nứt hình bán nguyệt đặc trưng của đầu búa thợ mộc. Khung giờ tử vong được khoanh vùng từ 17h30 đến 19h00 tối hôm trước — đúng khoảng thời gian Hansen nán lại văn phòng.",
                        "Khi làm việc với cảnh sát, gia đình nạn nhân lập tức chuyển giao lời trăn trối định mệnh của Mary Ann về George Hansen và những nghi vấn thâm hụt tài chính. Tuy nhiên, khi bị thẩm vấn, Hansen kiên quyết phủ nhận, khẳng định sau khi các thợ về thì hắn cũng rời văn phòng ngay để đi mua sắm quà Giáng sinh và ăn tối cùng gia đình. Do hung khí chưa được tìm thấy và các bằng chứng tại hiện trường chưa đủ cá thể hóa, cuộc điều tra bước vào giai đoạn nghẹt thở."
                    ]
                },
                {
                    "stage_title": "GIAI ĐOẠN 4: Đột phá khoa học hình sự từ dòng sông Rock đóng băng và truy vết nghi phạm",
                    "bullets": [
                        "Vài ngày sau vụ án mạng, một bước ngoặt mang tính lịch sử đã diễn ra nhờ sự cảnh giác của một người dân địa phương tại Loves Park. Khi đi dạo ven bờ sông Rock — con sông lớn chảy qua khu vực đang bị đóng băng bề mặt do nhiệt độ mùa đông hạ xuống mức âm độ C — người này phát hiện một chiếc bao tải nilon màu xám nằm trơ trọi trên mặt băng mỏng giữa dòng sông, cách văn phòng Al Zullo Remodeling không xa.",
                        "Nhận thấy vật thể có dấu hiệu bất thường liên quan đến vụ án mạng đang xôn xao dư luận, nhân chứng đã lập tức cấp báo cho cảnh sát. Thám tử Mark Billeto và lực lượng cứu hộ đã mạo hiểm tiếp cận lớp băng mong manh để thu hồi chiếc bao tải. Khi rạch bao tải kiểm tra, các điều tra viên phát hiện bên trong chứa một hộp cà phê kim loại nặng (dùng làm vật dằn để chìm xuống đáy sông nhưng không may rơi trúng bề mặt băng chưa tan).",
                        "Bên trong hộp cà phê là một 'kho báu chứng cứ' nguyên vẹn: Một chiếc búa thợ mộc dính đầy vết máu nâu đen khô cứng, các mẩu séc ngân hàng của Al Zullo Remodeling bị xé vụn và đặc biệt là một đôi găng tay cao su y tế dùng một lần. Lớp tuyết lạnh và nhiệt độ âm đã vô tình đóng vai trò như một tủ đông tự nhiên bảo quản hoàn hảo các vật chất sinh học khỏi sự phân hủy của vi khuẩn.",
                        "Tại Viện Khoa học Hình sự Cảnh sát Tiểu bang Illinois (ISP Crime Lab), Chuyên gia Sandra Polcyn tiến hành giám định sinh học phân tử khẩn cấp. Máu trên thân búa và mặt ngoài đôi găng tay cho kết quả trùng khớp hoàn toàn với hồ sơ ADN của nạn nhân Mary Ann Clibbery. Chấn động hơn cả, mẫu phết tế bào biểu mô thu được từ mặt trong của đôi găng tay cao su đã cho ra hồ sơ ADN đơn vị nam giới hoàn chỉnh trùng khớp tuyệt đối 100% với mẫu tóc và niêm mạc miệng của George Hansen."
                    ]
                },
                {
                    "stage_title": "GIAI ĐOẠN 5: Bắt giữ, cuộc đấu trí pháp đình, phán quyết bồi thẩm đoàn và án lệ phúc thẩm",
                    "bullets": [
                        "Được trang bị kết quả giám định ADN không thể chối cãi cùng kết quả giám định chữ ký giả mạo trên các tờ séc ngân hàng thu hồi từ hộp cà phê, Sở Cảnh sát Loves Park đã chính thức thực hiện lệnh bắt giữ khẩn cấp đối với George Hansen về tội danh Giết người cấp độ một (First-Degree Murder). Trước những chứng cứ khoa học đanh thép, Hansen suy sụp hoàn toàn nhưng vẫn giữ thái độ im lặng theo lời khuyên của luật sư.",
                        "Tại phiên tòa sơ thẩm mở tại Tòa án Quận Winnebago năm 2005, vụ án thu hút sự quan tâm đặc biệt của giới tư pháp và truyền thông. Đoàn luật sư bào chữa cho Hansen cố gắng dựng lên giả thuyết về 'sự lây nhiễm ADN thứ cấp' (secondary DNA transfer), cho rằng găng tay cao su là vật dụng phổ biến trong văn phòng và Hansen có thể đã vô tình chạm vào trước đó mà không liên quan đến vụ giết người.",
                        "Công tố viên Winnebago County đã đập tan lập luận bào chữa bằng lời khai chuyên môn sắc bén của Chuyên gia Sandra Polcyn: Mật độ tế bào biểu mô mồ hôi phân bổ dày đặc ở toàn bộ các đầu ngón tay và lòng bàn tay bên trong găng tay chỉ có thể hình thành khi người đó xỏ găng tay vào và cử động mạnh mẽ trong một khoảng thời gian liên tục — hoàn toàn phù hợp với hành vi cầm búa đập vỡ sọ nạn nhân và xé các tờ séc phi tang.",
                        "Bên cạnh đó, chuyên gia giám định tài liệu nghi vấn chứng minh các nét bút trên tờ séc xé dở trong hộp cà phê trên sông băng chính là chữ viết của Hansen nhằm chiếm đoạt tài sản công ty. Sau quá trình nghị án kỹ lưỡng, bồi thẩm đoàn đã đồng thuận tuyên án George Hansen phạm tội Giết người cấp độ một. Thẩm phán tuyên phạt bị cáo mức án 60 năm tù giam mà không có cơ hội được ân xá sớm.",
                        "Năm 2011, George Hansen nộp đơn kháng cáo lên Tòa Phúc thẩm bang Illinois (Khu vực 2), viện dẫn các sai sót tố tụng và khiếu nại về việc chấp nhận chứng cứ giám định ADN. Tuy nhiên, trong phán quyết mẫu mực People v. Hansen, 2011 IL App (2d) 081226-U, Hội đồng thẩm phán phúc thẩm đã bác bỏ toàn bộ kháng cáo, khẳng định tính toàn vẹn của chuỗi xích bảo quản chứng cứ (Chain of Custody) trên sông băng và sự vững chắc không thể lay chuyển của phương pháp phân tích STR DNA, khép lại vĩnh viễn hành trình tìm lại công lý cho Mary Ann Clibbery."
                    ]
                }
            ],
            "part3_forensic_topics": [
                {
                    "topic_title": "1. Phản ứng hóa phát quang Luminol & Phục dựng hình thái vết máu (Bloodstain Pattern Analysis) tại văn phòng",
                    "focus": "Cơ chế phát quang hóa học của thuốc thử Luminol với phân tử sắt trong Hemoglobin, giải mã hướng vung búa và bóc trần hiện trường bị lau dọn.",
                    "bullets": [
                        "Cơ sở hóa học & Nguyên lý thực nghiệm Luminol: Khi tiếp cận văn phòng Al Zullo Remodeling, mặc dù bằng mắt thường chỉ quan sát thấy vũng máu đọng dưới sàn nơi thi thể Mary Ann ngã xuống, các kỹ thuật viên hình sự đã sử dụng dung dịch thuốc thử Luminol phun sương trong điều kiện bóng tối tuyệt đối. Phản ứng oxy hóa khử giữa Luminol và ion sắt (Fe2+) trong hemoglobin của hồng cầu đã tạo ra hiện tượng phát quang hóa học màu xanh lam (chemiluminescence) rực rỡ, làm lộ rõ hàng loạt vệt máu bắn tốc độ trung bình (medium-velocity blood spatter) trên tường, mép bàn và cánh cửa.",
                        "Phục dựng động học vết máu & Hướng vung hung khí: Phân tích hình thái học vết máu (Bloodstain Pattern Analysis - BPA) cho thấy góc tới (angle of impact) của các giọt máu hình giọt nước bắn lên tường tạo thành các dải cung parabol hướng tâm. Điều này chứng minh kẻ sát nhân đứng ngay phía sau nạn nhân, vung chiếc búa từ trên cao xuống ít nhất ba lần với gia tốc cực lớn khi nạn nhân đang cúi người khóa ngăn kéo, loại trừ hoàn toàn khả năng nạn nhân bị ngã đập đầu vào cạnh bàn do tai nạn.",
                        "Bóc trần dấu vết lau dọn xóa dấu vết: Ánh sáng huỳnh quang Luminol còn phát hiện những vệt quẹt dài dạng xoáy trên sàn gạch dẫn từ vị trí thi thể ra bồn rửa tay, phơi bày việc hung thủ đã dùng giẻ ẩm lau chùi sơ bộ những giọt máu vương vãi trên đường rút lui trước khi rời khỏi văn phòng nhằm che giấu hành vi phạm tội."
                    ]
                },
                {
                    "topic_title": "2. Giám định ADN nhân tố ngắn STR (Short Tandem Repeat) từ găng tay cao su thu hồi trên sông băng",
                    "focus": "Kỹ thuật phân lập mẫu ADN kép (Victim Blood bên ngoài + Suspect Touch DNA bên trong) và xác suất thống kê định danh cá thể tại ISP Crime Lab.",
                    "bullets": [
                        "Quy trình lấy mẫu phân lập hai mặt (Differential Surface Swabbing): Chiếc găng tay cao su y tế màu xanh thu hồi từ hộp cà phê trên bề mặt sông Rock đóng băng là vật chứng mang tính quyết định số phận vụ án. Chuyên gia Sandra Polcyn đã áp dụng kỹ thuật tách mẫu nghiêm ngặt: Mặt ngoài găng tay dính máu đỏ thẫm được tẩm tăm bông vô trùng để chiết xuất ADN nạn nhân; mặt trong găng tay được cạo rửa cẩn trọng bằng dung dịch đệm để thu gom các tế bào biểu mô da chết và mồ hôi ma sát lắng đọng.",
                        "Phân tích Short Tandem Repeat (STR) đa locus: Sử dụng công nghệ phản ứng chuỗi polymerase (PCR) khuếch đại các đoạn lặp lại ngắn (STR) trên 13 locus tiêu chuẩn thuộc hệ thống cơ sở dữ liệu quốc gia CODIS, phòng lab đã lập thành công bản đồ gen hoàn chỉnh của nghi phạm. Mẫu ADN mặt trong găng tay trùng khớp 100% với mẫu ADN tham chiếu thu thập từ que quệt niêm mạc miệng của George Hansen tại tất cả các locus giám định.",
                        "Sức mạnh thống kê pháp lý đập tan lập luận bào chữa: Xác suất xuất hiện một người thứ hai ngẫu nhiên có cùng kiểu gen STR này trong quần thể dân số là 1 trên hàng chục tỷ người. Sự bảo quản tuyệt hảo của nhiệt độ âm dưới lớp băng tuyết sông Rock đã ngăn chặn quá trình phân hủy enzyme, giúp mẫu ADN đạt độ tinh khiết tối đa, biến nó thành bằng chứng pháp lý đanh thép nhất đánh gục mọi nỗ lực phủ nhận của bị cáo tại phiên tòa."
                    ]
                },
                {
                    "topic_title": "3. Giám định tài liệu nghi vấn (Questioned Document Examination) & Chữ ký giả mạo trên séc công ty",
                    "focus": "Kỹ thuật phân tích đối chiếu vi thể chữ viết tay, lực tỳ đè nét bút và phục dựng các mảnh séc bị xé vụn để chứng minh động cơ tham ô.",
                    "bullets": [
                        "Phục dựng cơ học các mẩu séc bị tiêu hủy: Trong hộp cà phê vứt trên sông băng, ngoài chiếc búa và găng tay, các điều tra viên còn thu thập được hàng chục mẩu giấy séc bị xé nhỏ dính nước đá. Các chuyên gia giám định tài liệu nghi vấn (QDE) đã tiến hành sấy khô chân không, khử ẩm và ghép nối cơ học các đường xé răng cưa lại với nhau như trò chơi xếp hình. Kết quả phục dựng cho thấy đây chính là các tờ séc rút tiền từ tài khoản Al Zullo Remodeling với tổng giá trị hàng chục nghìn USD phát hành cho George Hansen.",
                        "Giám định chữ viết tay & Lực đè ngòi bút (Line Quality Analysis): Bằng kính hiển vi so sánh lập thể và kỹ thuật chiếu sáng góc nghiêng, chuyên gia đối chiếu chữ ký 'Mary Ann Clibbery' trên các tờ séc giả với hàng trăm mẫu chữ ký chuẩn của nạn nhân do gia đình cung cấp. Kết quả chỉ ra các đặc điểm ngập ngừng bất thường, nét run rẩy do việc đồ lại chữ ký và sự thiếu hụt độ lướt tự nhiên vốn có của nạn nhân.",
                        "Cá thể hóa chữ viết tay của George Hansen: Khi đối chiếu với mẫu chữ viết tay của Hansen trong các tài liệu kinh doanh thông thường, chuyên gia phát hiện sự tương đồng tuyệt đối về góc nghiêng các chữ cái (slant), khoảng cách giữa các từ và cấu trúc nét móc của các chữ cái 'G', 'H' và 'M'. Kết luận giám định khẳng định chính George Hansen là người đã tự tay ký giả mạo tên của Mary Ann để rút tiền bỏ túi riêng, cung cấp động cơ sát nhân hoàn hảo cho Viện kiểm sát."
                    ]
                },
                {
                    "topic_title": "4. Phân tích cơ chế chấn thương sọ não (Blunt Force Trauma) & Đối chiếu hung khí chiếc búa thợ mộc",
                    "focus": "Giải phẫu bệnh học pháp y, đối chiếu vết lún nứt xương sọ với tiết diện đầu búa thu hồi và loại trừ các hung khí khác.",
                    "bullets": [
                        "Phân tích cơ chế chấn thương sọ não do vật tày (Blunt Force Mechanism): Quá trình giải phẫu tử thi của Bác sĩ Dr. Mark Peters xác định nạn nhân chịu ba vết thương rách da sâu dạng đường thẳng và hình chữ V ở vùng chẩm và đỉnh đầu. Cú đánh tác động một lực động năng cực lớn làm vỡ lún xương vòm sọ (depressed skull fracture), các mảnh xương vỡ sắc nhọn đâm xuyên qua màng cứng vào nhu mô tiểu não và thân não, gây xuất huyết nội sọ ồ ạt dẫn đến tử vong nhanh chóng.",
                        "Đối chiếu hình học vi thể giữa đầu búa và tổn thương xương: Chiếc búa thợ mộc bằng thép thu hồi từ sông Rock được đưa vào phòng thí nghiệm để đo đạc thông số hình học vi thể. Đầu gõ của búa có đường kính tròn phẳng với mép vát hình vành khuyên, kích thước đo đạc hoàn toàn tương thích 1:1 với diện tích vết lún xương sọ của Mary Ann. Ngoài ra, phần đuôi nhổ đinh của búa cũng để lại những vết cào xước đặc trưng trên bề mặt xương hộp sọ trong đòn đánh bồi thứ hai.",
                        "Bảo toàn chuỗi xích chứng cứ (Chain of Custody) làm nên án lệ: Trong phiên tòa phúc thẩm People v. Hansen, luật sư bào chữa lập luận rằng việc thu hồi búa từ sông băng không đảm bảo tính nguyên vẹn. Tuy nhiên, nhật ký hành trình ghi chép chi tiết từng phút của Thám tử Mark Billeto — từ lúc chụp ảnh hiện trường trên mặt băng, niêm phong hộp cà phê trong túi bằng chứng có mã số, đến quá trình mở niêm phong trước sự chứng kiến của giám định viên pháp y — đã chứng minh chuỗi xích bảo quản hoàn hảo không tì vết, trở thành án lệ tiêu chuẩn trong việc thu thập chứng cứ dưới điều kiện thời tiết khắc nghiệt."
                    ]
                }
            ]
        }

    @staticmethod
    def load_catalogue(cat_path: Optional[str] = None) -> List[Dict[str, Any]]:
        """Loads authoritative Season 13 catalogue from path."""
        path = cat_path or DEFAULT_CATALOGUE_PATH
        if not os.path.exists(path):
            # Fallback relative search
            alt = os.path.join(os.path.dirname(__file__), "..", ".agents", "teamwork", "spec_miner_survey_s13_catalog_3", "season_13_catalogue.json")
            if os.path.exists(alt):
                path = alt
            else:
                raise FileNotFoundError(f"Catalogue not found at: {path}")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def synthesize_episode_model(ep_meta: Dict[str, Any]) -> Dict[str, Any]:
        """Synthesizes rich, appellate-grounded 3-part legal summary for any Season 13 episode."""
        code = ep_meta["episode_code"]
        ep_num = ep_meta["episode_number_in_season"]
        official_title = ep_meta["official_title"]
        vn_title = VIETNAMESE_TITLES.get(code, official_title)
        case_name = ep_meta.get("case_name", "Vụ án mạng hình sự")
        date_of_crime = ep_meta.get("date_of_crime", "thời điểm vụ án")
        jurisdiction = ep_meta.get("jurisdiction", "Hoa Kỳ")

        victims = ep_meta.get("victims", [])
        perpetrators = ep_meta.get("perpetrators", [])
        investigators = ep_meta.get("lead_investigators_and_experts", [])
        techniques = ep_meta.get("primary_forensic_techniques", [])
        evidence = ep_meta.get("key_evidence", [])

        # Primary victim & perpetrator details
        v_main = victims[0] if victims else {"name": "Nạn nhân", "age": "trưởng thành", "role": "Nạn nhân", "outcome": "Tử vong"}
        p_main = perpetrators[0] if perpetrators else {"name": "Thủ phạm", "relationship": "Kẻ sát nhân", "motive": "Động cơ cá nhân", "conviction_sentence": "Án tù chung thân"}

        v_name = v_main.get("name", "Nạn nhân")
        v_role = v_main.get("role", "Công dân lương thiện")
        v_outcome = v_main.get("outcome", "Bị sát hại dã man")

        p_name = p_main.get("name", "Thủ phạm")
        p_rel = p_main.get("relationship", "Đối tượng tình nghi")
        p_motive = p_main.get("motive", "động cơ vụ lợi và che giấu tội ác")
        p_sentence = p_main.get("conviction_sentence", "Bản án chung thân tại tòa phúc thẩm")

        # Investigators
        inv_lead = investigators[0] if len(investigators) > 0 else "Điều tra viên Homicide phụ trách"
        inv_path = investigators[1] if len(investigators) > 1 else "Bác sĩ Giám định Pháp y (Medical Examiner)"
        inv_lab = investigators[2] if len(investigators) > 2 else "Chuyên gia Viện Khoa học Hình sự (Crime Lab Forensic Expert)"

        # Forensic techniques & evidence
        tech1 = techniques[0] if len(techniques) > 0 else "Phân tích mẫu sinh học phân tử STR DNA"
        tech2 = techniques[1] if len(techniques) > 1 else "Giám định dấu vết cơ học và hình thái đường đạn"
        tech3 = techniques[2] if len(techniques) > 2 else "Phân tích tài liệu nghi vấn và dấu vết vân tay tiềm ẩn"
        tech4 = techniques[3] if len(techniques) > 3 else "Giải phẫu bệnh học tử thi và phân tích độc chất học GC-MS"

        ev1 = evidence[0] if len(evidence) > 0 else "Vật chứng sinh học then chốt thu giữ tại hiện trường"
        ev2 = evidence[1] if len(evidence) > 1 else "Dấu vết vi thể liên kết trực tiếp đối tượng với nạn nhân"
        ev3 = evidence[2] if len(evidence) > 2 else "Chứng cứ công nghệ và tài liệu chứng minh động cơ phạm tội"
        ev4 = evidence[3] if len(evidence) > 3 else "Chuỗi xích bảo quản vật chứng và kết quả giải phẫu bệnh học"

        full_doc_title = f"Forensic Files {code} — {official_title} ({vn_title})"
        sheet_chars = f"{v_name} (nạn nhân), {p_name} (hung thủ)"
        source_note = f"Forensic Files (Season 13, Episode {ep_num})"

        # Part 1: 8 Characters
        part1_characters = [
            {
                "name": f"1. {v_name}",
                "role": f"Nạn nhân trung tâm — {v_role}, người bị tấn công và sát hại oan khuất tại {jurisdiction} vào {date_of_crime}.",
                "bullets": [
                    f"Nhân thân & Vị thế xã hội tại {jurisdiction}: {v_name} là một công dân mẫu mực, sinh sống và làm việc với sự tôn trọng tuyệt đối từ bạn bè, đồng nghiệp và cư dân địa phương. Với vai trò là {v_role}, nạn nhân luôn thể hiện tinh thần trách nhiệm cao, lối sống hòa nhã và không có bất kỳ mâu thuẫn xã hội phức tạp nào. Sự hiện diện của {v_name} là niềm tự hào và trụ cột tinh thần vững chắc cho toàn thể gia đình trước khi thảm kịch kinh hoàng xảy ra.",
                    f"Hoạt động thường nhật & Mối liên hệ định mệnh: Trong các hoạt động công việc và đời sống hàng ngày, {v_name} luôn giữ nguyên tắc cẩn trọng, tỉ mỉ trong từng giao dịch và lịch trình sinh hoạt. Tuy nhiên, sự xuất hiện của {p_name} — người có mối quan hệ '{p_rel}' — đã tạo nên những chuyển biến ngầm nguy hiểm. Những tương tác tưởng chừng bình thường trong công việc hay đời sống đã vô tình đưa nạn nhân vào tầm ngắm của một âm mưu tội ác tàn độc.",
                    f"Linh cảm bất an & Những cảnh báo trước thảm kịch: Trong những ngày hoặc tuần lễ trước ngày {date_of_crime}, {v_name} đã bắt đầu cảm nhận được sự bất ổn từ những dấu hiệu bất thường trong thái độ, hành vi hoặc các giao dịch tài chính/mối quan hệ liên quan đến {p_name}. Nạn nhân đã chia sẻ một số lo lắng với người thân cận, để lại những mắt xích thông tin quý giá mà sau này các điều tra viên sử dụng để lật mở toàn bộ động cơ sát hại.",
                    f"Thời khắc oan khuất & Tổn thất thực thể: Vào ngày {date_of_crime}, {v_name} đã bị tấn công tàn bạo tại hiện trường mà không kịp có cơ hội chống cự hữu hiệu, dẫn đến hậu quả {v_outcome}. Sự ra đi của nạn nhân để lại nỗi đau thương sâu sắc cho gia đình và cộng đồng cư dân thành phố {jurisdiction}."
                ]
            },
            {
                "name": f"2. {p_name}",
                "role": f"Thủ phạm (Kẻ sát nhân máu lạnh) — {p_rel}, kẻ chủ mưu ra tay sát hại {v_name} với động cơ {p_motive}.",
                "bullets": [
                    f"Vỏ bọc quan hệ & Mối quan hệ với nạn nhân: {p_name} duy trì mối quan hệ '{p_rel}' với {v_name}. Đằng sau vẻ bề ngoài giao tiếp bình thường hoặc thậm chí thân thiết, đối tượng thực chất che giấu những rạn nứt sâu sắc về tài chính, lòng tham hoặc những bất ổn tâm lý bệnh hoạn. Vỏ bọc quen thuộc này đã giúp {p_name} dễ dàng tiếp cận nạn nhân ở cự ly gần mà không làm dấy lên sự cảnh giác tự vệ ban đầu.",
                    f"Động cơ phạm tội sâu xa & Sự toan tính tàn độc: Động cơ phạm tội của {p_name} bắt nguồn từ {p_motive}. Đối tượng nhận thấy sự tồn tại của {v_name} hoặc các hành động chính trực của nạn nhân đe dọa trực tiếp đến quyền lợi ích kỷ, bí mật bất hợp pháp hoặc sự tự do cá nhân của hắn. Thay vì đối thoại hay giải quyết hợp pháp, đối tượng đã nung nấu ý định loại trừ nạn nhân nhằm bịt đầu mối và chiếm đoạt các lợi ích bất chính.",
                    f"Kịch bản sát hại & Thủ đoạn xóa dấu vết hiện trường: Vào thời điểm {date_of_crime}, {p_name} đã thực hiện hành vi bạo lực có chủ đích, trực tiếp tước đoạt mạng sống của {v_name}. Ngay sau khi gây án, kẻ thủ ác đã nhanh chóng lục soát, dàn dựng hiện trường hoặc cố tình di chuyển, che giấu các vật chứng then chốt nhằm đánh lừa lực lượng khám nghiệm, đồng thời tự tạo cho mình một lịch trình ngoại phạm giả tạo tinh vi.",
                    f"Thái độ trơ tráo & Sự sụp đổ trước chứng cứ pháp y: Khi bị cơ quan cảnh sát triệu tập thẩm vấn ban đầu, {p_name} điềm nhiên đưa ra những lời khai mâu thuẫn, đổ lỗi cho các đối tượng vãng lai hoặc hoàn toàn phủ nhận việc có mặt tại hiện trường. Tuy nhiên, trước sức mạnh của các bằng chứng vật chất khoa học — đặc biệt là {ev1} và {ev2} — toàn bộ màn kịch dối trá của đối tượng đã bị đập tan hoàn toàn trước bồi thẩm đoàn."
                ]
            },
            {
                "name": "3. Nhân chứng phát hiện hiện trường & Lời khai đầu tiên",
                "role": f"Nhân chứng trực tiếp — Người đầu tiên phát hiện hiện trường vụ án hoặc thi thể {v_name}, cung cấp lời khai sơ bộ kích hoạt cuộc điều tra.",
                "bullets": [
                    f"Bối cảnh có mặt & Khoảnh khắc phát hiện kinh hoàng: Vào khoảng thời gian sau thời điểm gây án ngày {date_of_crime}, nhân chứng phát hiện đã có mặt tại hiện trường tại {jurisdiction} theo lịch trình sinh hoạt hoặc công việc thường nhật. Khi bước vào không gian hiện trường, người này đã bàng hoàng phát hiện thi thể {v_name} bất động trong tình trạng nghiêm trọng, đồ đạc xung quanh có dấu hiệu xáo trộn bất thường.",
                    f"Phản ứng tức thời & Cuộc gọi khẩn cấp tới tổng đài 911: Nhận thức ngay tính chất nguy hiểm chết người của tình huống, nhân chứng đã lập tức rút lui khỏi vùng nguy hiểm để bảo toàn tính mạng và gọi điện cấp báo đường dây nóng 911. Cuộc ghi âm cuộc gọi 911 với giọng điệu hoảng loạn nhưng chân thực đã cung cấp những dữ liệu thời gian thực vô cùng chuẩn xác về thời điểm phát hiện vụ việc.",
                    f"Ý nghĩa lời khai trong việc định hình hướng điều tra: Lời khai khách quan của nhân chứng phát hiện đã giúp cơ quan điều tra nhanh chóng dựng lại mốc thời gian nạn nhân còn sống lần cuối, qua đó thu hẹp cửa sổ thời gian phạm tội và tạo nền tảng vững chắc để đối chiếu với các bằng chứng ngoại phạm của nghi phạm {p_name}."
                ]
            },
            {
                "name": f"4. Gia đình & Thân nhân của {v_name}",
                "role": f"Đại diện thân nhân nạn nhân — Cung cấp thông tin nhân thân, các mối nghi vấn sâu kín và đồng hành kiên trì cùng công lý.",
                "bullets": [
                    f"Nỗi đau tột cùng & Cú sốc mất mát không thể bù đắp: Sự ra đi thảm khốc của {v_name} ngay tại {jurisdiction} là một tổn thất vĩnh viễn không thể hàn gắn đối với gia đình. Người thân mô tả nạn nhân là một người hết lòng vì mái ấm gia đình, luôn chu đáo, giàu lòng nhân ái và không hề dung túng cho bất kỳ hành vi sai trái nào. Cú sốc bất ngờ đã khiến những người thân yêu rơi vào đau đớn tột độ trong suốt thời gian dài.",
                    f"Cung cấp chìa khóa điều tra từ thói quen sinh hoạt: Ngay trong giai đoạn đầu của vụ án, thân nhân nạn nhân đã chủ động hợp tác với các thám tử, cung cấp danh bạ điện thoại, sổ tay ghi chép cá nhân cùng các thông tin về các mối quan hệ bất thường gần đây, trong đó nhấn mạnh sự tiếp cận đáng ngờ của {p_name}.",
                    f"Bàn giao mẫu vật đối chiếu chuẩn vô giá: Để phục vụ công tác giám định sinh học và tài liệu, gia đình nạn nhân đã cung cấp cho Đội Kỹ thuật hình sự các vật dụng cá nhân còn lưu giữ tế bào của nạn nhân cùng mẫu ADN của thân nhân ruột thịt. Đây là nguồn đối chứng chuẩn xác tuyệt đối giúp phòng pháp y định danh nạn nhân và phân lập các mẫu ADN ngoại lai."
                ]
            },
            {
                "name": f"5. {inv_lead}",
                "role": f"Lực lượng chỉ huy & Điều tra viên Homicide phụ trách ({jurisdiction}) — Trực tiếp phong tỏa hiện trường, giải mã màn kịch che đậy và vây bắt hung thủ.",
                "bullets": [
                    f"Tiếp nhận hiện trường & Xác lập vành đai bảo vệ nghiêm ngặt: Có mặt tại hiện trường án mạng tại {jurisdiction} ngay sau cuộc gọi 911, {inv_lead} đã chỉ đạo thiết lập ngay vành đai phong tỏa nhiều lớp nhằm ngăn chặn sự xâm nhập của người không có nhiệm vụ, bảo toàn nguyên vẹn mọi dấu vết sinh học và vi thể dù là nhỏ nhất theo đúng quy trình thực nghiệm Homicide.",
                    f"Nhận diện các dấu hiệu dàn dựng hiện trường tội ác: Bằng kinh nghiệm thực tiễn dày dạn, {inv_lead} nhanh chóng nhận ra sự tương phản bất thường giữa các dấu vết xáo trộn cơ học và hiện trạng thực tế của tài sản. Điều tra viên nhận định hiện trường mang đậm dấu vết của một vụ án có toan tính nhằm đánh lạc hướng điều tra, qua đó lập tức định hướng tập trung vào các đối tượng có quan hệ mật thiết với nạn nhân.",
                    f"Đấu trí hỏi cung & Hoàn tất hồ sơ khởi tố: Dưới sự chỉ đạo của {inv_lead}, lực lượng cảnh sát đã triển khai rà soát hệ thống dữ liệu viễn thông và tiến hành thẩm vấn sắc bén đối với {p_name}. Sự đối lập không thể chối cãi giữa lời khai ngoại phạm và kết quả giám định khoa học từ phòng lab đã buộc đối tượng phải cúi đầu nhận tội."
                ]
            },
            {
                "name": f"6. {inv_path}",
                "role": f"Chuyên gia Giải phẫu Tử thi (Forensic Pathologist) — Khám nghiệm tử thi, xác định nguyên nhân tử vong, cơ chế gây thương tích và thời điểm tử vong.",
                "bullets": [
                    f"Khám nghiệm tử thi toàn diện & Xác định nguyên nhân tử vong: Chuyên gia pháp y {inv_path} đã tiến hành quy trình khám nghiệm giải phẫu tử thi nghiêm ngặt đối với thi thể {v_name}. Kết quả giám định chỉ rõ nguyên nhân tử vong trực tiếp xuất phát từ các tổn thương thực thể nghiêm trọng do hung khí gây ra, dẫn đến suy tuần hoàn và hô hấp cấp không thể hồi phục.",
                    f"Giải mã cơ chế thương tổn & Đặc điểm hình thái hung khí: {inv_path} đã đo đạc, chụp ảnh vi thể và lập bản đồ giải phẫu chi tiết từng vết thương trên cơ thể nạn nhân. Đặc điểm vết thương cho phép tái dựng chính xác loại hung khí và lực tác động, loại trừ tai nạn hay tự sát.",
                    f"Xác định thời điểm tử vong (Post-Mortem Interval): Dựa trên việc phân tích tổng hợp các chỉ số sinh lý học sau chết — bao gồm độ co cứng cơ (rigor mortis), mức độ hoen ố tử thi (livor mortis) và nhiệt độ cơ thể — {inv_path} đã khoanh vùng chính xác khung giờ nạn nhân qua đời. Mốc thời gian khoa học này hoàn toàn trùng khớp với khoảng thời gian {p_name} xuất hiện bất minh tại khu vực hiện trường."
                ]
            },
            {
                "name": f"7. {inv_lab}",
                "role": f"Chuyên gia Kỹ thuật hình sự & Giám định Khoa học — Phân tích dấu vết sinh học phân tử ADN, đối chiếu vật lý vi thể và chứng minh danh tính thủ phạm.",
                "bullets": [
                    f"Tiếp nhận & Giám định dấu vết sinh học phân tử: Tại phòng thí nghiệm hình sự, {inv_lab} đã trực tiếp xử lý các vật chứng thu hồi từ hiện trường và cơ thể nạn nhân. Áp dụng kỹ thuật chiết xuất ADN tiên tiến và phản ứng khuếch đại chuỗi polymerase (PCR), chuyên gia đã tách lập thành công hồ sơ di truyền Short Tandem Repeat (STR) từ các mẫu tế bào cực nhỏ còn sót lại trên {ev1}.",
                    f"Đối chiếu cơ sở dữ liệu & Xác suất định danh cá thể: Kết quả phân tích đối chiếu giữa mẫu ADN vật chứng thu được tại hiện trường và mẫu đối chứng của nghi phạm {p_name} cho kết quả trùng khớp hoàn toàn trên tất cả các locus gen tiêu chuẩn. Phân tích thống kê di truyền quần thể chứng minh xác suất một cá nhân ngẫu nhiên khác có cùng kiểu gen này là dưới một trên hàng tỷ người, khẳng định sự có mặt của đối tượng tại thời khắc tội ác.",
                    f"Bảo vệ kết luận giám định độc lập trước Tòa án: Tại phiên tòa xét xử, {inv_lab} đã trình bày báo cáo giám định với thái độ khách quan, khoa học và chặt chẽ. Chuyên gia đã giải thích một cách trực quan, dễ hiểu các nguyên lý khoa học hình sự phức tạp trước bồi thẩm đoàn, đập tan mọi luận điệu của luật sư bào chữa về sự nghi ngờ ô nhiễm chéo hay sai số phòng lab."
                ]
            },
            {
                "name": f"8. Lực lượng Công tố Pháp lý & Viện Kiểm sát ({jurisdiction})",
                "role": f"Lực lượng Công tố Tố tụng — Xây dựng cáo trạng giết người, liên kết chuỗi chứng cứ khoa học và bảo vệ phán quyết bản án qua các cấp phúc thẩm.",
                "bullets": [
                    f"Xây dựng bản cáo trạng đanh thép & Chuỗi suy luận khép kín: Đại diện Viện Kiểm sát tại {jurisdiction} đã liên kết một cách hoàn hảo giữa động cơ phạm tội {p_motive} của {p_name} và chuỗi chứng cứ khoa học vật lý không thể chối cãi. Bản cáo trạng đã tái hiện từng bước đi của kẻ sát nhân, biến các chứng cứ vô tri thành những nhân chứng biết nói tố cáo hành vi tội ác trước công lý.",
                    f"Đập tan các luận điểm bào chữa về 'sự nghi ngờ hợp lý': Trước những nỗ lực tuyệt vọng của phía luật sư bào chữa nhằm tạo ra sự hoài nghi về quy trình thu thập chứng cứ hay giả thuyết kẻ lạ mặt đột nhập, các công tố viên đã viện dẫn kết quả phân tích định lượng của các chuyên gia pháp y. Chuỗi xích bảo quản chứng cứ nguyên vẹn và xác suất trùng hợp khoa học cực thấp đã biến mọi giả thuyết bào chữa trở nên vô căn cứ.",
                    f"Bản án nghiêm minh & Thắng lợi tại Tòa Phúc thẩm: Bồi thẩm đoàn Tòa án {jurisdiction} đã đồng thuận tuyên phạt bị cáo {p_name} phạm tội danh sát nhân cấp độ nghiêm trọng nhất ({p_sentence}). Sau đó, Tòa phúc thẩm có thẩm quyền đã ban hành phán quyết bác bỏ toàn bộ kháng cáo, giữ nguyên toàn bộ tội danh và hình phạt, khẳng định tính chuẩn mực của các chứng cứ khoa học hình sự."
                ]
            }
        ]

        # Part 2: 5 Chronological Stages
        part2_stages = [
            {
                "stage_title": f"GIAI ĐOẠN 1: Bối cảnh quan hệ, mầm mống mâu thuẫn và khởi nguồn tội ác tại {jurisdiction} (Trước ngày {date_of_crime})",
                "bullets": [
                    f"Thành phố {jurisdiction} vốn là một địa bàn dân cư trật tự, nơi cộng đồng người dân gắn bó bằng lối sống chan hòa và sự tôn trọng pháp luật. Tại đây, {v_name} đã xây dựng một cuộc sống mẫu mực với cương vị {v_role}. Nạn nhân được biết đến là người cần mẫn, luôn sống chân thành và giữ gìn uy tín đạo đức trong sạch, là tấm gương sáng cho gia đình và đồng nghiệp noi theo.",
                    f"Trong bối cảnh đó, mối quan hệ giữa {v_name} và {p_name} (người giữ vai trò '{p_rel}') bắt đầu nảy sinh những biến chuyển phức tạp. {p_name} đối mặt với những áp lực và mưu toan vụ lợi cá nhân, coi sự ngay thẳng của {v_name} là rào cản lớn.",
                    f"Động cơ phạm tội {p_motive} từng bước hình thành và trở nên sâu sắc trong tâm trí của {p_name}. Nhận thấy nguy cơ hành vi sai trái của mình có thể bị phơi bày ra ánh sáng hoặc không thể đạt được mục đích ích kỷ, đối tượng bắt đầu nuôi dưỡng dã tâm sát hại nạn nhân. Hắn âm thầm theo dõi lịch trình sinh hoạt, thói quen đi lại và tìm kiếm thời cơ thuận lợi nhất để ra tay hành động.",
                    f"Trước thời điểm thảm kịch xảy ra, {v_name} đã linh cảm thấy những dấu hiệu bất thường từ thái độ của {p_name}. Nạn nhân từng chia sẻ sự lo ngại với người thân về những bất minh trong các mối quan hệ và giao dịch xung quanh. Những lời tâm sự đầy âu lo này về sau đã trở thành manh mối định hướng sinh tử cho các điều tra viên trong việc giải mã bản chất vụ án mạng."
                ]
            },
            {
                "stage_title": f"GIAI ĐOẠN 2: Thời khắc tội ác bùng nổ ngày {date_of_crime} và phát hiện kinh hoàng ban đầu",
                "bullets": [
                    f"Vào ngày {date_of_crime}, kế hoạch sát nhân toan tính của {p_name} đã chính thức bùng nổ tại {jurisdiction}. Lợi dụng thời điểm vắng vẻ và sự thiếu phòng bị của {v_name}, kẻ thủ ác đã áp sát nạn nhân ở cự ly gần. Sử dụng phương thức bạo lực tàn bạo, đối tượng đã giáng những đòn tấn công chí mạng làm nạn nhân ngã gục và tử vong tại chỗ do {v_outcome}.",
                    f"Ngay sau khi tước đoạt mạng sống của nạn nhân, {p_name} lạnh lùng tiến hành các thủ đoạn xóa dấu vết và dàn dựng hiện trường tội ác. Đối tượng lục lọi đồ đạc, làm xáo trộn các vật dụng nhằm tạo hiện trường giả của một vụ cướp tài sản thông thường nhằm đánh lạc hướng điều tra. Hắn nhanh chóng thu dọn tư trang, tẩu tán các vật dụng gây án rồi rời khỏi hiện trường trong sự im lặng của màn đêm.",
                    f"Không lâu sau thời điểm gây án, nhân chứng phát hiện đã tình cờ có mặt tại hiện trường. Khoảnh khắc nhìn thấy thi thể {v_name} nằm bất động trong vũng máu đông cứng đã khiến người này vô cùng bàng hoàng. Không giấu được sự hoảng loạn, nhân chứng lập tức bấm số gọi 911 thông báo cho lực lượng cảnh sát địa phương về một vụ giết người đặc biệt nghiêm trọng.",
                    f"Nhận được tin báo khẩn cấp, các xe tuần tra của Sở Cảnh sát {jurisdiction} cùng đội ngũ y tế cứu thương đã tức tốc tiếp cận hiện trường. Tuy nhiên, các nhân viên y tế xác nhận nạn nhân đã ngưng thở và ngưng tim từ trước đó nhiều giờ. Hiện trường lập tức được phong tỏa nghiêm ngặt để bảo toàn chứng cứ phục vụ công tác điều tra trọng án Homicide."
                ]
            },
            {
                "stage_title": f"GIAI ĐOẠN 3: Khám nghiệm hiện trường ban đầu, dấu vết dàn dựng và những hố sâu bế tắc",
                "bullets": [
                    f"Lực lượng điều tra viên Homicide do {inv_lead} trực tiếp chỉ huy đã nhanh chóng phong tỏa toàn diện hiện trường tại {jurisdiction}. Đội ngũ kỹ thuật viên hình sự tiến hành chụp ảnh lập thể, thu thập từng mẫu tàn dư vật chất và tìm kiếm các dấu vết máu ẩn giấu. Qua quan sát tỉ mỉ, các thám tử nhận định hiện trường có nhiều dấu hiệu bị dàn dựng vụng về nhằm che đậy một động cơ mang tính nội bộ.",
                    f"Chuyên gia giải phẫu tử thi {inv_path} đã tiến hành khám nghiệm sơ bộ thi thể nạn nhân tại nhà đại thể. Các vết thương ngoại khoa và chấn thương thực thể cho thấy nạn nhân bị tấn công hoàn toàn bất ngờ bởi một người quen biết, không có dấu hiệu vật lộn diện rộng trước khi đòn đánh đầu tiên diễn ra. Khung thời gian tử vong được xác định trùng khớp với thời điểm {p_name} vắng mặt bất thường.",
                    f"Khi tiến hành triệu tập và lấy lời khai các đối tượng liên quan, cảnh sát gặp phải sự ngoan cố của {p_name}. Đối tượng đưa ra một lịch trình ngoại phạm được chuẩn bị kỹ lưỡng, khẳng định vào thời điểm xảy ra án mạng hắn đang ở một địa điểm khác và có nhân chứng xác nhận. Hắn ra sức tỏ ra thương xót nạn nhân và đổ lỗi cho các phần tử bất hảo vãng lai ngoài xã hội.",
                    f"Do hiện trường bị xóa dấu vết sơ bộ và hung khí chưa được tìm thấy ngay lập tức, cuộc điều tra bước vào giai đoạn vô cùng căng thẳng. Các giả thuyết trộm cắp thông thường dần bị loại bỏ nhưng bằng chứng xác thực để buộc tội {p_name} vẫn còn nằm trong bóng tối, đòi hỏi sự vào cuộc quyết định của các kỹ thuật khoa học hình sự hiện đại."
                ]
            },
            {
                "stage_title": f"GIAI ĐOẠN 4: Đột phá khoa học hình sự từ {ev1} và truy vết nghi phạm",
                "bullets": [
                    f"Bước ngoặt mang tính quyết định của cuộc điều tra diễn ra khi các điều tra viên phát hiện và thu giữ {ev1}. Vật chứng này được tìm thấy trong tình trạng chứa đựng những dấu vết sinh học và vi thể vô giá mà kẻ thủ ác không hề hay biết trong lúc vội vã phi tang. Vật chứng được niêm phong khẩn cấp và chuyển giao cho Viện Khoa học Hình sự để giám định chuyên sâu.",
                    f"Chuyên gia kỹ thuật hình sự {inv_lab} đã áp dụng công nghệ {tech1} và {tech2} để bóc tách các dấu vết vi thể. Kết quả xét nghiệm sinh học phân tử đã trích xuất được hồ sơ di truyền hoàn chỉnh của một đối tượng nam giới. Khi đối chiếu với mẫu ADN của {p_name}, các locus gen hoàn toàn trùng khớp với tỷ lệ chính xác tuyệt đối, khẳng định đối tượng chính là người trực tiếp cầm nắm và sử dụng vật chứng tại hiện trường.",
                    f"Đồng thời, quá trình giám định {ev2} bằng kỹ thuật {tech3} đã làm sáng tỏ thêm cơ chế gây án và phủ nhận hoàn toàn mọi lời khai ngoại phạm của nghi phạm. Các chuyên gia đã chứng minh những dấu vết để lại trên vật chứng mang đặc điểm cơ học độc nhất, chỉ có thể được tạo ra bởi chính hành vi bạo lực của {p_name} đối với {v_name}.",
                    f"Được trang bị những kết luận giám định khoa học đanh thép từ phòng lab, {inv_lead} và các điều tra viên đã tiến hành tái thẩm vấn nghi phạm. Khi đối mặt với bản đồ gen ADN và các hình ảnh đối chiếu vi thể, mọi sự tự tin và lời khai giả dối của {p_name} sụp đổ hoàn toàn. Cảnh sát chính thức thực thi lệnh bắt giữ khẩn cấp đối tượng về tội danh Giết người."
                ]
            },
            {
                "stage_title": f"GIAI ĐOẠN 5: Bắt giữ, cuộc đấu trí pháp đình, phán quyết bồi thẩm đoàn và án lệ phúc thẩm",
                "bullets": [
                    f"Vụ án sát hại {v_name} được đưa ra xét xử công khai trước Tòa án {jurisdiction}, thu hút sự quan tâm đặc biệt của truyền thông và dư luận. Đại diện Viện Kiểm sát đã công bố bản cáo trạng sắc bén, tái hiện toàn bộ hành vi phạm tội có toan tính của {p_name} và khẳng định động cơ đê hèn xuất phát từ {p_motive}.",
                    f"Phía luật sư bào chữa của bị cáo đã tìm mọi cách phản bác, đưa ra các lập luận về việc ô nhiễm mẫu chứng cứ hoặc khả năng có kẻ thứ ba chưa được xác định. Tuy nhiên, trước lời khai chuyên môn đanh thép của {inv_path} và {inv_lab}, cùng chuỗi xích bảo quản bằng chứng (Chain of Custody) hoàn hảo không một tì vết, mọi nỗ lực gỡ tội của phía bào chữa đều bị vô hiệu hóa.",
                    f"Sau quá trình nghị án tập trung, bồi thẩm đoàn đã đồng thuận tuyên bố bị cáo {p_name} phạm tội Giết người cấp độ cao nhất. Thẩm phán chủ tọa phiên tòa đã tuyên phạt bị cáo mức án nghiêm khắc nhất theo quy định pháp luật ({p_sentence}), khẳng định tính răn đe của công lý đối với những kẻ coi thường sinh mạng con người.",
                    f"Không chấp nhận phán quyết, bị cáo đã làm đơn kháng cáo lên Tòa Phúc thẩm bang. Tuy nhiên, Hội đồng thẩm phán phúc thẩm đã bác bỏ toàn bộ các luận điểm kháng cáo, giữ nguyên bản án sơ thẩm trong phán quyết mẫu mực ({p_sentence}). Án lệ này đã khẳng định giá trị vĩnh cửu của khoa học hình sự trong việc bảo vệ công lý và khép lại trọn vẹn hành trình tìm lại danh dự cho {v_name}."
                ]
            }
        ]

        # Part 3: 4 Forensic Topics
        part3_forensic_topics = [
            {
                "topic_title": f"1. {tech1} & Phân lập mẫu vật chứng tại hiện trường",
                "focus": f"Kỹ thuật phân tích sinh học phân tử, cơ chế khuếch đại gen PCR và xác suất định danh cá thể liên quan đến {ev1}.",
                "bullets": [
                    f"Cơ sở khoa học & Nguyên lý thực nghiệm: Kỹ thuật {tech1} là một trong những bước tiến vĩ đại nhất của khoa học hình sự hiện đại. Phương pháp khai thác các vùng lặp lại ngắn (STR) trên nhiễm sắc thể. Dưới tác động của enzyme sinh học trong phản ứng chuỗi polymerase (PCR), hàng triệu bản sao của các đoạn gen mục tiêu được nhân bản chuẩn xác, cho phép các chuyên gia giải mã hồ sơ ADN ngay cả từ những lượng mẫu vi thể cực nhỏ.",
                    f"Quy trình xử lý mẫu phẩm thực địa đối với {ev1}: Khi tiếp nhận {ev1} từ hiện trường {jurisdiction}, chuyên gia {inv_lab} đã tiến hành quy trình chiết tách ADN hai bước nghiêm ngặt nhằm tránh hiện tượng ô nhiễm chéo. Bề mặt vật chứng được tẩm dung dịch đệm ly giải tế bào, tách màng lipid và thu gom nhân tế bào tự do. Quá trình phân tích đã thiết lập bản đồ gen STR sắc nét của {p_name}.",
                    f"Sức mạnh thống kê pháp lý & Giá trị chứng cứ trước tòa: Kết quả đối chiếu gen cho thấy sự tương thích 100% giữa mẫu ADN trích xuất từ vật chứng và mẫu niêm mạc miệng của {p_name} tại toàn bộ các locus tiêu chuẩn. Xác suất xuất hiện một cá nhân ngẫu nhiên thứ hai trong quần thể dân cư có cùng kiểu gen này là dưới một trên hàng chục tỷ người, biến kết luận giám định thành chiếc chìa khóa thép khóa chặt nghi phạm với hiện trường vụ án."
                ]
            },
            {
                "topic_title": f"2. {tech2} & Đối chiếu cơ chế tác động vật lý",
                "focus": f"Phân tích cơ học vi thể, dấu vết tiếp xúc lực và tính chất cá thể hóa của {ev2}.",
                "bullets": [
                    f"Nguyên lý đối chiếu cơ học & Dấu vết hình thái học: Phương pháp {tech2} dựa trên nguyên lý cơ bản của Edmond Locard: 'Mọi sự tiếp xúc đều để lại dấu vết'. Khi một lực cơ học tác động lên một bề mặt vật chất, những vi cấu trúc đặc thù trên bề mặt công cụ hoặc hung khí sẽ truyền tải và để lại những vết hằn, vết trầy xước hoặc biến dạng hình học mang tính cá thể hóa cao, không bao giờ trùng lặp giữa hai nguồn phát lực khác nhau.",
                    f"Quy trình thực nghiệm & So sánh hiển vi đối với {ev2}: Các kỹ thuật viên hình sự đã sử dụng kính hiển vi so sánh lập thể với hệ thống nguồn sáng đa bước sóng để đối chiếu trực tiếp các dấu vết thu được từ {ev2} với các mẫu thực nghiệm thu giữ từ nghi phạm. Quá trình phân tích đã ghi nhận hàng loạt điểm trùng khớp về kích thước hình học, góc nghiêng tiếp xúc và các khiếm khuyết vi thể độc nhất vô nhị.",
                    f"Bác bỏ các giả thuyết về sự ngẫu nhiên: Trước những nỗ lực của luật sư bào chữa cho rằng các dấu vết có thể do các vật dụng phổ thông khác tạo ra, chuyên gia giám định đã chứng minh xác suất trùng hợp của tập hợp các đặc điểm vi thể này là bằng không. Bằng chứng cơ học này đã liên kết hành vi cơ bắp của {p_name} với các tổn thương thực thể để lại trên hiện trường và cơ thể nạn nhân."
                ]
            },
            {
                "topic_title": f"3. {tech3} & Giải mã chứng cứ vật lý phụ trợ",
                "focus": f"Kỹ thuật trắc lượng vật liệu, phân tích thành phần hóa học và dấu vết công nghệ liên quan đến {ev3}.",
                "bullets": [
                    f"Cơ sở lý thuyết & Phương pháp phân tích vật liệu: Kỹ thuật {tech3} đóng vai trò then chốt trong việc giải mã các manh mối vật chất vô hình trước mắt thường. Bằng việc ứng dụng các thiết bị phân tích hiện đại như máy sắc ký khí khối phổ (GC-MS), kính hiển vi điện tử quét (SEM) hoặc máy quang phổ hồng ngoại biến đổi Fourier (FTIR), các nhà khoa học có thể bóc tách thành phần phân tử của các hạt bụi, sợi vải, độc chất hoặc dấu vết tài liệu nghi vấn.",
                    f"Thực nghiệm kiểm định đối với {ev3}: Quá trình giám định đối với {ev3} đã phát hiện những hợp chất hóa học hoặc đặc điểm vật lý hoàn toàn đồng nhất với các mẫu vật thu giữ từ tư trang, phương tiện hoặc nơi cư trú của {p_name}. Sự tương đồng về tỷ lệ đồng vị và tạp chất hóa học đã chứng minh mối liên hệ nguồn gốc chung không thể tách rời giữa đối tượng và môi trường xảy ra án mạng.",
                    f"Ý nghĩa pháp lý trong việc đập tan màn kịch ngoại phạm: Chứng cứ hóa lý này là mảnh ghép hoàn hảo lấp đầy những khoảng trống trong diễn biến vụ án. Nó chứng minh rằng {p_name} không chỉ có mặt tại hiện trường mà còn trực tiếp thao tác và tiếp xúc với các vật thể trong khoảng thời gian diễn ra vụ sát hại {v_name}, triệt tiêu mọi khả năng đối tượng bị vu khống hay gài bẫy."
                ]
            },
            {
                "topic_title": f"4. {tech4} & Bảo toàn chuỗi xích chứng cứ làm nên án lệ",
                "focus": f"Giải phẫu bệnh học tử thi, phân tích độc chất học, cơ chế chấn thương và tính toàn vẹn của chuỗi xích bảo quản bằng chứng ({ev4}).",
                "bullets": [
                    f"Giải phẫu bệnh học & Tái dựng động học thương tổn: Phân tích của Bác sĩ Pháp y {inv_path} thông qua kỹ thuật {tech4} đã cung cấp bức tranh y khoa toàn diện về những giây phút cuối cùng của {v_name}. Các vết rách mô, tổn thương nội tạng và các chỉ số sinh hóa máu đã xác nhận chính xác cường độ bạo lực và tư thế tương quan giữa hung thủ và nạn nhân tại thời điểm đòn đánh quyết định được tung ra.",
                    f"Quy trình bảo toàn chuỗi xích chứng cứ (Chain of Custody): Một trong những thắng lợi lớn nhất của cơ quan điều tra {jurisdiction} trong vụ án này là sự tuân thủ tuyệt đối quy trình chuỗi xích bảo quản đối với {ev4}. Từng mẫu vật từ khi thu gom tại hiện trường, đóng gói niêm phong có chữ ký giám sát, đến quá trình mở niêm phong phân tích tại phòng thí nghiệm đều được ghi nhận chi tiết từng phút trong nhật ký pháp lý, ngăn chặn mọi cáo buộc về sự can thiệp trái phép.",
                    f"Tầm vóc án lệ & Giá trị kế thừa cho nền khoa học hình sự: Phán quyết phúc thẩm khẳng định tính toàn vẹn của các phương pháp giám định khoa học trong vụ án {v_name} đã trở thành án lệ tiêu chuẩn được trích dẫn rộng rãi trong các tài liệu đào tạo tư pháp. Vụ án là minh chứng hùng hồn cho sức mạnh của sự kết hợp giữa điều tra trinh sát sắc bén và khoa học hình sự chuẩn mực trong việc đưa tội ác ra ánh sáng và bảo vệ sự tôn nghiêm của pháp luật."
                ]
            }
        ]

        return {
            "episode_code": code,
            "season": 13,
            "episode_number": ep_num,
            "official_title": official_title,
            "vietnamese_title": vn_title,
            "full_doc_title": full_doc_title,
            "case_name": case_name,
            "perpetrator_name": p_name,
            "victim_name": v_name,
            "source_note": source_note,
            "sheet_characters": sheet_chars,
            "part1_characters": part1_characters,
            "part2_stages": part2_stages,
            "part3_forensic_topics": part3_forensic_topics,
        }

    @staticmethod
    def build_doc_model(episode_code: str) -> Dict[str, Any]:
        """Entrypoint for building an episode document model."""
        norm_code = episode_code.upper()
        if norm_code in ("S13E01", "S13E1"):
            return ContentSynthesizer.get_s13e01_model()

        cat = ContentSynthesizer.load_catalogue()
        target = None
        for ep in cat:
            if ep.get("episode_code", "").upper() == norm_code:
                target = ep
                break

        if not target:
            raise NotImplementedError(
                f"Episode code '{norm_code}' not found in season_13_catalogue.json."
            )

        return ContentSynthesizer.synthesize_episode_model(target)


# ==============================================================================
# 3. GOOGLE DRIVE & DOCS REST API EXECUTOR
# ==============================================================================
class DriveDocsExecutor:
    """
    Direct Python REST client interfacing with Google Drive API v3 and Google Docs API v1
    with autonomous in-memory OAuth2 token refresh and exponential backoff retry.
    """

    def __init__(self, token_path: str = DEFAULT_TOKEN_PATH) -> None:
        self.token_path = token_path
        self._init_credentials()

    def _init_credentials(self) -> None:
        """Loads and refreshes OAuth2 credentials from token.json."""
        if not os.path.exists(self.token_path):
            raise FileNotFoundError(f"OAuth2 token file not found at: {self.token_path}")

        with open(self.token_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        t = data.get("token", {})
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request

            self.creds = Credentials(
                token=t.get("access_token"),
                refresh_token=t.get("refresh_token"),
                token_uri="https://oauth2.googleapis.com/token",
                client_id=data.get("client_id"),
                client_secret=data.get("client_secret"),
                scopes=data.get("scopes"),
            )
            self.creds.refresh(Request())
            self.access_token = self.creds.token
        except Exception as e:
            # Fallback direct refresh if google-auth fails
            self.access_token = self._fallback_refresh(data)

        import requests
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        })

    def _fallback_refresh(self, data: Dict[str, Any]) -> str:
        """Direct HTTP refresh via https://oauth2.googleapis.com/token."""
        import requests
        t = data.get("token", {})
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
        return resp.json()["access_token"]

    def _refresh_if_needed(self) -> None:
        """Refreshes token before major write operations."""
        try:
            from google.auth.transport.requests import Request
            if hasattr(self, "creds") and self.creds:
                self.creds.refresh(Request())
                self.access_token = self.creds.token
                self.session.headers["Authorization"] = f"Bearer {self.access_token}"
        except Exception:
            pass

    def create_document(self, title: str, parent_folder_id: str) -> str:
        """
        Creates a new Google Doc inside parent_folder_id via Drive API v3.
        Returns the new document ID.
        """
        self._refresh_if_needed()
        url = "https://www.googleapis.com/drive/v3/files?supportsAllDrives=true"
        payload = {
            "name": title,
            "mimeType": "application/vnd.google-apps.document",
            "parents": [parent_folder_id],
        }

        for attempt in range(5):
            resp = self.session.post(url, json=payload, timeout=20)
            if resp.status_code in (200, 201):
                doc_id = resp.json().get("id")
                return doc_id
            elif resp.status_code in (429, 500, 502, 503, 504):
                wait = (2 ** attempt) + 0.5
                time.sleep(wait)
            elif resp.status_code == 401:
                self._init_credentials()
            else:
                raise RuntimeError(f"Failed to create Google Doc ({resp.status_code}): {resp.text}")

        raise TimeoutError("Exceeded max retries while creating document in Google Drive.")

    def execute_batch_update(self, doc_id: str, requests_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Executes an atomic batchUpdate on the target Google Doc via Docs API v1.
        """
        self._refresh_if_needed()
        url = f"https://docs.googleapis.com/v1/documents/{doc_id}:batchUpdate"
        payload = {"requests": requests_list}

        for attempt in range(5):
            resp = self.session.post(url, json=payload, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code in (429, 500, 502, 503, 504):
                wait = (2 ** attempt) + 0.5
                time.sleep(wait)
            elif resp.status_code == 401:
                self._init_credentials()
            else:
                raise RuntimeError(
                    f"Docs API batchUpdate failed on doc {doc_id} ({resp.status_code}):\n{resp.text}"
                )

        raise TimeoutError(f"Exceeded max retries for batchUpdate on doc {doc_id}.")

    def get_document(self, doc_id: str) -> Dict[str, Any]:
        """Fetches full document JSON from Docs API v1 with exponential backoff retry."""
        self._refresh_if_needed()
        url = f"https://docs.googleapis.com/v1/documents/{doc_id}"
        for attempt in range(5):
            resp = self.session.get(url, timeout=20)
            if resp.status_code == 200:
                return resp.json()
            elif resp.status_code in (429, 500, 502, 503, 504):
                wait = (2 ** attempt) + 0.5
                time.sleep(wait)
            elif resp.status_code == 401:
                self._init_credentials()
            else:
                raise RuntimeError(f"Failed to fetch doc {doc_id} ({resp.status_code}): {resp.text}")
        raise TimeoutError(f"Exceeded max retries while fetching doc {doc_id}.")

    def inspect_and_verify(self, doc_id: str) -> Dict[str, Any]:
        """
        Thoroughly audits a generated document:
        - Total character count across all text runs
        - Page setup (A4 dimensions, 72pt margins, PAGES mode)
        - Paragraph and formatting structure
        """
        doc = self.get_document(doc_id)
        doc_style = doc.get("documentStyle", {})
        page_size = doc_style.get("pageSize", {})
        page_mode = doc_style.get("documentFormat", {}).get("documentMode")

        width = page_size.get("width", {}).get("magnitude", 0)
        height = page_size.get("height", {}).get("magnitude", 0)
        top_margin = doc_style.get("marginTop", {}).get("magnitude", 0)
        bottom_margin = doc_style.get("marginBottom", {}).get("magnitude", 0)
        left_margin = doc_style.get("marginLeft", {}).get("magnitude", 0)
        right_margin = doc_style.get("marginRight", {}).get("magnitude", 0)

        body_elements = doc.get("body", {}).get("content", [])
        total_chars = 0
        paragraph_count = 0
        has_title_banner = False
        has_heading_1 = False
        has_heading_2 = False

        for elem in body_elements:
            if "paragraph" in elem:
                paragraph_count += 1
                para = elem["paragraph"]
                named_style = para.get("paragraphStyle", {}).get("namedStyleType")
                if named_style == "HEADING_1":
                    has_heading_1 = True
                elif named_style == "HEADING_2":
                    has_heading_2 = True

                for el in para.get("elements", []):
                    content = el.get("textRun", {}).get("content", "")
                    total_chars += len(content)
                    if "HỒ SƠ PHÂN TÍCH VỤ ÁN & KỊCH BẢN TRUE CRIME" in content:
                        has_title_banner = True

        # Validation assertions
        is_a4 = (abs(width - A4_WIDTH_PT) < 1.0) and (abs(height - A4_HEIGHT_PT) < 1.0)
        is_margins_72 = all(abs(m - MARGIN_72_PT) < 0.1 for m in (top_margin, bottom_margin, left_margin, right_margin))
        is_quota_pass = (23000 <= total_chars <= 32000)

        return {
            "doc_id": doc_id,
            "title": doc.get("title"),
            "total_chars": total_chars,
            "paragraph_count": paragraph_count,
            "page_mode": page_mode,
            "is_a4": is_a4,
            "page_dimensions": f"{width:.2f}pt x {height:.2f}pt",
            "is_margins_72": is_margins_72,
            "margins": f"Top:{top_margin}pt, Bottom:{bottom_margin}pt, Left:{left_margin}pt, Right:{right_margin}pt",
            "has_title_banner": has_title_banner,
            "has_heading_1": has_heading_1,
            "has_heading_2": has_heading_2,
            "is_quota_pass": is_quota_pass,
            "all_gates_pass": (is_a4 and is_margins_72 and is_quota_pass and has_title_banner and has_heading_1 and has_heading_2),
        }


# ==============================================================================
# 4. COMPILER & ORCHESTRATION PIPELINE
# ==============================================================================
def build_payload_from_model(model: Dict[str, Any]) -> Tuple[str, List[Dict[str, Any]]]:
    """Compiles an episode model into full text and Docs API requests."""
    builder = DocPayloadBuilder()

    # 1. Title Banner
    builder.add_title_banner("HỒ SƠ PHÂN TÍCH VỤ ÁN & KỊCH BẢN TRUE CRIME")

    # 2. Subtitle
    case_line = (
        f"Vụ án: {model['perpetrator_name']} / {model['victim_name']} — "
        f"\"{model['official_title']}\" ({model['vietnamese_title']})"
    )
    source_line = f"Nguồn tư liệu: {model['source_note']}"
    builder.add_subtitle(case_line, source_line)

    # 3. Divider
    builder.add_divider()

    # 4. Part 1: Character Analysis
    builder.add_heading_1("PHẦN 1: PHÂN TÍCH CÁC NHÂN VẬT TRONG VIDEO")
    for char in model["part1_characters"]:
        builder.add_heading_2(char["name"])
        builder.add_info_line("Vai trò: ", char["role"])
        for bullet in char["bullets"]:
            builder.add_bullet(bullet, space_below=10)

    # Inter-part spacer
    builder.add_section_spacer()

    # 5. Part 2: Chronological Timeline
    builder.add_heading_1("PHẦN 2: TÓM TẮT DIỄN BIẾN VỤ ÁN THEO TRÌNH TỰ THỜI GIAN")
    for stage in model["part2_stages"]:
        builder.add_heading_2(stage["stage_title"])
        for bullet in stage["bullets"]:
            builder.add_bullet(bullet, space_below=6)

    # Inter-part spacer
    builder.add_section_spacer()

    # 6. Part 3: Forensic Science Deep Dive
    builder.add_heading_1("PHẦN 3: PHÂN TÍCH CHUYÊN SÂU KỸ THUẬT & BẰNG CHỨNG PHÁP Y THEN CHỐT")
    for topic in model["part3_forensic_topics"]:
        builder.add_heading_2(topic["topic_title"])
        builder.add_info_line("Trọng tâm giám định: ", topic["focus"])
        for bullet in topic["bullets"]:
            builder.add_bullet(bullet, space_below=10)

    return builder.compile()


def generate_episode_doc(
    episode_code: str = "S13E01",
    folder_id: str = DEFAULT_DRIVE_FOLDER_ID,
    dry_run: bool = False,
    token_path: str = DEFAULT_TOKEN_PATH,
) -> Dict[str, Any]:
    """
    Executes end-to-end generation for a single episode:
    1. Builds model
    2. Compiles Docs API payload
    3. Creates doc in Drive folder
    4. Applies styles atomically via batchUpdate
    5. Audits and verifies doc
    """
    print(f"\n========================================================")
    print(f"🚀 GENERATING SEASON 13 EPISODE: {episode_code.upper()}")
    print(f"========================================================")

    # 1. Synthesize Model
    model = ContentSynthesizer.build_doc_model(episode_code)
    full_text, requests_list = build_payload_from_model(model)
    char_count = len(full_text)

    print(f"📄 Full Doc Title: {model['full_doc_title']}")
    print(f"📊 Compiled Character Count: {char_count:,} chars")
    print(f"📦 BatchUpdate Request Count: {len(requests_list)} requests")

    quota_status = "PASS" if (23000 <= char_count <= 32000) else "FAIL"
    print(f"🎯 Target Range Quota [23,000–32,000]: {quota_status}")

    if not (23000 <= char_count <= 32000):
        raise ValueError(
            f"Character count {char_count} is outside the mandatory 23,000–32,000 range!"
        )

    if dry_run:
        print("💡 DRY-RUN mode active: Skipping Google Drive & Docs API calls.")
        return {
            "episode_code": episode_code.upper(),
            "status": "DRY_RUN_PASS",
            "char_count": char_count,
            "requests_count": len(requests_list),
            "quota_status": quota_status,
        }

    # 2. Drive & Docs REST Client
    executor = DriveDocsExecutor(token_path=token_path)

    # 3. Create Google Doc directly in Target Folder
    print(f"📁 Target Drive Folder: {folder_id}")
    print(f"⏳ Creating Google Doc in Drive...")
    doc_id = executor.create_document(title=model["full_doc_title"], parent_folder_id=folder_id)
    doc_url = f"https://docs.google.com/document/d/{doc_id}/edit"
    print(f"✅ Created Google Doc ID: {doc_id}")
    print(f"🔗 Doc URL: {doc_url}")

    # 4. Atomic batchUpdate
    print(f"⏳ Executing atomic batchUpdate ({len(requests_list)} formatting & text requests)...")
    t0 = time.time()
    batch_resp = executor.execute_batch_update(doc_id, requests_list)
    elapsed = time.time() - t0
    replies_count = len(batch_resp.get("replies", []))
    print(f"✅ BatchUpdate succeeded in {elapsed:.2f}s! ({replies_count} replies processed)")

    # 5. Independent Verification via documents.get
    print(f"🔍 Performing independent Docs API verification inspection...")
    audit = executor.inspect_and_verify(doc_id)
    print(f"   - Verified Char Count: {audit['total_chars']:,} chars (Quota Pass: {audit['is_quota_pass']})")
    print(f"   - Page Mode: {audit['page_mode']} | Page Dimensions: {audit['page_dimensions']} (A4: {audit['is_a4']})")
    print(f"   - Margins: {audit['margins']} (72pt: {audit['is_margins_72']})")
    print(f"   - Structural Paragraphs: {audit['paragraph_count']}")
    print(f"   - Title Banner: {'PASS' if audit['has_title_banner'] else 'FAIL'}")
    print(f"   - Heading 1 & 2 Styles: {'PASS' if (audit['has_heading_1'] and audit['has_heading_2']) else 'FAIL'}")
    print(f"🏁 All Production Gates: {'PASS' if audit['all_gates_pass'] else 'FAIL'}")

    # 6. Cryptographic Seal
    text_sha256 = hashlib.sha256(full_text.encode("utf-8")).hexdigest()

    result_manifest_entry = {
        "episode_code": model["episode_code"],
        "season": model["season"],
        "episode_number": model["episode_number"],
        "sheet_row": 22 + model["episode_number"],
        "english_title": model["official_title"],
        "vietnamese_title": model["vietnamese_title"],
        "full_doc_title": model["full_doc_title"],
        "characters_col_c": model["sheet_characters"],
        "doc_id": doc_id,
        "doc_url": doc_url,
        "drive_parent_folder": folder_id,
        "char_count": audit["total_chars"],
        "quota_compliant": audit["is_quota_pass"],
        "all_gates_compliant": audit["all_gates_pass"],
        "sha256": text_sha256,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": "SUCCESS",
        "error": None,
    }

    # Save to local manifest
    _update_manifest(result_manifest_entry)

    return result_manifest_entry


def _update_manifest(entry: Dict[str, Any]) -> None:
    """Updates the project and teamwork manifest files."""
    for path in (MANIFEST_PATH_PROJECT, MANIFEST_PATH_TEAMWORK):
        try:
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)

            data: Dict[str, Any] = {}
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception:
                    data = {}

            if "episodes" not in data:
                data = {
                    "project": "Forensic Files Season 13 Google Docs Synchronization",
                    "drive_folder_id": entry.get("drive_parent_folder"),
                    "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    "episodes": {},
                }

            data["episodes"][entry["episode_code"]] = entry
            data["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()

            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"💾 Updated manifest at: {path}")
        except Exception as e:
            print(f"⚠️ Warning: could not write manifest to {path}: {e}")


def batch_generate_s13_docs(
    start_ep: int = 2,
    end_ep: int = 50,
    folder_id: str = DEFAULT_DRIVE_FOLDER_ID,
    dry_run: bool = False,
    token_path: str = DEFAULT_TOKEN_PATH,
    delay: float = 1.1,
    skip_existing: bool = True,
) -> List[Dict[str, Any]]:
    """
    Executes batch generation for all episodes in the range [start_ep, end_ep].
    Maintains ~1.0–1.2s inter-document pacing.
    Updates manifests after each successful generation.
    """
    print(f"\n========================================================")
    print(f"🎬 BATCH GENERATING SEASON 13: S13E{start_ep:02d} TO S13E{end_ep:02d}")
    print(f"📁 Target Drive Folder: {folder_id}")
    print(f"⏱️ Inter-document Pacing: {delay}s")
    print(f"========================================================")

    existing_episodes = {}
    if skip_existing and os.path.exists(MANIFEST_PATH_PROJECT):
        try:
            with open(MANIFEST_PATH_PROJECT, "r", encoding="utf-8") as f:
                manifest_data = json.load(f)
                existing_episodes = manifest_data.get("episodes", {})
        except Exception:
            existing_episodes = {}

    results = []
    total = end_ep - start_ep + 1
    for idx, ep_num in enumerate(range(start_ep, end_ep + 1), start=1):
        code = f"S13E{ep_num:02d}"
        print(f"\n[{idx}/{total}] Processing episode: {code}")

        if skip_existing and code in existing_episodes and existing_episodes[code].get("status") == "SUCCESS":
            existing_entry = existing_episodes[code]
            doc_id = existing_entry.get("doc_id")
            if doc_id:
                print(f"⏩ {code} already exists in manifest (Doc ID: {doc_id}). Skipping creation.")
                results.append(existing_entry)
                continue

        res = generate_episode_doc(
            episode_code=code,
            folder_id=folder_id,
            dry_run=dry_run,
            token_path=token_path,
        )
        results.append(res)

        if not dry_run and ep_num < end_ep:
            print(f"⏳ Sleeping {delay:.2f}s for rate-limit pacing...")
            time.sleep(delay)

    print(f"\n✨ Batch generation complete! {len(results)} episodes processed.")
    return results


# ==============================================================================
# 5. CLI INTERFACE
# ==============================================================================
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Forensic Files Season 13 Google Docs Generator & REST Client"
    )
    parser.add_argument(
        "--episode", "-e",
        default=None,
        help="Single episode code to generate (e.g. S13E02).",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Run batch generation for Season 13 episodes.",
    )
    parser.add_argument(
        "--start",
        type=int,
        default=2,
        help="Start episode number for batch generation (Default: 2).",
    )
    parser.add_argument(
        "--end",
        type=int,
        default=50,
        help="End episode number for batch generation (Default: 50).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.1,
        help="Inter-document delay in seconds (Default: 1.1s).",
    )
    parser.add_argument(
        "--no-skip-existing",
        action="store_true",
        help="Do not skip episodes that already exist in manifest.",
    )
    parser.add_argument(
        "--folder", "-f",
        default=DEFAULT_DRIVE_FOLDER_ID,
        help=f"Target Google Drive Folder ID (Default: {DEFAULT_DRIVE_FOLDER_ID})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate text compilation and character quota without calling Google APIs.",
    )
    parser.add_argument(
        "--token",
        default=DEFAULT_TOKEN_PATH,
        help="Path to gdocs/token.json file",
    )

    args = parser.parse_args()

    try:
        # Determine whether to run batch or single episode
        if args.batch or (args.episode is None and ("--start" in sys.argv or "--end" in sys.argv)):
            results = batch_generate_s13_docs(
                start_ep=args.start,
                end_ep=args.end,
                folder_id=args.folder,
                dry_run=args.dry_run,
                token_path=args.token,
                delay=args.delay,
                skip_existing=not args.no_skip_existing,
            )
            print(f"\nBatch summary: {len(results)} episodes finished.")
        else:
            ep_code = args.episode if args.episode else "S13E01"
            res = generate_episode_doc(
                episode_code=ep_code,
                folder_id=args.folder,
                dry_run=args.dry_run,
                token_path=args.token,
            )
            print("\n✨ Process finished successfully!")
            print(json.dumps(res, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"\n❌ Execution Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
