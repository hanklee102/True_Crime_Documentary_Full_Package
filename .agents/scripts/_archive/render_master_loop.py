"""
Master Loop Ken Burns Engine for True Crime Documentary Tail Video (Phương Án 1).
Produces a 75–105s seamless master loop video (master_loop_s29e09.mp4) from 6–8 authentic archival case photos
with zero-jitter sub-pixel OpenCV warpAffine (float32 + cv2.INTER_CUBIC), blurred sidebars, subtle film grain/vignette,
FORENSIC | FILES badge, and seamless cyclic crossfading for ultra-fast FFmpeg -stream_loop -1 concatenation.
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

# Canvas standards
CANVAS_W = 1920
CANVAS_H = 1080
FPS = 30.0

# Base canvas dimensions (1.10x canvas to guarantee 1:1 pixel sampling at max zoom)
BASE_W = 2112
BASE_H = 1188

DEFAULT_PHOTO_STRIDE = 13.0    # 13.0s stride per photo (8 photos * 13.0s = 104.0s)
DEFAULT_CROSSFADE_SEC = 1.0    # 1.0s (30 frames) smooth crossfade
MIN_ZOOM = 1.00
MAX_ZOOM = 1.10

OVERLAY_NPZ = Path("d:/True_Crime_Documentary_Full_Package/channel_branding_niedergrayson/american_monster_2026_overlays.npz")
DEFAULT_PHOTOS_DIR = Path("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/s29e09/archival_photos")
DEFAULT_CLEAN_AUDIO = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/s29e09_clean_narrative_norm145.wav")
FALLBACK_AUDIO_WAV = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/s29e09_clean_narrative.wav")
DEFAULT_OUTPUT_LOOP = Path("d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/master_loop_s29e09.mp4")
DEFAULT_FINAL_OUTPUT = Path("d:/True_Crime_Documentary_Full_Package/output_paula_zahn_tail/Paula_Zahn_Tail_Sample_S29E09.mp4")


def build_base_canvas(
    img: np.ndarray,
    base_w: int = BASE_W,
    base_h: int = BASE_H,
) -> np.ndarray:
    """
    Constructs a pristine 2112x1188 base canvas from an input photograph:
    - If photo aspect ratio < 1.70 (vertical portrait, square, or 4:3):
      Creates a darkened Gaussian blurred background with the sharp portrait centered
      and bordered by subtle soft drop shadows.
    - If photo aspect ratio >= 1.70 (landscape 16:9):
      Scales and crops with upper-focal priority to preserve key faces.
    """
    h_in, w_in = img.shape[:2]
    aspect_in = w_in / float(h_in)

    if aspect_in < 1.70:
        # 1. Background layer: cover entire canvas and blur heavily
        scale_bg = max(base_w / float(w_in), base_h / float(h_in))
        bg_w = int(round(w_in * scale_bg))
        bg_h = int(round(h_in * scale_bg))
        bg = cv2.resize(img, (bg_w, bg_h), interpolation=cv2.INTER_LINEAR)
        # Center-crop to base_w x base_h
        y_bg = (bg_h - base_h) // 2
        x_bg = (bg_w - base_w) // 2
        bg = bg[y_bg:y_bg + base_h, x_bg:x_bg + base_w]
        # Gaussian blur + darkening factor (0.60)
        bg = cv2.GaussianBlur(bg, (61, 61), 28.0)
        bg = (bg.astype(np.float32) * 0.60).astype(np.uint8)

        # 2. Foreground layer: fit height exactly
        scale_fg = base_h / float(h_in)
        fg_w = int(round(w_in * scale_fg))
        fg = cv2.resize(img, (fg_w, base_h), interpolation=cv2.INTER_LANCZOS4)
        x_fg = (base_w - fg_w) // 2

        # 3. Soft drop shadow borders at left and right edges
        canvas = bg.copy()
        shadow_w = 20
        for i in range(shadow_w):
            factor = (i / float(shadow_w)) ** 1.4
            if x_fg - shadow_w + i >= 0:
                canvas[:, x_fg - shadow_w + i] = (
                    canvas[:, x_fg - shadow_w + i].astype(np.float32) * factor
                ).astype(np.uint8)
            if x_fg + fg_w + shadow_w - 1 - i < base_w:
                canvas[:, x_fg + fg_w + shadow_w - 1 - i] = (
                    canvas[:, x_fg + fg_w + shadow_w - 1 - i].astype(np.float32) * factor
                ).astype(np.uint8)

        # Place sharp foreground
        canvas[:, x_fg:x_fg + fg_w] = fg
        return canvas

    else:
        # Landscape photo: scale to fill and crop with upper-focal priority
        scale = max(base_w / float(w_in), base_h / float(h_in))
        scaled_w = int(round(w_in * scale))
        scaled_h = int(round(h_in * scale))
        scaled = cv2.resize(img, (scaled_w, scaled_h), interpolation=cv2.INTER_LANCZOS4)
        # Upper-focal crop (y0 = 0.20 * excess_h)
        y0 = int(round(0.20 * (scaled_h - base_h)))
        y0 = max(0, min(y0, scaled_h - base_h))
        x0 = (scaled_w - base_w) // 2
        return scaled[y0:y0 + base_h, x0:x0 + base_w]


def render_ken_burns_frame(
    base_canvas: np.ndarray,
    zoom_scale: float,
    base_w: int = BASE_W,
    base_h: int = BASE_H,
    out_w: int = CANVAS_W,
    out_h: int = CANVAS_H,
) -> np.ndarray:
    """
    Renders an exact 1920x1080 frame with sub-pixel float32 affine transformation.
    Zero integer-rounding jitter is guaranteed by cv2.warpAffine with float32 coordinates
    and cv2.INTER_CUBIC interpolation.
    """
    sample_w = base_w / float(zoom_scale)
    sample_h = base_h / float(zoom_scale)

    x0 = (base_w - sample_w) / 2.0
    # Slightly higher vertical center (0.45 from top) for portraits
    y0 = 0.45 * (base_h - sample_h)

    src_pts = np.float32([
        [x0, y0],
        [x0 + sample_w, y0],
        [x0, y0 + sample_h],
    ])
    dst_pts = np.float32([
        [0.0, 0.0],
        [float(out_w), 0.0],
        [0.0, float(out_h)],
    ])
    M = cv2.getAffineTransform(src_pts, dst_pts)
    return cv2.warpAffine(
        base_canvas,
        M,
        (out_w, out_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REFLECT,
    )


class AestheticOverlayEngine:
    """
    Applies high-speed aesthetic overlays matching @AmericanMonster-h7y:
    - Pre-computed 30-frame cyclic subtle film grain (sigma = 3.0).
    - Pre-computed subtle vignette & scanline mask.
    - Subtle bottom dark gradient for badge contrast.
    - True-Crime 'FORENSIC | FILES' gradient badge with soft drop shadow at bottom-left.
    Execution speed: < 4ms per 1080p frame (250+ fps).
    """

    def __init__(self, overlay_npz_path: Path = OVERLAY_NPZ) -> None:
        # 1. Pre-generate 30-frame cyclic film grain buffer
        np.random.seed(42)
        self.grain_buffer = np.random.normal(0, 3.0, (30, CANVAS_H, CANVAS_W, 1)).astype(np.float32)

        # 2. Pre-generate vignette and scanline mask
        yy, xx = np.mgrid[0:CANVAS_H, 0:CANVAS_W]
        dist = np.sqrt(((xx - CANVAS_W / 2.0) / (CANVAS_W / 2.0)) ** 2 + ((yy - CANVAS_H / 2.0) / (CANVAS_H / 2.0)) ** 2)
        vignette = np.clip(1.0 - 0.12 * np.maximum(dist - 0.55, 0.0) ** 1.4, 0.86, 1.0).astype(np.float32)
        # 1% subtle scanline variation
        scanlines = (1.0 - 0.012 * (yy % 2 == 0).astype(np.float32))[..., None]
        self.vignette_mask = (vignette[..., None] * scanlines).astype(np.float32)

        # 3. Bottom gradient mask
        v_bot = (np.clip((yy - 760.0) / (CANVAS_H - 760.0), 0.0, 1.0) ** 1.4 * 0.52).astype(np.float32)[..., None]
        self.bottom_gradient = v_bot

        # 4. Load & scale FORENSIC | FILES logo
        self.has_logo = False
        if overlay_npz_path.exists():
            z = np.load(overlay_npz_path)
            logo_rgb = z["logo_rgb"]
            glyph_mask = z["glyph_mask"]
            logo_shadow = z["logo_shadow"]

            logo_bgr = cv2.cvtColor(logo_rgb.astype(np.uint8), cv2.COLOR_RGB2BGR).astype(np.float32)

            # Scale to 0.75x: 656x146
            target_h = int(round(195 * 0.75))
            target_w = int(round(875 * 0.75))
            self.logo_bgr = cv2.resize(logo_bgr, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)
            self.glyph_mask = cv2.resize(glyph_mask, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)[..., None]
            self.shadow_mask = cv2.resize(logo_shadow, (target_w, target_h), interpolation=cv2.INTER_LANCZOS4)[..., None]

            # Bottom-left coordinates (45px padding from left, 40px from bottom)
            self.logo_x0 = 45
            self.logo_y0 = CANVAS_H - target_h - 40
            self.logo_x1 = self.logo_x0 + target_w
            self.logo_y1 = self.logo_y0 + target_h
            self.has_logo = True

    def apply(self, frame_bgr: np.ndarray, frame_idx: int) -> np.ndarray:
        """Applies grain, vignette, bottom gradient, and logo badge in-place."""
        frame_f = frame_bgr.astype(np.float32)

        # Dynamic grain
        frame_f += self.grain_buffer[frame_idx % 30]

        # Vignette & scanlines
        frame_f *= self.vignette_mask

        # Bottom dark gradient
        frame_f *= (1.0 - self.bottom_gradient)

        # FORENSIC | FILES badge
        if self.has_logo:
            sub = frame_f[self.logo_y0:self.logo_y1, self.logo_x0:self.logo_x1]
            sub = (1.0 - self.shadow_mask) * sub
            sub = self.glyph_mask * self.logo_bgr + (1.0 - self.glyph_mask) * sub
            frame_f[self.logo_y0:self.logo_y1, self.logo_x0:self.logo_x1] = sub

        return np.clip(frame_f, 0.0, 255.0).astype(np.uint8)


def render_master_loop_video(
    photo_paths: List[Path],
    output_mp4: Path,
    stride_sec: float = DEFAULT_PHOTO_STRIDE,
    crossfade_sec: float = DEFAULT_CROSSFADE_SEC,
    crf: int = 22,
    maxrate: str = "3000k",
    bufsize: str = "6000k",
) -> Path:
    """
    Renders the seamless cyclic master loop video file (75–105s):
    - Photo stride: stride_sec (e.g. 13.0s).
    - Crossfade duration: crossfade_sec (e.g. 1.0s = 30 frames).
    - Total loop length: N * stride_sec.
    - Alternates Zoom In (1.00 -> 1.10) on even photos and Zoom Out (1.10 -> 1.00) on odd photos.
    - Last photo crossfades into the first photo with C1-continuous cosine smoothing,
      guaranteeing zero seam when looped infinitely via FFmpeg -stream_loop -1.
    """
    n_photos = len(photo_paths)
    assert 6 <= n_photos <= 8, f"Expected 6 to 8 photos for Option 1, got {n_photos}"

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    loop_duration_sec = n_photos * stride_sec
    total_frames = int(round(loop_duration_sec * FPS))
    visible_duration_sec = stride_sec + crossfade_sec

    print("=" * 70)
    print("MASTER LOOP KEN BURNS RENDERER (PHƯƠNG ÁN 1)")
    print("=" * 70)
    print(f"Number of archival photos: {n_photos}")
    print(f"Per-photo stride:          {stride_sec:.2f}s (hold: {stride_sec - crossfade_sec:.2f}s, crossfade: {crossfade_sec:.2f}s)")
    print(f"Total master loop length:  {loop_duration_sec:.2f}s ({total_frames} frames @ {FPS:.1f} fps)")
    print(f"Target file:               {output_mp4}")

    # Step 1: Pre-render 2112x1188 base canvases
    print("\n[Step 1/3] Building 2112x1188 base canvases with blurred sidebars...")
    base_canvases: List[np.ndarray] = []
    for idx, p in enumerate(photo_paths, 1):
        data = np.fromfile(str(p), dtype=np.uint8)
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
        assert img is not None, f"Failed to load image: {p}"
        canvas = build_base_canvas(img, BASE_W, BASE_H)
        base_canvases.append(canvas)
        print(f"  Photo #{idx}: {p.name} ({img.shape[1]}x{img.shape[0]}) -> Canvas {BASE_W}x{BASE_H}")

    # Step 2: Initialize Aesthetic Overlay Engine
    print("\n[Step 2/3] Initializing Aesthetic Overlay Engine (Grain, Vignette, FORENSIC | FILES Badge)...")
    overlay_engine = AestheticOverlayEngine()

    # Step 3: Stream frames into FFmpeg GPU h264_nvenc subprocess
    print("\n[Step 3/3] Rendering zero-jitter cyclic frames into FFmpeg GPU h264_nvenc...")
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{CANVAS_W}x{CANVAS_H}",
        "-pix_fmt", "bgr24",
        "-r", f"{int(round(FPS))}",
        "-i", "-",
        "-c:v", "h264_nvenc",
        "-preset", "p4",
        "-cq", str(crf),
        "-maxrate", str(maxrate),
        "-bufsize", str(bufsize),
        "-pix_fmt", "yuv420p",
        "-g", "30",
        "-movflags", "+faststart",
        str(output_mp4),
    ]

    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    assert proc.stdin is not None

    def get_photo_zoom(photo_idx: int, local_v: float) -> float:
        """Computes zoom scale s in [1.00, 1.10] for photo_idx at local time local_v."""
        progress = max(0.0, min(1.0, local_v / visible_duration_sec))
        if photo_idx % 2 == 0:
            # Zoom In: 1.00 -> 1.10
            return MIN_ZOOM + (MAX_ZOOM - MIN_ZOOM) * progress
        else:
            # Zoom Out: 1.10 -> 1.00
            return MAX_ZOOM - (MAX_ZOOM - MIN_ZOOM) * progress

    t0 = time.time()
    for frame_idx in range(total_frames):
        t = frame_idx / FPS
        photo_i = int(t // stride_sec) % n_photos
        photo_next = (photo_i + 1) % n_photos
        u = t - (int(t // stride_sec) * stride_sec)

        fade_start = stride_sec - crossfade_sec

        if u < fade_start:
            # Pure hold of photo_i
            local_v = u + crossfade_sec
            zoom_i = get_photo_zoom(photo_i, local_v)
            frame_raw = render_ken_burns_frame(base_canvases[photo_i], zoom_i)
        else:
            # Crossfade from photo_i to photo_next
            tau = (u - fade_start) / crossfade_sec
            # Cosine S-curve blending (C1 continuous)
            alpha = 0.5 * (1.0 - math.cos(math.pi * tau))

            local_v_i = u + crossfade_sec
            local_v_next = u - fade_start

            zoom_i = get_photo_zoom(photo_i, local_v_i)
            zoom_next = get_photo_zoom(photo_next, local_v_next)

            frame_a = render_ken_burns_frame(base_canvases[photo_i], zoom_i)
            frame_b = render_ken_burns_frame(base_canvases[photo_next], zoom_next)

            frame_raw = cv2.addWeighted(frame_a, 1.0 - alpha, frame_b, alpha, 0.0)

        # Apply aesthetic overlay (film grain + scanlines + vignette + badge)
        frame_final = overlay_engine.apply(frame_raw, frame_idx)

        # Pipe raw bytes
        proc.stdin.write(frame_final.tobytes())

        if (frame_idx + 1) % 300 == 0 or frame_idx == total_frames - 1:
            elapsed = time.time() - t0
            fps_proc = (frame_idx + 1) / elapsed
            print(f"  Rendered {frame_idx + 1}/{total_frames} frames ({fps_proc:.1f} fps, {elapsed:.1f}s elapsed)...")

    proc.stdin.close()
    proc.wait()

    assert output_mp4.exists() and output_mp4.stat().st_size > 1_000_000, f"Render failed: {output_mp4}"
    size_mb = output_mp4.stat().st_size / (1024 * 1024)
    print(f"\n[DONE] Master loop render complete: {output_mp4.name} ({size_mb:.1f} MB, {loop_duration_sec:.1f}s)")
    return output_mp4


def mux_tail_video_ultra_fast(
    master_loop_mp4: Path,
    clean_audio_path: Path,
    final_output_mp4: Path,
) -> Path:
    """
    Instantly muxes the master loop video with the 40.2-minute clean audio narrative
    using FFmpeg -stream_loop -1 and -c:v copy at ~1000x speed (takes 2-4 seconds total).
    """
    final_output_mp4.parent.mkdir(parents=True, exist_ok=True)
    print("\n" + "=" * 70)
    print("ULTRA-FAST STREAM-COPY MULTIPLEXING (-stream_loop -1 -c:v copy)")
    print("=" * 70)

    # Check whether audio is AAC (.m4a) or WAV
    is_m4a = clean_audio_path.suffix.lower() in (".m4a", ".aac")

    cmd = [
        "ffmpeg", "-y",
        "-stream_loop", "-1",
        "-i", str(master_loop_mp4.resolve()),
        "-i", str(clean_audio_path.resolve()),
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-c:v", "copy",
        "-c:a", "copy" if is_m4a else "aac",
    ]
    if not is_m4a:
        cmd.extend(["-b:a", "192k", "-ar", "48000", "-ac", "2"])

    cmd.extend([
        "-shortest",
        "-movflags", "+faststart",
        str(final_output_mp4.resolve()),
    ])

    print(f"Running command:\n{' '.join(cmd)}")
    t0 = time.time()
    subprocess.run(cmd, check=True)
    elapsed = time.time() - t0

    assert final_output_mp4.exists() and final_output_mp4.stat().st_size > 50_000_000, f"Mux failed: {final_output_mp4}"
    final_mb = final_output_mp4.stat().st_size / (1024 * 1024)
    print(f"[DONE] Final tail deliverable assembled in {elapsed:.2f}s ({final_mb:.1f} MB) -> {final_output_mp4}")
    return final_output_mp4


def main() -> None:
    parser = argparse.ArgumentParser(description="Master Loop Ken Burns Renderer for Paula Zahn Tail Video")
    parser.add_argument("--photos-dir", type=Path, default=DEFAULT_PHOTOS_DIR, help="Directory containing 6-8 authentic archival case photos")
    parser.add_argument("--output-loop", type=Path, default=DEFAULT_OUTPUT_LOOP, help="Target path for master_loop_s29e09.mp4")
    parser.add_argument("--output-final", type=Path, default=DEFAULT_FINAL_OUTPUT, help="Target path for Paula_Zahn_Tail_Sample_S29E09.mp4")
    parser.add_argument("--stride", type=float, default=DEFAULT_PHOTO_STRIDE, help="Seconds per photo stride (default: 13.0)")
    parser.add_argument("--crossfade", type=float, default=DEFAULT_CROSSFADE_SEC, help="Seconds crossfade (default: 1.0)")
    parser.add_argument("--clean-audio", type=Path, default=DEFAULT_CLEAN_AUDIO, help="Path to clean narrative audio (normalized)")
    parser.add_argument("--mux-only", action="store_true", help="Skip loop render and only mux existing loop with clean audio")
    parser.add_argument("--loop-only", action="store_true", help="Render master loop video only and skip muxing")

    args = parser.parse_args()

    # Determine audio path: check specified, then fallback
    audio_path = args.clean_audio
    if not audio_path.exists():
        if FALLBACK_AUDIO_WAV.exists():
            print(f"Warning: {audio_path} not found. Falling back to {FALLBACK_AUDIO_WAV}")
            audio_path = FALLBACK_AUDIO_WAV
        else:
            raise FileNotFoundError(f"Clean audio not found at {audio_path} or {FALLBACK_AUDIO_WAV}")

    if not args.mux_only:
        assert args.photos_dir is not None and args.photos_dir.exists(), f"Photos directory required: {args.photos_dir}"
        photos = sorted(list(args.photos_dir.glob("*.jpg")) + list(args.photos_dir.glob("*.png")))
        assert 6 <= len(photos) <= 8, f"Found {len(photos)} photos in {args.photos_dir}, expected 6 to 8."
        render_master_loop_video(photos, args.output_loop, stride_sec=args.stride, crossfade_sec=args.crossfade)

    if not args.loop_only:
        mux_tail_video_ultra_fast(args.output_loop, audio_path, args.output_final)



if __name__ == "__main__":
    main()
