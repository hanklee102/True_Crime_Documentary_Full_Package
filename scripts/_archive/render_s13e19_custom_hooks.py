import os
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

FONT_IMPACT = [r"C:\Windows\Fonts\impact.ttf", r"C:\Windows\Fonts\arialbd.ttf"]

def load_font(size):
    for f in FONT_IMPACT:
        if os.path.exists(f):
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()

def render_hook_banner(base_img_path, hook_text, out_path, font_size=68):
    base = Image.open(base_img_path).convert("RGBA")
    w, h = base.size
    
    font = load_font(font_size)
    
    # Measure text
    dummy_draw = ImageDraw.Draw(base)
    bbox = dummy_draw.textbbox((0, 0), hook_text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    
    pad_x = 36
    pad_y = 16
    bw = tw + pad_x * 2 + 16 # extra for yellow edge
    bh = th + pad_y * 2
    
    # Position: around x=50, y=455 (matching S13E01 $100K BETRAYAL)
    bx = 52
    by = 460
    
    # Create banner overlay with 1.2 degree angle
    banner = Image.new("RGBA", (bw + 20, bh + 20), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(banner)
    
    # Crimson slash polygon
    poly = [(14, 0), (bw, 0), (bw - 14, bh), (0, bh)]
    bdraw.polygon(poly, fill=(214, 12, 26, 255)) # Crimson #D60C1A
    
    # Yellow accent bar on left edge
    yellow_poly = [(0, 0), (14, 0), (0, bh), (-14, bh)]
    # adjust yellow bar
    y_bar = [(0, 0), (16, 0), (2, bh), (-14, bh)]
    bdraw.polygon([(14, 0), (26, 0), (12, bh), (0, bh)], fill=(255, 214, 38, 255)) # Yellow #FFD626
    
    # Draw text
    # If text has multiple words, e.g. "2 TINY" in gold, "SEEDS" in white
    parts = hook_text.split()
    tx = 36
    ty = pad_y - 4
    
    for i, p in enumerate(parts):
        # Shadow
        for dx, dy in [(2, 3), (0, 3), (-2, 2)]:
            bdraw.text((tx + dx, ty + dy), p, fill=(0, 0, 0, 220), font=font)
        # Main text
        if i == 0 and len(parts) > 1:
            color = (255, 224, 52, 255) # Gold #FFE034
        else:
            color = (255, 255, 255, 255) # White
        bdraw.text((tx, ty), p, fill=color, font=font)
        tx += bdraw.textlength(p + " ", font=font)
        
    # Rotate banner by 1.2 degrees
    rotated = banner.rotate(1.2, expand=True, resample=Image.Resampling.BICUBIC)
    
    # Shadow for the whole banner
    sh_mask = Image.new("RGBA", rotated.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh_mask).bitmap((0, 0), rotated.split()[3], fill=(0, 0, 0, 180))
    sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(6))
    
    # Composite
    base.alpha_composite(sh_mask, (bx - 2, by + 4))
    base.alpha_composite(rotated, (bx, by))
    
    # Add Top-Left "NEW" badge if not present
    # Check top-left corner
    out_rgb = base.convert("RGB")
    out_rgb.save(out_path, quality=95)
    print(f"Saved: {out_path} ({tw}x{th})")

if __name__ == "__main__":
    src = r"D:\True_Crime_Documentary_Full_Package\episodes\S13E19\thanh_pham_kiem_dinh\s13e19_youtube_thumbnail_1280x720.jpg"
    out1 = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\thumbnails\Cold_Case_01_S13E19_hook_option1.jpg"
    out2 = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\thumbnails\Cold_Case_01_S13E19_hook_option2.jpg"
    out3 = r"D:\True_Crime_Documentary_Full_Package\channels\Cold_Case_Detective_TV\thumbnails\Cold_Case_01_S13E19_hook_option3.jpg"
    
    render_hook_banner(src, "VANISHED JULY 4TH", out1, font_size=68)
    render_hook_banner(src, "2 TINY SEEDS", out2, font_size=72)
    render_hook_banner(src, "9-YEAR-OLD VANISHED", out3, font_size=66)
