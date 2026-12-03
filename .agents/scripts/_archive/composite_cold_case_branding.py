import os
import sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageFilter

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
OUT_DIR = PKG_ROOT / "channel_branding_cold_case"
os.makedirs(OUT_DIR, exist_ok=True)

FONT_IMPACT = [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
FONT_BOLD = [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf"]

def load_font(names, size):
    for n in names:
        if os.path.exists(n):
            return ImageFont.truetype(n, size)
    return ImageFont.load_default()

def build_avatar(raw_path: str, out_path: str):
    src = Image.open(raw_path).convert("RGB")
    w, h = src.size
    # Center crop square
    sz = min(w, h)
    x1 = (w - sz) // 2
    y1 = (h - sz) // 2
    sq = src.crop((x1, y1, x1 + sz, y1 + sz)).resize((1024, 1024), Image.Resampling.LANCZOS)
    sq = ImageEnhance.Contrast(sq).enhance(1.12)
    sq = ImageEnhance.Color(sq).enhance(1.08)
    sq = sq.filter(ImageFilter.UnsharpMask(radius=1.8, percent=130, threshold=3))

    # Add circular vignette & dark edge so it crops into circle cleanly
    mask = Image.new("L", (1024, 1024), 0)
    ImageDraw.Draw(mask).ellipse((24, 24, 1000, 1000), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(12))

    # Black backdrop
    bg = Image.new("RGB", (1024, 1024), (8, 9, 12))
    final = Image.composite(sq, bg, mask)

    # Optional subtle text or emblem enhancement
    final.save(out_path, quality=95)
    print(f"Saved Avatar: {out_path} ({os.path.getsize(out_path)} bytes)")

def build_banner(raw_path: str, out_path: str):
    # YouTube Banner: 2560 x 1440
    # Safe zone (Desktop & Mobile): Center 1235 x 338 (x = 663..1897, y = 551..889)
    src = Image.open(raw_path).convert("RGB").resize((2560, 1440), Image.Resampling.LANCZOS)
    src = ImageEnhance.Contrast(src).enhance(1.10)
    arr = np.array(src, dtype=np.float32)

    # Darken background to guarantee text pop
    # Darken center safe zone slightly with atmospheric gradient
    yy, xx = np.mgrid[0:1440, 0:2560]
    center_y_mask = np.clip(1.0 - np.exp(-((yy - 720.0) / 220.0) ** 2) * 0.45, 0.55, 1.0)
    arr = arr * center_y_mask[..., None]
    base = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    draw = ImageDraw.Draw(base)
    f_title = load_font(FONT_IMPACT, 108)
    f_sub = load_font(FONT_BOLD, 36)
    f_badge = load_font(FONT_IMPACT, 32)
    f_footer = load_font(FONT_BOLD, 28)

    cx, cy = 1280, 720

    # Draw Yellow Police / Crime Scene Tape behind title
    tape_h = 48
    tape_y = cy - 145
    tape_poly = [(0, tape_y + 10), (2560, tape_y - 15), (2560, tape_y + tape_h - 15), (0, tape_y + tape_h + 10)]
    t_sh = Image.new("RGBA", (2560, 1440), (0, 0, 0, 0))
    ImageDraw.Draw(t_sh).polygon([(x, y + 6) for x, y in tape_poly], fill=(0, 0, 0, 180))
    t_sh = t_sh.filter(ImageFilter.GaussianBlur(6))
    base = Image.alpha_composite(base.convert("RGBA"), t_sh).convert("RGB")
    draw = ImageDraw.Draw(base)

    draw.polygon(tape_poly, fill=(245, 195, 25))
    # Tape black diagonal stripes
    for sx in range(-200, 2800, 70):
        stripe = [(sx, tape_y + 12), (sx + 30, tape_y + 12), (sx + 15, tape_y + tape_h + 8), (sx - 15, tape_y + tape_h + 8)]
        draw.polygon(stripe, fill=(25, 25, 28))

    # Tape text
    draw.text((cx - 320, tape_y + 8), "★ CRIME SCENE INVESTIGATION • FORENSIC ARCHIVE ★", fill=(25, 25, 28), font=f_badge)

    # Title: COLD CASE DETECTIVE
    t1 = "COLD CASE DETECTIVE"
    # Shadow
    for dx, dy in [(4, 6), (2, 4), (-2, 4), (0, 6)]:
        draw.text((cx - draw.textlength(t1, font=f_title)//2 + dx, cy - 70 + dy), t1, fill=(10, 12, 16), font=f_title)
    # Bevel / Gold
    draw.text((cx - draw.textlength(t1, font=f_title)//2, cy - 70), t1, fill=(255, 255, 255), font=f_title)

    # Red Accent Pill below title
    sub = "UNSOLVED HOMICIDES • FORENSIC SCIENCE • 24/7 MARATHON"
    sub_w = draw.textlength(sub, font=f_sub)
    pill_x1 = int(cx - sub_w // 2 - 24)
    pill_x2 = int(cx + sub_w // 2 + 24)
    pill_y1 = cy + 48
    pill_y2 = pill_y1 + 52
    draw.rounded_rectangle((pill_x1, pill_y1, pill_x2, pill_y2), radius=10, fill=(195, 18, 28))
    draw.rounded_rectangle((pill_x1, pill_y1, pill_x2, pill_y2), radius=10, outline=(255, 214, 38), width=2)
    draw.text((cx - sub_w // 2, pill_y1 + 8), sub, fill=(255, 255, 255), font=f_sub)

    # Footer note
    ftr = "DNA SEROLOGY • MICROSCOPY • BALLISTICS • DOCUMENTARY MARATHON"
    ftr_w = draw.textlength(ftr, font=f_footer)
    draw.text((cx - ftr_w // 2, cy + 115), ftr, fill=(220, 222, 230), font=f_footer)

    base.save(out_path, quality=95)
    print(f"Saved Banner: {out_path} ({os.path.getsize(out_path)} bytes)")

if __name__ == "__main__":
    raw_av = sys.argv[1]
    raw_bn = sys.argv[2]
    out_av = sys.argv[3]
    out_bn = sys.argv[4]
    build_avatar(raw_av, out_av)
    build_banner(raw_bn, out_bn)
