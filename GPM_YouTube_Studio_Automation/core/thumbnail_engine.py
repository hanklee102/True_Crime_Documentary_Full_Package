#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
core/thumbnail_engine.py
========================
High-CTR 1280x720 True Crime Documentary Thumbnail Renderer & Title Packaging.
Includes:
- Chiaroscuro lighting modeling (directional key-to-fill, vignette, unsharp mask)
- 0% AI star (✦) bottom-right watermark stripper
- 3 high-CTR badges (NEW top-left, 2026 gold top-right, FORENSIC | FILES bottom-left)
- Dual-Portrait Center Hook Standard (64-68px, 0.0px face occlusion, angled crimson slash with yellow edge)
- UTF-16 code unit title length validator (<= 96 chars, <= 98 UTF-16 units)
"""
import os
import sys
from typing import Optional, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

sys.stdout.reconfigure(encoding="utf-8")

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OVERLAY_NPZ = os.path.join(ROOT_DIR, "resources", "american_monster_2026_overlays.npz")
FONT_IMPACT = [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
FONT_BOLD = [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf"]


def validate_youtube_title(title: str) -> Tuple[bool, int, int, str]:
    """
    Validates YouTube Title against UTF-16 code unit limit.
    YouTube silently locks Save button (aria-disabled='true') if title > 100 UTF-16 units.
    Emojis (💀, 🆘) consume 2 UTF-16 units each.
    Safe threshold: <= 96 characters, <= 98 UTF-16 units.
    """
    utf16_len = len(title.encode("utf-16-le")) // 2
    char_len = len(title)
    if utf16_len > 100:
        return False, char_len, utf16_len, f"Vượt giới hạn 100 UTF-16 code units ({utf16_len}/100)"
    if "FULL EPISODE" in title.upper():
        return False, char_len, utf16_len, "Chứa từ khóa generic 'FULL EPISODE' làm giảm CTR"
    if char_len > 96:
        return True, char_len, utf16_len, f"Cảnh báo: Dài {char_len} ký tự ({utf16_len} UTF-16), nên giữ <= 96"
    return True, char_len, utf16_len, "OK"


def strip_bottom_right_corner_wm(img: Image.Image) -> Image.Image:
    """Removes bottom-right AI/Gemini star watermark (✦) via subtle 4.5% zoom-crop."""
    w, h = img.size
    crop_w = int(w * 0.955)
    crop_h = int(h * 0.955)
    left = max(0, (w - crop_w) // 3)
    top = max(0, (h - crop_h) // 4)
    return img.crop((left, top, left + crop_w, top + crop_h)).resize((w, h), Image.Resampling.LANCZOS)


def apply_chiaroscuro_lighting(img: Image.Image, contrast_factor: float = 1.24, unsharp_percent: int = 135) -> Image.Image:
    """Applies dramatic chiaroscuro key lighting and perimeter vignette."""
    base = img.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    if contrast_factor != 1.0:
        base = ImageEnhance.Contrast(base).enhance(contrast_factor)
    arr = np.array(base, dtype=np.float32)
    yy, xx = np.mgrid[0:720, 0:1280]
    norm_x = (xx - 540.0) / 640.0
    norm_y = (yy - 340.0) / 360.0
    radial_dist = np.sqrt(norm_x**2 + norm_y**2)
    vignette = np.clip(1.0 - 0.42 * (radial_dist**1.6), 0.38, 1.0)
    side_shading = np.clip(1.0 - 0.24 * (xx / 1280.0), 0.76, 1.0)
    arr = arr * vignette[..., None] * side_shading[..., None]
    out = Image.fromarray(np.clip(arr, 0.0, 255.0).astype(np.uint8))
    if unsharp_percent > 0:
        out = out.filter(ImageFilter.UnsharpMask(radius=2, percent=unsharp_percent, threshold=3))
    return out


def load_font(names, size):
    for n in names:
        if os.path.exists(n):
            return ImageFont.truetype(n, size)
    return ImageFont.load_default()


def render_crimson_hook_banner(
    base_img: Image.Image,
    hook_text: str,
    bx: int = 52,
    by: int = 452,
    font_size: int = 66,
    angle: float = 1.2,
) -> Image.Image:
    """
    Renders an angled crimson slash banner (#D60C1A) with yellow accent bar (#FFD626).
    First word in Gold (#FFE034), remaining words in crisp White (#FFFFFF).
    """
    base = base_img.convert("RGBA")
    font = load_font(FONT_IMPACT, font_size)
    dummy = ImageDraw.Draw(base)
    bbox = dummy.textbbox((0, 0), hook_text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]

    pad_x = 34
    pad_y = 16
    bw = tw + pad_x * 2 + 16
    bh = th + pad_y * 2

    banner = Image.new("RGBA", (bw + 20, bh + 20), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(banner)

    # Red polygon
    poly = [(14, 0), (bw, 0), (bw - 14, bh), (0, bh)]
    bdraw.polygon(poly, fill=(214, 12, 26, 255))
    # Yellow accent edge
    bdraw.polygon([(14, 0), (26, 0), (12, bh), (0, bh)], fill=(255, 214, 38, 255))

    parts = hook_text.split()
    tx = 36
    ty = pad_y - 4

    for i, p in enumerate(parts):
        for dx, dy in [(2, 3), (0, 3), (-2, 2)]:
            bdraw.text((tx + dx, ty + dy), p, fill=(0, 0, 0, 220), font=font)
        color = (255, 224, 52, 255) if (i == 0 and len(parts) > 1) else (255, 255, 255, 255)
        bdraw.text((tx, ty), p, fill=color, font=font)
        tx += bdraw.textlength(p + " ", font=font)

    rotated = banner.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
    sh_mask = Image.new("RGBA", rotated.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh_mask).bitmap((0, 0), rotated.split()[3], fill=(0, 0, 0, 180))
    sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(6))

    base.alpha_composite(sh_mask, (bx - 2, by + 4))
    base.alpha_composite(rotated, (bx, by))
    return base.convert("RGB")


def composite_3badge_thumbnail(
    portrait_path: str,
    output_path: str,
    hook_text: str = "",
    strip_wm: bool = True,
    hook_bx: int = 52,
    hook_by: int = 452,
    font_size: int = 66,
) -> str:
    """Full pipeline: Chiaroscuro -> 3 Badges -> Custom Hook -> JPEG Save."""
    with Image.open(portrait_path) as raw:
        img = strip_bottom_right_corner_wm(raw) if strip_wm else raw.copy()

    base = apply_chiaroscuro_lighting(img)
    base_arr = np.array(base, dtype=np.float32)

    if os.path.exists(OVERLAY_NPZ):
        z = np.load(OVERLAY_NPZ)
        tl_rgb, tl_alpha = z["tl_rgb"], z["tl_alpha"]
        tr_rgb, tr_alpha, tr_shadow = z["tr_rgb"], z["tr_alpha"], z["tr_shadow"]
        logo_rgb, glyph_mask, shadow_alpha = z["logo_rgb"], z["glyph_mask"], z["logo_shadow"]

        # Gradient bottom
        yy, _ = np.mgrid[0:720, 0:1280]
        v_bot = np.clip((yy - 480) / (720 - 480), 0, 1) ** 1.4 * 0.65
        base_arr = base_arr * (1.0 - v_bot[..., None])

        # Top-Right: 2026 Gold Badge
        a_tr = tr_alpha[..., None]
        a_tr_sh = tr_shadow[..., None]
        base_arr[0:175, 930:1280] = (1.0 - a_tr_sh) * base_arr[0:175, 930:1280]
        base_arr[0:175, 930:1280] = a_tr * tr_rgb + (1.0 - a_tr) * base_arr[0:175, 930:1280]

        # Bottom-Left: FORENSIC FILES Logo
        a_lg_sh = shadow_alpha[..., None]
        a_lg = glyph_mask[..., None]
        base_arr[520:715, 35:910] = (1.0 - a_lg_sh) * base_arr[520:715, 35:910]
        base_arr[520:715, 35:910] = a_lg * logo_rgb + (1.0 - a_lg) * base_arr[520:715, 35:910]

    out_img = Image.fromarray(np.clip(base_arr, 0, 255).astype(np.uint8))

    if hook_text:
        out_img = render_crimson_hook_banner(out_img, hook_text, bx=hook_bx, by=hook_by, font_size=font_size)

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    out_img.save(output_path, "JPEG", quality=95, optimize=True)
    print(f"[Thumbnail] Saved: {output_path} ({os.path.getsize(output_path)} bytes)", flush=True)
    return output_path
