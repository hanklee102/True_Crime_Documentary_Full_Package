@'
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
    lg_a = cv2.resize(lg_a, (nw, nh), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None]
    lg_sh = cv2.resize(lg_sh, (nw, nh), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None]
    lx1, ly1 = 28, H - nh - 10
    roi2 = out[ly1:ly1+nh, lx1:lx1+nw]
    roi2 = roi2 * (1.0 - lg_sh * 0.85)
    roi2 = roi2 * (1.0 - lg_a) + lg_rgb * lg_a
    out[ly1:ly1+nh, lx1:lx1+nw] = roi2

    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")

def render_v4_hook_upgraded(base_path: Path, hook_segments: list, font_px: int, pill_x: int, pill_y: int, out_path: Path):
    im = Image.open(base_path).convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS)
    bgr = _strip_gemini_star_bgr(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR))
    rgb_clean = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    # Apply exact original V4 2026 gold + FORENSIC|FILES logo
    base = apply_v4_brand_overlays(rgb_clean, logo_scale=0.78).convert("RGBA")
    W, H = 1280, 720

    # Upgraded Mobile-Bold Crimson Editorial Slash Hook (+50% larger than old 45px pill!)
    S = 2
    ov = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    f_hook = load_font(FONT_IMPACT, font_px * S)
    tmp = Image.new("RGBA", (W * S, 240 * S), (0, 0, 0, 0))
    tdr = ImageDraw.Draw(tmp)
    cx, cy = 80 * S, 50 * S
    for seg_txt, seg_col in hook_segments:
        for ch in seg_txt:
            tdr.text((cx + 3 * S, cy + 4 * S), ch, fill=(35, 0, 5, 225), font=f_hook)
            tdr.text((cx, cy), ch, fill=seg_col, font=f_hook)
            cx += int(tdr.textlength(ch, font=f_hook)) + 2 * S

    t_arr = np.asarray(tmp)
    ys_ink, xs_ink = np.where(t_arr[:, :, 3] > 140)
    ink_crop = tmp.crop((int(xs_ink.min()), int(ys_ink.min()), int(xs_ink.max()) + 1, int(ys_ink.max()) + 1))
    iw, ih = ink_crop.size

    pad_x, pad_y = 28 * S, 16 * S
    skew = 14 * S
    bw, bh = iw + 2 * pad_x + skew, ih + 2 * pad_y
    banner = Image.new("RGBA", (bw + 50 * S, bh + 50 * S), (0, 0, 0, 0))
    bx, by = 25 * S, 25 * S
    slash_poly = [(bx + skew, by), (bx + bw, by), (bx + bw - skew, by + bh), (bx, by + bh)]

    bsh = Image.new("RGBA", banner.size, (0, 0, 0, 0))
    ImageDraw.Draw(bsh).polygon([(x + 4 * S, y + 7 * S) for x, y in slash_poly], fill=(0, 0, 0, 205))
    banner = Image.alpha_composite(banner, bsh.filter(ImageFilter.GaussianBlur(radius=8 * S)))

    bdr = ImageDraw.Draw(banner)
    bdr.polygon(slash_poly, fill=(214, 12, 26, 255))
    edge_poly = [(bx + skew, by), (bx + skew + 11 * S, by), (bx + 11 * S, by + bh), (bx, by + bh)]
    bdr.polygon(edge_poly, fill=(255, 214, 38, 255))
    banner.alpha_composite(ink_crop, (bx + skew // 2 + pad_x + 4 * S, by + pad_y))
    banner_rot = banner.rotate(1.2, resample=Image.Resampling.BICUBIC, expand=True)

    paste_x = pill_x * S
    paste_y = pill_y * S - banner_rot.height // 2
    ov.alpha_composite(banner_rot, (paste_x, paste_y))

    final = Image.alpha_composite(base, ov.resize((W, H), Image.Resampling.LANCZOS)).convert("RGB")
    final.save(out_path, quality=95)
    print("SAVED:", out_path)

render_v4_hook_upgraded(
    ART_DIR / "ai_s13e01_concept_a_base_1794805540219.jpg",
    [("$100K ", (255, 224, 52, 255)), ("BETRAYAL", (255, 255, 255, 255))],
    64,
    22,
    492,
    ART_DIR / "v4_hook_upgraded_s13e01_hs03.jpg",
)
render_v4_hook_upgraded(
    ART_DIR / "ai_s13e02_base_clean_1794808476792.jpg",
    [("NOT A BUYER", (255, 255, 255, 255))],
    68,
    22,
    492,
    ART_DIR / "v4_hook_upgraded_s13e02_kvaz.jpg",
)

# Build Before/After + Mobile 296px Comparison Board
cur_1 = ART_DIR / "scratch" / "thumb_research" / "hs03GG3gtY8.jpg"
cur_2 = ART_DIR / "scratch" / "thumb_research" / "KvAZabQokRQ.jpg"
new_1 = ART_DIR / "v4_hook_upgraded_s13e01_hs03.jpg"
new_2 = ART_DIR / "v4_hook_upgraded_s13e02_kvaz.jpg"

cw, ch = 620, 349
pad = 24
hdr_h, lbl_h = 66, 38
mw, mh = 296, 167
W = 2 * cw + 3 * pad
H = hdr_h + 2 * (ch + lbl_h + pad) + 44 + mh + 36 + pad
canvas = Image.new("RGB", (W, H), (14, 15, 19))
dr = ImageDraw.Draw(canvas)
f_h = load_font(FONT_BOLD, 24)
f_l = load_font(FONT_BOLD, 16)
f_ts = load_font(FONT_BOLD, 15)
f_ts_s = load_font(FONT_BOLD, 12)
dr.text((pad, 16), "GIU NGUYEN V4 GOC + NANG CAP CHU HOOK LON (+50%) & KICH TINH HON", fill=(255, 216, 60), font=f_h)

items = [
    (cur_1, "Video 1 - V4 CU (HIS FATAL SLIP - 45px, CTR 3.2%)", "2:00:16", (255, 140, 125)),
    (new_1, "Video 1 - V4 NANG CAP HOOK ($100K BETRAYAL - 64px)", "2:00:16", (115, 255, 150)),
    (cur_2, "Video 2 - V4 CU (CAUGHT BY DNA - 45px, CTR 3.5%)", "2:00:29", (255, 140, 125)),
    (new_2, "Video 2 - V4 NANG CAP HOOK (NOT A BUYER - 68px)", "2:00:29", (115, 255, 150)),
]
for idx, (p, lbl, ts, col) in enumerate(items):
    r, c = divmod(idx, 2)
    x = pad + c * (cw + pad)
    y = hdr_h + r * (ch + lbl_h + pad)
    canvas.paste(Image.open(p).convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS), (x, y))
    dr.rounded_rectangle([x + cw - 74, y + ch - 30, x + cw - 10, y + ch - 8], radius=4, fill=(8, 8, 8))
    dr.text((x + cw - 67, y + ch - 28), ts, fill=(255, 255, 255), font=f_ts)
    dr.text((x + 2, y + ch + 8), lbl, fill=col, font=f_l)

my_hdr = hdr_h + 2 * (ch + lbl_h + pad) + 4
dr.line([(pad, my_hdr - 6), (W - pad, my_hdr - 6)], fill=(60, 64, 74), width=2)
dr.text((pad, my_hdr + 6), "SO SANH DO DOC CHU HOOK TREN MAN HINH MOBILE (296px):", fill=(255, 216, 60), font=f_l)
my = my_hdr + 38
gap_m = (W - 2 * pad - 4 * mw) // 3
m_lbls = ["V1: V4 cu (45px)", "V1: Hook moi (64px)", "V2: V4 cu (45px)", "V2: Hook moi (68px)"]
for idx, (p, _, ts, col) in enumerate(items):
    mx = pad + idx * (mw + gap_m)
    canvas.paste(Image.open(p).convert("RGB").resize((mw, mh), Image.Resampling.LANCZOS), (mx, my))
    dr.rounded_rectangle([mx + mw - 54, my + mh - 22, mx + mw - 6, my + mh - 5], radius=3, fill=(8, 8, 8))
    dr.text((mx + mw - 49, my + mh - 20), ts, fill=(255, 255, 255), font=f_ts_s)
    dr.text((mx + 2, my + mh + 6), m_lbls[idx], fill=col, font=f_l)

board = ART_DIR / "v4_hook_upgraded_comparison_bt40.jpg"
canvas.save(board, quality=94)
print("COMPARISON BOARD SAVED:", board)
'@ | .venv\Scripts\python.exe -X utf8 -