"@'
import os, sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

cv2.setNumThreads(2)

PKG_ROOT = Path(r"d:\True_Crime_Documentary_Full_Package")
ART_DIR = Path(r"C:\Users\hanh\.gemini\antigravity\brain\4f9fa5f9-e494-486b-83b0-dd01fec24b86")
sys.path.insert(0, str(PKG_ROOT / "channel_branding_niedergrayson"))

from build_true_crime_ctr_thumbnail import _get_brand_overlays_npz, _strip_gemini_star_bgr

def load_font(paths, size):
    for p in paths:
        if os.path.isfile(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

FONT_IMPACT = [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
FONT_BOLD = [r"C:\Windows\Fonts\arialbd.ttf"]

def apply_v4_brand_overlays(rgb_arr: np.ndarray, logo_scale: float = 0.78) -> Image.Image:
    """Apply exact original V4 2026 gold 3D + compact FORENSIC|FILES logo."""
    ov = _get_brand_overlays_npz()
    out = rgb_arr.astype(np.float32).copy()
    H, W = out.shape[:2]

    # 1. Top-right 2026 gold 3D at exact V4 coordinates [930..1280, 0..175]
    tr_rgb = ov["tr_rgb"].astype(np.float32)
    tr_a = ov["tr_alpha"].astype(np.float32)[..., None]
    tr_sh = ov["tr_shadow"].astype(np.float32)[..., None]
    th, tw = tr_rgb.shape[:2]
    rx1, ry1 = W - tw, 0
    roi = out[ry1:ry1+th, rx1:rx1+tw]
    roi = roi * (1.0 - tr_sh * 0.75)
    roi = roi * (1.0 - tr_a) + tr_rgb * tr_a
    out[ry1:ry1+th, rx1:rx1+tw] = roi

    # 2. Bottom-left FORENSIC | FILES (scaled to 0.78x -> 682x152 at [30..712, 558..710] for generous hook room!)
    lg_rgb = ov["logo_rgb"]
    lg_a = ov["glyph_mask"]
    lg_sh = ov["logo_shadow"]
    nh, nw = int(round(lg_rgb.shape[0] * logo_scale)), int(round(lg_rgb.shape[1] * logo_scale))
    lg_rgb = cv2.resize(lg_rgb, (nw, nh), interpolation=cv2.INTER_AREA).astype(np.float32)
    lg_a = cv2.resize(lg_a, (nw, nh), interpolation=cv2.INTER_AREA).astype(np.float32
<truncated 6256 bytes>