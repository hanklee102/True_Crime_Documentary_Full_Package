#!/usr/bin/env python3
"""
scripts/generate_bridge_bumper.py
=================================
Dynamic Bridge Bumper Generator (Feature 12 — Milestone 5).
Generates high-impact 5.0-second 1080p 30fps motion graphic bridge bumpers:
  - 40 -> 120Hz sub-bass audio riser + optional active hook audio overlap.
  - Clean modern lower third / chapter title graphics with dynamic sweep bar.
  - Container: H.264 High@L4.0, timescale 15360, AAC 48kHz stereo @ 192kbps.
  - Invariant: |t_audio - t_video| <= 0.033s (1 frame at 30 fps).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SUBPROC_FLAGS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000) if sys.platform == "win32" else 0



def _get_font(font_names: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Attempts to load true-type font from Windows system fonts, fallback to default."""
    for name in font_names:
        for folder in [r"C:\Windows\Fonts", r"C:\WINNT\Fonts", "/usr/share/fonts"]:
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                try:
                    return ImageFont.truetype(path, size=size)
                except Exception:
                    pass
    try:
        return ImageFont.load_default()
    except Exception:
        return None


def generate_sub_bass_riser_wav(
    wav_path: str,
    duration_sec: float = 5.0,
    f_start_hz: float = 40.0,
    f_end_hz: float = 120.0,
    sample_rate: int = 48000,
    hook_audio_path: Optional[str] = None,
    overlap_duration_sec: float = 1.75,
) -> str:
    """
    Synthesizes a 40 -> 120Hz sub-bass chirp riser with smooth amplitude swelling
    and optional hook audio overlap during the final 1.5s - 2.0s.
    """
    num_samples = int(duration_sec * sample_rate)
    t = np.linspace(0.0, duration_sec, num_samples, endpoint=False)

    # Frequency sweep: f(t) = f0 + (f1 - f0) * (t / D)
    # Phase: phi(t) = 2 * pi * (f0 * t + (f1 - f0) / (2 * D) * t^2)
    delta_f = f_end_hz - f_start_hz
    phi = 2.0 * np.pi * (f_start_hz * t + (delta_f / (2.0 * duration_sec)) * (t**2))

    # Fundamental sub-bass + subtle 2nd harmonic (warmth & audible presence on mobile speakers)
    sub_bass = np.sin(phi) + 0.28 * np.sin(2.0 * phi)

    # Envelope: gentle initial rise, progressive swell, soft release at boundary
    fade_in = np.clip(t / 0.35, 0.0, 1.0)
    fade_out = np.clip((duration_sec - t) / 0.15, 0.0, 1.0)
    swell = 0.25 + 0.75 * ((t / duration_sec) ** 1.8)
    envelope = fade_in * fade_out * swell

    riser_audio = sub_bass * envelope

    # Normalize riser peak to -4.0 dBFS (~0.63 amplitude)
    max_val = np.max(np.abs(riser_audio))
    if max_val > 0:
        riser_audio = (riser_audio / max_val) * 0.63

    # Stereo channels
    left_channel = riser_audio.copy()
    right_channel = riser_audio.copy()

    # Hook audio overlap handling
    if hook_audio_path and os.path.isfile(hook_audio_path):
        overlap_sec = max(1.5, min(2.0, float(overlap_duration_sec)))
        overlap_samples = int(overlap_sec * sample_rate)
        overlap_start = max(0, num_samples - overlap_samples)

        # Extract audio segment via ffmpeg pipe
        cmd = [
            "ffmpeg", "-v", "quiet", "-i", hook_audio_path,
            "-t", str(overlap_sec),
            "-ar", str(sample_rate), "-ac", "2", "-f", "s16le", "-"
        ]
        res = subprocess.run(cmd, capture_output=True, timeout=60, creationflags=SUBPROC_FLAGS)
        if res.returncode == 0 and len(res.stdout) > 0:
            hook_raw = np.frombuffer(res.stdout, dtype=np.int16).astype(np.float32) / 32768.0
            hook_stereo = hook_raw.reshape(-1, 2)
            n_hook = min(len(hook_stereo), num_samples - overlap_start)

            if n_hook > 0:
                # Fade in hook over 0.25s
                hook_t = np.linspace(0.0, 1.0, n_hook)
                hook_env = np.clip(hook_t / (0.25 / overlap_sec), 0.0, 1.0)[:, None]
                hook_injected = hook_stereo[:n_hook] * hook_env * 0.85

                # Duck riser by 3.5 dB (factor 0.67) during hook speech
                left_channel[overlap_start : overlap_start + n_hook] = (
                    left_channel[overlap_start : overlap_start + n_hook] * 0.65
                    + hook_injected[:, 0]
                )
                right_channel[overlap_start : overlap_start + n_hook] = (
                    right_channel[overlap_start : overlap_start + n_hook] * 0.65
                    + hook_injected[:, 1]
                )

    # Final limiter / soft clipping check
    max_peak = max(np.max(np.abs(left_channel)), np.max(np.abs(right_channel)))
    if max_peak > 0.95:
        left_channel = (left_channel / max_peak) * 0.92
        right_channel = (right_channel / max_peak) * 0.92

    # Interleave to 16-bit PCM stereo
    left_i16 = (left_channel * 32767.0).astype(np.int16)
    right_i16 = (right_channel * 32767.0).astype(np.int16)
    stereo_interleaved = np.empty((num_samples * 2,), dtype=np.int16)
    stereo_interleaved[0::2] = left_i16
    stereo_interleaved[1::2] = right_i16

    os.makedirs(os.path.dirname(os.path.abspath(wav_path)), exist_ok=True)
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(stereo_interleaved.tobytes())

    return wav_path


