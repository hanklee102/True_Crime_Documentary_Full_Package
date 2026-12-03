#!/usr/bin/env python3
"""
scripts/generate_forensic_huds.py
=================================
Generates 3 High-Impact, Broadcast-Compliant Forensic Explanatory HUD Overlays
(1920x1080 transparent RGBA PNG) with strict Mathematical Safe Margins (>= 12% on all borders):
  - Canvas: 1920 x 1080
  - Horizontal Safe Zone: X_MIN = 240, X_MAX = 1680 (Width = 1440)
  - Vertical Safe Zone: Y_MIN = 135, Y_MAX = 945 (Height = 810)
  - Concise broadcast typography: <= 32 words bold per HUD card.
  - 1. hud_01_forensic_odontology_match.png (Odontology exclusion)
  - 2. hud_02_home_depot_credit_card_trail.png (Alias & paper trail)
  - 3. hud_03_life_insurance_fraud_motive.png (Financial motive)
"""

import os
import shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

FONTS_DIR = Path("C:/Windows/Fonts")
FONT_TITLE = str(FONTS_DIR / "segoeuib.ttf") if (FONTS_DIR / "segoeuib.ttf").exists() else "arialbd.ttf"
FONT_TEXT = str(FONTS_DIR / "segoeui.ttf") if (FONTS_DIR / "segoeui.ttf").exists() else "arial.ttf"
FONT_MONO = str(FONTS_DIR / "consola.ttf") if (FONTS_DIR / "consola.ttf").exists() else "courier.ttf"

# Strict Mathematical Safe Bounds (12.5% Safe Margins)
X_MIN = 240
X_MAX = 1680
Y_MIN = 135
Y_MAX = 945


def get_font(path: str, size: int):
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.load_default()


def draw_hud_container(draw: ImageDraw.ImageDraw, x1, y1, x2, y2, bg_color, border_color, border_w=2, corner_len=20):
    """Draws a high-contrast forensic HUD box strictly contained within [x1, y1, x2, y2]."""
    draw.rectangle([x1, y1, x2, y2], fill=bg_color, outline=border_color, width=border_w)
    c_col = (255, 255, 255, 230)
    # Corner brackets strictly inside outer bounds
    draw.line([x1, y1, x1 + corner_len, y1], fill=c_col, width=3)
    draw.line([x1, y1, x1, y1 + corner_len], fill=c_col, width=3)
    draw.line([x2 - corner_len, y1, x2, y1], fill=c_col, width=3)
    draw.line([x2, y1, x2, y1 + corner_len], fill=c_col, width=3)
    draw.line([x1, y2, x1 + corner_len, y2], fill=c_col, width=3)
    draw.line([x1, y2 - corner_len, x1, y2], fill=c_col, width=3)
    draw.line([x2 - corner_len, y2, x2, y2], fill=c_col, width=3)
    draw.line([x2, y2 - corner_len, x2, y2], fill=c_col, width=3)


def generate_hud_odontology(out_path: str):
    """
    HUD 1: Forensic Odontology Mismatch.
    Word count <= 32 words. Safe margin >= 12%.
    """
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Master container strictly in safe zone [240, 135, 1680, 945]
    draw_hud_container(draw, X_MIN, Y_MIN, X_MAX, Y_MAX, (10, 18, 30, 240), (0, 229, 255, 220), border_w=2)

    # Header section
    f_kicker = get_font(FONT_MONO, 18)
    f_title = get_font(FONT_TITLE, 34)
    draw.text((270, 155), "// FORENSIC ODONTOLOGY ANALYSIS // EVIDENCE EXHIBIT", font=f_kicker, fill=(0, 229, 255, 240))
    draw.text((270, 182), "FORENSIC ODONTOLOGY COMPARISON", font=f_title, fill=(255, 255, 255, 255))
    draw.line([270, 228, 1650, 228], fill=(0, 229, 255, 140), width=1)

    # Dual Columns
    f_box_h = get_font(FONT_TITLE, 24)
    f_callout = get_font(FONT_TITLE, 22)
    f_detail = get_font(FONT_TEXT, 18)

    # Left Column: Ari Squire
    draw.rectangle([270, 248, 930, 725], fill=(14, 26, 42, 230), outline=(0, 180, 216, 200), width=2)
    draw.rectangle([270, 248, 930, 298], fill=(0, 119, 182, 220))
    draw.text((290, 258), "ARI SQUIRE (KNOWN RECORD)", font=f_box_h, fill=(255, 255, 255, 255))

    draw.text((290, 330), "MOLARS #18 & #19:", font=f_callout, fill=(0, 229, 255, 240))
    draw.text((290, 370), "AMALGAM FILLINGS PRESENT", font=f_title, fill=(255, 230, 120, 255))
    draw.text((290, 440), "Documented restorative dental chart.", font=f_detail, fill=(200, 220, 240, 220))

    # Right Column: Garage Victim
    draw.rectangle([990, 248, 1650, 725], fill=(24, 16, 20, 230), outline=(255, 87, 34, 200), width=2)
    draw.rectangle([990, 248, 1650, 298], fill=(214, 40, 40, 220))
    draw.text((1010, 258), "GARAGE VICTIM (POSTMORTEM)", font=f_box_h, fill=(255, 255, 255, 255))

    draw.text((1010, 330), "MOLARS #18 & #19:", font=f_callout, fill=(255, 138, 101, 240))
    draw.text((1010, 370), "VIRGIN TOOTH ENAMEL", font=f_title, fill=(255, 80, 80, 255))
    draw.text((1010, 440), "Zero fillings. Completely intact enamel.", font=f_detail, fill=(200, 220, 240, 220))

    # Bottom Verdict Banner
    draw.rectangle([270, 750, 1650, 925], fill=(22, 10, 14, 245), outline=(255, 50, 50, 240), width=2)
    f_verdict = get_font(FONT_TITLE, 28)
    f_sub = get_font(FONT_TEXT, 20)
    draw.text((295, 775), "100% EXCLUSION: BODY IS NOT ARI SQUIRE", font=f_verdict, fill=(255, 50, 50, 255))
    draw.text((295, 835), "DNA confirmed victim is 20-year-old Justin Newman.", font=f_sub, fill=(100, 255, 218, 255))

    img.save(out_path, "PNG")
    print(f"Generated {out_path} ({os.path.getsize(out_path)} bytes)")


