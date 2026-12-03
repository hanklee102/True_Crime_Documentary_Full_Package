"""
Reusable generator for @AmericanMonster-h7y style 1280x720 thumbnails:
- Single full-bleed 16:9 (or pillarboxed 3:4) real victim portrait (zero AI watermark)
- Top-left [0:235, 0:365]: Diagonal crimson red paint-brush 'NEW' badge
- Top-right [0:175, 930:1280]: 3D metallic gold balloon '2026' badge
- Bottom-left [520:715, 35:910]: 'FORENSIC | FILES' gradient logo with soft drop shadow
"""
import os
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

BRAND_DIR = os.path.dirname(os.path.abspath(__file__))
OVERLAY_NPZ = os.path.join(BRAND_DIR, "american_monster_2026_overlays.npz")


def render_american_monster_thumbnail(
    portrait_img: Image.Image,
    out_path: str,
    contrast: float = 1.12,
    color: float = 1.06,
    sharpness: float = 1.30,
) -> str:
    z = np.load(OVERLAY_NPZ)
    tl_rgb, tl_alpha = z["tl_rgb"], z["tl_alpha"]
    tr_rgb, tr_alpha, tr_shadow = z["tr_rgb"], z["tr_alpha"], z["tr_shadow"]
    logo_rgb, glyph_mask, shadow_alpha = z["logo_rgb"], z["glyph_mask"], z["logo_shadow"]

    base = portrait_img.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    if contrast != 1.0:
        base = ImageEnhance.Contrast(base).enhance(contrast)
    if color != 1.0:
        base = ImageEnhance.Color(base).enhance(color)
    if sharpness != 1.0:
        base = ImageEnhance.Sharpness(base).enhance(sharpness)

    base_arr = np.array(base, dtype=np.float32)

    # Subtle bottom dark gradient behind FORENSIC | FILES
    yy, _ = np.mgrid[0:720, 0:1280]
    v_bot = np.clip((yy - 480) / (720 - 480), 0, 1) ** 1.4 * 0.65
    base_arr = base_arr * (1.0 - v_bot[..., None])

    # 1. Top-Left NEW brush
    tl_sh_img = Image.fromarray((tl_alpha * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4.5))
    a_tl_sh = (np.array(tl_sh_img, dtype=np.float32) / 255.0 * 0.60)[..., None]
    a_tl = tl_alpha[..., None]
    base_arr[0:235, 0:365] = (1.0 - a_tl_sh) * base_arr[0:235, 0:365]
    base_arr[0:235, 0:365] = a_tl * tl_rgb + (1.0 - a_tl) * base_arr[0:235, 0:365]

    # 2. Top-Right 2026 3D gold balloon
    a_tr = tr_alpha[..., None]
    a_tr_sh = tr_shadow[..., None]
    base_arr[0:175, 930:1280] = (1.0 - a_tr_sh) * base_arr[0:175, 930:1280]
    base_arr[0:175, 930:1280] = a_tr * tr_rgb + (1.0 - a_tr) * base_arr[0:175, 930:1280]

    # 3. Bottom-Left FORENSIC | FILES
    a_lg_sh = shadow_alpha[..., None]
    a_lg = glyph_mask[..., None]
    base_arr[520:715, 35:910] = (1.0 - a_lg_sh) * base_arr[520:715, 35:910]
    base_arr[520:715, 35:910] = a_lg * logo_rgb + (1.0 - a_lg) * base_arr[520:715, 35:910]

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    Image.fromarray(np.clip(base_arr, 0, 255).astype(np.uint8)).save(
        out_path, "JPEG", quality=95, optimize=True
    )
    return out_path