def render_bumper_background_image(
    png_path: str,
    title: str,
    subtitle: Optional[str] = None,
    countdown_text: str = "NEXT CASE IN: 05s",
) -> str:
    """
    Renders a broadcast-grade 1920x1080 cinematic title card:
      - Dark radial/linear gradient (#070A10 -> #101826)
      - Top badge: '2-HOUR FORENSIC INVESTIGATION MARATHON'
      - High-salience typography with soft drop shadows
      - Modern chapter card framing
    """
    width, height = 1920, 1080
    img = Image.new("RGB", (width, height), (7, 10, 16))
    draw = ImageDraw.Draw(img)

    # Render dark gradient background
    for y in range(height):
        # Subtle gradient from darker top/bottom to deep navy center
        factor = 1.0 - 0.35 * (abs(y - height / 2) / (height / 2))
        r = int(8 + 8 * factor)
        g = int(12 + 12 * factor)
        b = int(18 + 20 * factor)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Top banner bar
    draw.rectangle([0, 0, width, 84], fill=(13, 19, 30))
    draw.line([(0, 84), (width, 84)], fill=(35, 48, 72), width=2)

    # Load fonts
    font_bold_lg = _get_font(["arialbd.ttf", "segoeuib.ttf"], 54)
    font_bold_md = _get_font(["arialbd.ttf", "segoeuib.ttf"], 28)
    font_reg_sm = _get_font(["arial.ttf", "segoeui.ttf"], 22)
    font_badge = _get_font(["arialbd.ttf", "segoeuib.ttf"], 20)

    # Top-left badge: 2-HOUR FORENSIC INVESTIGATION MARATHON
    badge_x, badge_y = 90, 24
    draw.rounded_rectangle(
        [badge_x, badge_y, badge_x + 510, badge_y + 36],
        radius=6,
        fill=(180, 24, 24),
    )
    draw.text(
        (badge_x + 14, badge_y + 6),
        "2-HOUR FORENSIC INVESTIGATION MARATHON",
        fill=(255, 255, 255),
        font=font_badge,
    )

    # Top-right countdown: NEXT CASE IN: 05s
    cd_bbox = draw.textbbox((0, 0), countdown_text, font=font_badge) if font_badge else (0, 0, 160, 20)
    cd_w = cd_bbox[2] - cd_bbox[0]
    draw.rounded_rectangle(
        [width - 90 - cd_w - 30, badge_y, width - 90, badge_y + 36],
        radius=6,
        fill=(24, 32, 48),
        outline=(50, 68, 100),
    )
    draw.text(
        (width - 90 - cd_w - 15, badge_y + 6),
        countdown_text,
        fill=(255, 184, 0),
        font=font_badge,
    )

    # Continuing coverage header
    sub_header = ">>> CONTINUING INVESTIGATION"
    draw.text((90, 360), sub_header, fill=(0, 229, 255), font=font_bold_md)

    # Main case title
    display_title = title.strip().upper()
    # Add shadow
    draw.text((92, 422), display_title, fill=(0, 0, 0), font=font_bold_lg)
    draw.text((90, 420), display_title, fill=(255, 255, 255), font=font_bold_lg)

    # Subtitle / case details if provided
    sub_text = subtitle or "FORENSIC SCIENCE ARCHIVE • CASE EVIDENCE & CRIME LAB RECONSTRUCTION"
    draw.text((90, 520), sub_text, fill=(160, 178, 204), font=font_reg_sm)

    # Lower third accent line container
    draw.line([(90, 960), (width - 90, 960)], fill=(30, 42, 60), width=3)
    draw.text(
        (90, 975),
        "CRIME LAB ANALYSIS • FULL UNEDITED INVESTIGATION • 1080p REMASTERED",
        fill=(100, 120, 150),
        font=_get_font(["arial.ttf"], 18),
    )

    os.makedirs(os.path.dirname(os.path.abspath(png_path)), exist_ok=True)
    img.save(png_path, "PNG")
    return png_path