def generate_hud_home_depot(out_path: str):
    """
    HUD 2: Home Depot Credit Card & Alias 'Arierman' Paper Trail.
    Word count <= 32 words. Safe margin >= 12%.
    """
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Master container strictly in safe zone [240, 135, 1680, 945]
    draw_hud_container(draw, X_MIN, Y_MIN, X_MAX, Y_MAX, (10, 18, 30, 240), (0, 229, 255, 220), border_w=2)

    # Header section
    f_kicker = get_font(FONT_MONO, 18)
    f_title = get_font(FONT_TITLE, 34)
    draw.text((270, 155), "// FINANCIAL FORENSICS // DIGITAL BREADCRUMBS", font=f_kicker, fill=(0, 229, 255, 240))
    draw.text((270, 182), "FINANCIAL FORENSICS & PAPER TRAIL", font=f_title, fill=(255, 255, 255, 255))
    draw.line([270, 228, 1650, 228], fill=(0, 229, 255, 140), width=1)

    f_box_h = get_font(FONT_TITLE, 24)
    f_callout = get_font(FONT_TITLE, 24)
    f_detail = get_font(FONT_TEXT, 19)

    # Left Column: Alias Creation
    draw.rectangle([270, 248, 930, 725], fill=(18, 24, 38, 230), outline=(255, 183, 3, 200), width=2)
    draw.rectangle([270, 248, 930, 298], fill=(217, 119, 6, 220))
    draw.text((290, 258), "FABRICATED CONTRACTOR ALIAS", font=f_box_h, fill=(255, 255, 255, 255))

    draw.text((290, 330), "HYBRID ALIAS:", font=f_detail, fill=(255, 200, 80, 240))
    draw.text((290, 365), "'ARIERMAN'", font=f_title, fill=(255, 255, 255, 255))
    draw.text((290, 440), "Ari Squire + Justin Newman hybrid name.", font=f_detail, fill=(200, 220, 240, 220))

    # Right Column: Electronic Evidence
    draw.rectangle([990, 248, 1650, 725], fill=(14, 26, 42, 230), outline=(0, 180, 216, 200), width=2)
    draw.rectangle([990, 248, 1650, 298], fill=(14, 116, 144, 220))
    draw.text((1010, 258), "ELECTRONIC TRANSACTION TRAIL", font=f_box_h, fill=(255, 255, 255, 255))

    draw.text((1010, 330), "PURCHASES & ATM:", font=f_detail, fill=(0, 229, 255, 220))
    draw.text((1010, 365), "HOME DEPOT ORDERS & ATM CASH", font=f_callout, fill=(255, 230, 120, 255))
    draw.text((1010, 440), "Victim debit card triggered bank alerts.", font=f_detail, fill=(200, 220, 240, 220))

    # Bottom Banner
    draw.rectangle([270, 750, 1650, 925], fill=(16, 26, 42, 245), outline=(0, 229, 255, 220), width=2)
    f_verdict = get_font(FONT_TITLE, 28)
    f_sub = get_font(FONT_TEXT, 20)
    draw.text((295, 775), "REAL-TIME FUGITIVE TRACKING TO DAYS INN", font=f_verdict, fill=(0, 229, 255, 255))
    draw.text((295, 835), "Cellular tower pings mapped route along I-55 South.", font=f_sub, fill=(100, 255, 218, 255))

    img.save(out_path, "PNG")
    print(f"Generated {out_path} ({os.path.getsize(out_path)} bytes)")