def generate_bridge_bumper(
    title: str,
    output_path: str,
    duration: float = 5.0,
    subtitle: Optional[str] = None,
    hook_audio_path: Optional[str] = None,
    overlap_duration: float = 1.75,
    fps: float = 30.0,
    timescale: int = 15360,
) -> str:
    """
    Generates a full 1080p 30fps bridge bumper MP4 with exact timescale and audio parity:
      - Duration: exactly `duration` seconds
      - Timescale: 15360
      - Pixel format: yuv420p, profile: High@L4.0
      - Audio: AAC 48kHz stereo @ 192k
      - Invariant: |t_audio - t_video| <= 0.033s
    """
    out_dir = os.path.dirname(os.path.abspath(output_path))
    os.makedirs(out_dir, exist_ok=True)

    with tempfile.TemporaryDirectory() as td:
        png_bg = os.path.join(td, "bumper_bg.png")
        wav_audio = os.path.join(td, "bumper_riser.wav")

        # 1. Render title card
        render_bumper_background_image(png_bg, title=title, subtitle=subtitle)

        # 2. Synthesize audio riser + overlap
        generate_sub_bass_riser_wav(
            wav_path=wav_audio,
            duration_sec=duration,
            f_start_hz=40.0,
            f_end_hz=120.0,
            sample_rate=48000,
            hook_audio_path=hook_audio_path,
            overlap_duration_sec=overlap_duration,
        )

        # 3. Assemble via FFmpeg with kinetic sweep bar and smooth boundary fades
        fade_out_st = max(0.0, duration - 0.35)
        video_filter = (
            f"drawbox=x=0:y=1060:w='1920*t/{duration}':h=12:color=0x00E5FF@1.0:t=fill,"
            f"fade=t=in:st=0:d=0.30,"
            f"fade=t=out:st={fade_out_st:.2f}:d=0.30"
        )

        tmp_out = os.path.join(out_dir, f".tmp_{os.getpid()}_{os.path.basename(output_path)}")
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", png_bg,
            "-i", wav_audio,
            "-t", str(duration),
            "-vf", video_filter,
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-b:v", "6000k",
            "-profile:v", "high",
            "-level:v", "4.0",
            "-pix_fmt", "yuv420p",
            "-r", str(int(fps)),
            "-video_track_timescale", str(timescale),
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "48000",
            "-ac", "2",
            "-movflags", "+faststart",
            tmp_out,
        ]

        res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, creationflags=SUBPROC_FLAGS)
        if res.returncode != 0:
            if os.path.exists(tmp_out):
                try:
                    os.unlink(tmp_out)
                except OSError:
                    pass
            raise RuntimeError(f"FFmpeg bridge bumper generation failed:\n{res.stderr}")
        os.replace(tmp_out, output_path)

    # 4. Verify stream parameters and duration drift invariant
    verify_probe = subprocess.run(
        [
            "ffprobe", "-v", "quiet",
            "-print_format", "json",
            "-show_streams", "-show_format",
            output_path,
        ],
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=SUBPROC_FLAGS,
    )
    if verify_probe.returncode == 0:
        probe_data = json.loads(verify_probe.stdout)
        v_stream = next((s for s in probe_data.get("streams", []) if s.get("codec_type") == "video"), None)
        a_stream = next((s for s in probe_data.get("streams", []) if s.get("codec_type") == "audio"), None)

        if v_stream and a_stream:
            v_dur = float(v_stream.get("duration", 0.0))
            a_dur = float(a_stream.get("duration", 0.0))
            drift = abs(v_dur - a_dur)
            if drift > 0.033:
                raise ValueError(
                    f"Bridge bumper duration drift exceeds 0.033s invariant: "
                    f"v_dur={v_dur}, a_dur={a_dur}, drift={drift:.4f}s"
                )

    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Dynamic Motion Graphic Bridge Bumper")
    parser.add_argument("--title", required=True, help="Next case title (e.g. 'Next: The Core Evidence')")
    parser.add_argument("--duration", type=float, default=5.0, help="Bumper duration in seconds (default: 5.0)")
    parser.add_argument("--output", required=True, help="Output MP4 file path")
    parser.add_argument("--subtitle", default=None, help="Optional case subtitle / forensic discipline")
    parser.add_argument("--hook-audio", default=None, help="Optional hook audio WAV file for overlap")
    parser.add_argument("--overlap-duration", type=float, default=1.75, help="Hook overlap duration (1.5-2.0s)")
    args = parser.parse_args()

    out_file = generate_bridge_bumper(
        title=args.title,
        output_path=args.output,
        duration=args.duration,
        subtitle=args.subtitle,
        hook_audio_path=args.hook_audio,
        overlap_duration=args.overlap_duration,
    )
    print(f"[BridgeBumper] Successfully generated bridge bumper: {out_file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