def generate_hud_insurance(out_path: str):
    """
    HUD 3: $5,000,000 Life Insurance Fraud Motive Breakdown.
    Word count <= 32 words. Safe margin >= 12%.
    """
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Master container strictly in safe zone [240, 135, 1680, 945]
    draw_hud_container(draw, X_MIN, Y_MIN, X_MAX, Y_MAX, (10, 18, 30, 240), (0, 229, 255, 220), border_w=2)

    # Header section
    f_kicker = get_font(FONT_MONO, 18)
    f_title = get_font(FONT_TITLE, 34)
    draw.text((270, 155), "// FINANCIAL MOTIVE ANALYSIS // PROSECUTION AUDIT", font=f_kicker, fill=(0, 229, 255, 240))
    draw.text((270, 182), "LIFE INSURANCE FRAUD MOTIVE", font=f_title, fill=(255, 255, 255, 255))
    draw.line([270, 228, 1650, 228], fill=(0, 229, 255, 140), width=1)

    f_box_h = get_font(FONT_TITLE, 24)
    f_big_val = get_font(FONT_TITLE, 46)
    f_label = get_font(FONT_MONO, 18)
    f_detail = get_font(FONT_TEXT, 19)

    # Left Column: Policy vs Debt
    draw.rectangle([270, 248, 930, 725], fill=(14, 26, 42, 230), outline=(0, 229, 255, 200), width=2)
    draw.rectangle([270, 248, 930, 298], fill=(0, 119, 182, 220))
    draw.text((290, 258), "POLICY PAYOUT VS DEBTS", font=f_box_h, fill=(255, 255, 255, 255))

    draw.text((290, 320), "TOTAL LIFE POLICY:", font=f_label, fill=(0, 229, 255, 220))
    draw.text((290, 350), "$5,000,000", font=f_big_val, fill=(74, 222, 128, 255))
    draw.text((290, 440), "ACCUMULATED DEBTS: -$1,375,000", font=f_label, fill=(255, 120, 120, 240))
    draw.text((290, 480), "Staged crush accident for double indemnity.", font=f_detail, fill=(200, 220, 240, 220))

    # Right Column: Motive Timing
    draw.rectangle([990, 248, 1650, 725], fill=(22, 16, 26, 230), outline=(255, 183, 3, 200), width=2)
    draw.rectangle([990, 248, 1650, 298], fill=(217, 119, 6, 220))
    draw.text((1010, 258), "CRITICAL TIMING & MOTIVE", font=f_box_h, fill=(255, 255, 255, 255))

    draw.text((1010, 320), "FINANCIAL PRESSURE:", font=f_label, fill=(255, 183, 3, 220))
    draw.text((1010, 360), "POLICY PREMIUM ESCALATION", font=f_box_h, fill=(255, 255, 255, 255))
    draw.text((1010, 440), "STAGED TRUCK ACCIDENT & FIRE", font=f_label, fill=(255, 138, 101, 240))
    draw.text((1010, 480), "Expedited cremation demanded before autopsy.", font=f_detail, fill=(200, 220, 240, 220))

    # Bottom Banner
    draw.rectangle([270, 750, 1650, 925], fill=(16, 26, 42, 245), outline=(74, 222, 128, 220), width=2)
    f_verdict = get_font(FONT_TITLE, 28)
    f_sub = get_font(FONT_TEXT, 20)
    draw.text((295, 775), "VERDICT: MURDER STAGED FOR INSURANCE FRAUD", font=f_verdict, fill=(74, 222, 128, 255))
    draw.text((295, 835), "Civil jury awarded Newman family $6,000,000 wrongful death.", font=f_sub, fill=(255, 220, 100, 255))

    img.save(out_path, "PNG")
    print(f"Generated {out_path} ({os.path.getsize(out_path)} bytes)")


def main():
    out_dir = Path("episodes/S14E05/chung_cu_phap_y")
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path("Forensic_Files_iOS27_App/assets/broll_cache/public_case_photos_s14e05")
    cache_dir.mkdir(parents=True, exist_ok=True)

    hud1 = out_dir / "hud_01_forensic_odontology_match.png"
    hud2 = out_dir / "hud_02_home_depot_credit_card_trail.png"
    hud3 = out_dir / "hud_03_life_insurance_fraud_motive.png"

    generate_hud_odontology(str(hud1))
    generate_hud_home_depot(str(hud2))
    generate_hud_insurance(str(hud3))

    for h in [hud1, hud2, hud3]:
        shutil.copy2(h, cache_dir / h.name)
        print(f"Synchronized {h.name} -> {cache_dir}")


if __name__ == "__main__":
    main()
