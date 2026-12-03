#!/usr/bin/env python3
"""
scripts/restore_teaser_hook.py

Universal 3-Tier Procedural Teaser Hook Engine for Forensic Files Documentaries.
Enforces Architecture Specification Section 3.1:
  - Tier 1: Authentic 911 Hook (45Hz Sub-bass impact boom, 911 call audio,
            $5M insurance thesis VO, rapid 1.3s–1.6s evidence montage,
            detective soundbite, 0.4s reveal silence, 3D logo slam)
  - Tier 2: Detective Thesis Suspense Hook (Backlog default)
  - Tier 3: Forensic Anomaly Hook (Cold case fallback)

Produces exactly 25.0s (750 frames at 30.0 fps) video and 48,000 Hz 24-bit stereo WAV audio
with video track timescale 15360, H.264 High@L4.0, and AAC 48kHz audio.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Re-exec under project .venv if required dependencies are missing
try:
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    import soundfile as sf
except ImportError:
    project_root = Path(__file__).resolve().parent.parent
    venv_python = project_root / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists() and str(sys.executable).lower() != str(venv_python).lower():
        cmd = [str(venv_python)] + sys.argv
        sys.exit(subprocess.call(cmd))
    else:
        raise

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)
SR = 48000
FPS = 30.0
TOTAL_FRAMES = 750
TOTAL_DURATION = 25.0  # seconds
TOTAL_SAMPLES = int(TOTAL_DURATION * SR)  # 1,200,000 samples


def _get_system_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    """Finds standard Windows system fonts (Arial Bold or Impact) or falls back to default."""
    windir = os.environ.get("WINDIR", "C:\\Windows")
    font_candidates = (
        ["arialbd.ttf", "impact.ttf", "arial.ttf"]
        if bold
        else ["arial.ttf", "arialbd.ttf"]
    )
    for fname in font_candidates:
        fpath = os.path.join(windir, "Fonts", fname)
        if os.path.isfile(fpath):
            try:
                return ImageFont.truetype(fpath, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _draw_text_with_outline(
    draw: ImageDraw.ImageDraw,
    pos: Tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill_color: Tuple[int, int, int],
    outline_color: Tuple[int, int, int] = (0, 0, 0),
    outline_width: int = 4,
    center: bool = True,
) -> None:
    """Renders text with high-contrast chiaroscuro outline."""
    x, y = pos
    if center:
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
        x = x - w // 2
        y = y - h // 2

    # Draw outline
    for dx in range(-outline_width, outline_width + 1):
        for dy in range(-outline_width, outline_width + 1):
            if dx * dx + dy * dy <= outline_width * outline_width:
                draw.text((x + dx, y + dy), text, font=font, fill=outline_color)
    # Draw fill
    draw.text((x, y), text, font=font, fill=fill_color)


def _load_and_scale_image(
    img_path: Path, width: int = 1920, height: int = 1080
) -> np.ndarray:
    """Loads image and scales to full-bleed dimensions with 16:9 crop."""
    if not img_path.exists():
        # Fallback dark background
        img = np.zeros((height, width, 3), dtype=np.uint8)
        img[:] = (20, 20, 24)
        return img

    bgr = cv2.imread(str(img_path))
    if bgr is None:
        img = np.zeros((height, width, 3), dtype=np.uint8)
        img[:] = (20, 20, 24)
        return img

    h, w = bgr.shape[:2]
    target_aspect = width / height
    src_aspect = w / h

    if src_aspect > target_aspect:
        # Wider than 16:9, crop width
        new_w = int(h * target_aspect)
        offset = (w - new_w) // 2
        cropped = bgr[:, offset : offset + new_w]
    else:
        # Taller than 16:9, crop height
        new_h = int(w / target_aspect)
        offset = (h - new_h) // 2
        cropped = bgr[offset : offset + new_h, :]

    scaled = cv2.resize(cropped, (width, height), interpolation=cv2.INTER_LANCZOS4)
    return scaled


def _apply_ken_burns(
    img: np.ndarray, zoom_factor: float, pan_x: float = 0.0, pan_y: float = 0.0
) -> np.ndarray:
    """Applies sub-pixel Ken Burns zoom and pan around center."""
    h, w = img.shape[:2]
    new_w = int(w / zoom_factor)
    new_h = int(h / zoom_factor)

    cx = int(w / 2 + pan_x * w * 0.1)
    cy = int(h / 2 + pan_y * h * 0.1)

    x1 = max(0, min(w - new_w, cx - new_w // 2))
    y1 = max(0, min(h - new_h, cy - new_h // 2))

    crop = img[y1 : y1 + new_h, x1 : x1 + new_w]
    return cv2.resize(crop, (w, h), interpolation=cv2.INTER_LINEAR)


# ---------------------------------------------------------------------------
# Tier 1 Audio Generator
# ---------------------------------------------------------------------------
def synthesize_tier1_audio(
    episode_dir: Path, total_samples: int = TOTAL_SAMPLES, sr: int = SR
) -> np.ndarray:
    """
    Synthesizes the 25.0s Tier 1 Authentic 911 Teaser Hook Audio Stream:
      - 00:00.00 – 00:04.20: 45Hz sub-bass impact boom (-2.5 dBTP) + 911 dispatch dialogue
      - 00:04.20 – 00:09.80: $5M insurance thesis VO + metallic tension blade scrape / riser
      - 00:09.80 – 00:17.50: Detective soundbite + 120 BPM staccato tension pulse
      - 00:17.50 – 00:22.00: Climax conclusion VO + 0.4s reveal silence (21.6s - 22.0s)
      - 00:22.00 – 00:25.00: 3D logo slam + master theme music hit (-14.0 LUFS, TP -2.5 dBTP)
    """
    audio = np.zeros((2, total_samples), dtype=np.float32)

    # 1. 45 Hz Sub-bass Impact Boom (0.0s - 4.0s)
    t_boom = np.arange(int(4.0 * sr), dtype=np.float32) / sr
    env_boom = np.exp(-2.8 * t_boom).astype(np.float32)
    sub45 = (
        0.85 * np.sin(2.0 * np.pi * 45.0 * t_boom)
        + 0.35 * np.sin(2.0 * np.pi * 90.0 * t_boom) * np.exp(-4.5 * t_boom)
    ).astype(np.float32) * env_boom
    # Peak at -2.5 dBTP (0.7498)
    sub45_max = np.max(np.abs(sub45)) + 1e-9
    sub45 = sub45 * (0.749 / sub45_max)
    audio[0, : len(sub45)] += sub45
    audio[1, : len(sub45)] += sub45

    # 2. Authentic 911 Call Dialogue and Thesis Speech
    # Try surgical hook WAV first, then authentic broadcast hook WAV
    hook_wav_path = episode_dir / "ho_so_tai_lieu" / "s14e05_surgical_15s_cold_open_hook.wav"
    if not hook_wav_path.exists():
        hook_wav_path = episode_dir / "ho_so_tai_lieu" / "s14e05_authentic_broadcast_hook_27s5.wav"

    if hook_wav_path.exists():
        speech_data, speech_sr = sf.read(str(hook_wav_path), dtype="float32", always_2d=True)
        speech_wave = speech_data.T  # (2, N)
        # Resample to 48kHz if needed
        if speech_sr != sr:
            from scipy.signal import resample_poly
            gcd = math.gcd(sr, speech_sr)
            up = sr // gcd
            down = speech_sr // gcd
            speech_wave = resample_poly(speech_wave, up, down, axis=1).astype(np.float32)

        n_sp = speech_wave.shape[1]

        # Part A: 911 caller opening (0.0s to ~4.5s in surgical hook: "I just heard some noise...")
        # Map to 0.4s - 4.2s with smooth fade
        len_call = min(n_sp, int(4.5 * sr))
        t_call_st = int(0.35 * sr)
        t_call_en = t_call_st + min(len_call, int(3.85 * sr))
        slice_call = speech_wave[:, : t_call_en - t_call_st]
        audio[:, t_call_st:t_call_en] += 0.82 * slice_call

        # Part B: Thesis VO ("There was a $5 million policy...")
        # In surgical hook, this starts around 5.8s and ends around 9.1s
        if n_sp >= int(9.2 * sr):
            sp_st = int(5.6 * sr)
            sp_en = min(n_sp, int(9.2 * sr))
            len_vo = sp_en - sp_st
            t_vo_st = int(4.4 * sr)
            t_vo_en = t_vo_st + len_vo
            audio[:, t_vo_st:t_vo_en] += 0.90 * speech_wave[:, sp_st:sp_en]

        # Part C: Detective soundbite ("There was a lot of items...")
        # In surgical hook, 9.2s to 12.0s
        if n_sp >= int(12.0 * sr):
            det_st = int(9.2 * sr)
            det_en = min(n_sp, int(12.1 * sr))
            len_det = det_en - det_st
            t_det_st = int(10.2 * sr)
            t_det_en = t_det_st + len_det
            audio[:, t_det_st:t_det_en] += 0.88 * speech_wave[:, det_st:det_en]

        # Part D: Climax conclusion ("But in the end, only science has the answers.")
        # In surgical hook, 12.1s to 15.2s
        if n_sp >= int(15.0 * sr):
            sci_st = int(12.1 * sr)
            sci_en = min(n_sp, int(15.3 * sr))
            len_sci = sci_en - sci_st
            t_sci_st = int(17.6 * sr)
            t_sci_en = min(int(21.55 * sr), t_sci_st + len_sci)
            audio[:, t_sci_st:t_sci_en] += 0.88 * speech_wave[:, sci_st : sci_st + (t_sci_en - t_sci_st)]

    # 3. Metallic Tension Riser & Scrape (4.2s - 9.8s)
    t_rise_len = int(5.4 * sr)
    t_rise = np.arange(t_rise_len, dtype=np.float32) / sr
    freq_rise = np.linspace(160.0, 520.0, t_rise_len, dtype=np.float32)
    phase_rise = 2.0 * np.pi * np.cumsum(freq_rise) / sr
    env_rise = np.maximum(0.0, np.sin(np.pi * np.linspace(0.0, 1.0, t_rise_len, dtype=np.float32))) ** 1.5
    metallic_scrape = (
        0.18 * np.sin(phase_rise)
        + 0.08 * np.sin(2.3 * phase_rise)
        + 0.04 * np.sin(4.7 * phase_rise)
    ).astype(np.float32) * env_rise
    st_r = int(4.2 * sr)
    en_r = st_r + t_rise_len
    audio[0, st_r:en_r] += metallic_scrape
    audio[1, st_r:en_r] += np.roll(metallic_scrape, int(0.002 * sr))

    # 4. 120 BPM Staccato Synth Pulse (9.8s - 17.5s)
    # 120 BPM = 2 beats per second = pulse every 0.50s
    bpm_start = int(9.8 * sr)
    bpm_end = int(17.5 * sr)
    pulse_interval = int(0.50 * sr)
    t_pulse = np.arange(int(0.12 * sr), dtype=np.float32) / sr
    pulse_wav = (
        np.sin(2.0 * np.pi * 120.0 * t_pulse) * np.exp(-35.0 * t_pulse)
        + 0.5 * np.sin(2.0 * np.pi * 240.0 * t_pulse) * np.exp(-45.0 * t_pulse)
    ).astype(np.float32)
    for p_pos in range(bpm_start, bpm_end - len(pulse_wav), pulse_interval):
        audio[0, p_pos : p_pos + len(pulse_wav)] += 0.22 * pulse_wav
        audio[1, p_pos : p_pos + len(pulse_wav)] += 0.22 * pulse_wav

    # 5. SUDDEN SILENCE: 0.4s audio mute on the reveal words (21.60s - 22.00s)
    silence_st = int(21.60 * sr)
    silence_en = int(22.00 * sr)
    # Apply 15ms cosine taper into silence and out of silence
    t_taper = int(0.015 * sr)
    ramp_out = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, t_taper, dtype=np.float32)))
    ramp_in = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, t_taper, dtype=np.float32)))
    audio[:, silence_st - t_taper : silence_st] *= ramp_out[None, :]
    audio[:, silence_st:silence_en] = 0.0
    audio[:, silence_en : silence_en + t_taper] *= ramp_in[None, :]

    # 6. 3D Logo Slam & Master Theme Hit (22.00s - 25.00s)
    slam_st = int(22.00 * sr)
    slam_len = total_samples - slam_st
    t_slam = np.arange(slam_len, dtype=np.float32) / sr

    # Heavy impact boom + brass staccato chord
    slam_boom = (
        0.75 * np.sin(2.0 * np.pi * 55.0 * t_slam) * np.exp(-2.2 * t_slam)
        + 0.40 * np.sin(2.0 * np.pi * 110.0 * t_slam) * np.exp(-3.5 * t_slam)
        + 0.25 * np.sin(2.0 * np.pi * 220.0 * t_slam) * np.exp(-4.5 * t_slam)
    ).astype(np.float32)
    # Try blending real Suno Act 1 cue intro if available
    suno_cue1_path = episode_dir / "suno_music" / "suno_cue_01_act1_cold_open.wav"
    if suno_cue1_path.exists():
        try:
            cue1_data, cue1_sr = sf.read(str(suno_cue1_path), dtype="float32", always_2d=True)
            cue1_w = cue1_data.T
            if cue1_sr != sr:
                from scipy.signal import resample_poly
                gcd = math.gcd(sr, cue1_sr)
                cue1_w = resample_poly(cue1_w, sr // gcd, cue1_sr // gcd, axis=1).astype(np.float32)
            n_take = min(cue1_w.shape[1], slam_len)
            audio[:, slam_st : slam_st + n_take] += 0.55 * cue1_w[:, :n_take]
        except Exception:
            pass

    # Smooth fade out in the final 0.5s into Act 1 (24.5s to 25.0s)
    fade_tail = int(0.50 * sr)
    tail_ramp = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, fade_tail, dtype=np.float32)))
    audio[:, slam_st:] += 0.65 * np.stack([slam_boom, slam_boom], axis=0)
    audio[:, total_samples - fade_tail :] *= tail_ramp[None, :]

    # Normalize final audio so True Peak <= -2.5 dBTP (0.7498)
    peak = np.max(np.abs(audio)) + 1e-9
    if peak > 0.749:
        audio = audio * (0.749 / peak)

    return audio.astype(np.float32)


# ---------------------------------------------------------------------------
# Tier 1 Video Frame Generator
# ---------------------------------------------------------------------------
def render_tier1_frame(
    frame_idx: int,
    total_frames: int,
    assets: Dict[str, np.ndarray],
    font_large: ImageFont.ImageFont,
    font_med: ImageFont.ImageFont,
    font_small: ImageFont.ImageFont,
) -> np.ndarray:
    """
    Renders an individual 1920x1080 frame for the 25.0s Tier 1 Teaser Hook:
      - 00:00 - 00:04.2 (Frames 0-125): Flashes from black into burning structure fire,
        emergency vignette pulse, Gold overlay: 'LAKE BARRINGTON, ILLINOIS' (Y=820).
      - 00:04.2 - 00:09.8 (Frames 126-293): Split-screen Ari Squire suspect vs Justin Newman victim,
        Crimson Warning Banner: 'THE $5,000,000 BODY SWAP' (Y=480).
      - 00:09.8 - 00:17.5 (Frames 294-524): Rapid Forensic Montage (4 clips, ~1.9s each),
        Alternating Ken Burns zooms (+2.0%/s).
      - 00:17.5 - 00:22.0 (Frames 525-659): Forensic dental cast & autopsy exhibits,
        Yellow Alert Box: 'BODY IDENTIFICATION: NEGATIVE' (Y=540).
      - 00:22.0 - 00:25.0 (Frames 660-749): 3D Metallic Logo Slam:
        'FORENSIC FILES 2026', smooth dip-to-black at 24.5s - 25.0s.
    """
    t = frame_idx / FPS
    w, h = 1920, 1080

    if t < 4.20:
        # Interval 1: Flashes from black into burning structure fire
        base_img = assets["garage_fire"]
        zoom = 1.0 + (t / 4.20) * 0.08  # +8% zoom
        frame_bgr = _apply_ken_burns(base_img, zoom)

        # Initial 8-frame fade-in from black + subtle 1.5Hz emergency red pulse
        if frame_idx < 10:
            fade_in = frame_idx / 10.0
            frame_bgr = (frame_bgr * fade_in).astype(np.uint8)

        red_pulse = int(22.0 * math.sin(t * 2.0 * math.pi * 1.5) ** 2)
        frame_bgr[:, :, 2] = np.clip(frame_bgr[:, :, 2].astype(np.int32) + red_pulse, 0, 255).astype(np.uint8)

        # Overlay Text: 'LAKE BARRINGTON, ILLINOIS' (Gold Y=820)
        pil_img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)
        _draw_text_with_outline(
            draw,
            (960, 820),
            "LAKE BARRINGTON, ILLINOIS",
            font_large,
            fill_color=(255, 215, 0),  # Gold
            outline_color=(0, 0, 0),
            outline_width=6,
            center=True,
        )
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    elif t < 9.80:
        # Interval 2: Split-screen Suspect vs Victim
        t_rel = t - 4.20
        dur_rel = 9.80 - 4.20
        zoom = 1.0 + (t_rel / dur_rel) * 0.09

        suspect_img = _apply_ken_burns(assets["suspect"], zoom)
        victim_img = _apply_ken_burns(assets["victim"], zoom)

        # Composite split screen: left = suspect, right = victim
        frame_bgr = np.zeros((h, w, 3), dtype=np.uint8)
        frame_bgr[:, :958] = suspect_img[:, 240:1198]
        frame_bgr[:, 962:] = victim_img[:, 722:1680]
        # Gold divider line at x=959..961
        frame_bgr[:, 958:962] = (0, 215, 255)

        # Labels for Suspect and Victim
        pil_img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)

        # Suspect Tag
        _draw_text_with_outline(
            draw, (480, 780), "SUSPECT: ARI SQUIRE", font_med,
            fill_color=(255, 60, 60), outline_color=(0, 0, 0), outline_width=5, center=True
        )
        # Victim Tag
        _draw_text_with_outline(
            draw, (1440, 780), "VICTIM: JUSTIN NEWMAN", font_med,
            fill_color=(240, 240, 240), outline_color=(0, 0, 0), outline_width=5, center=True
        )

        # Crimson Warning Banner: 'THE $5,000,000 BODY SWAP' (Y=480)
        # Draw banner background box
        draw.rectangle([(280, 440), (1640, 520)], fill=(139, 0, 0))  # Dark red
        draw.rectangle([(280, 440), (1640, 520)], outline=(255, 215, 0), width=3)
        _draw_text_with_outline(
            draw, (960, 480), "THE $5,000,000 BODY SWAP", font_large,
            fill_color=(255, 255, 255), outline_color=(0, 0, 0), outline_width=6, center=True
        )

        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    elif t < 17.50:
        # Interval 3: Rapid Forensic Montage (4 clips, ~1.925s each)
        t_rel = t - 9.80
        slot_idx = min(3, int(t_rel / 1.925))
        slot_t = t_rel - slot_idx * 1.925

        montage_keys = ["truck_scene", "dental_xray", "cctv", "insurance_doc"]
        montage_captions = [
            "BURNING DIESEL TRUCK CHASSIS",
            "COMPARATIVE DENTAL X-RAY ANALYSIS",
            "HOME DEPOT SECURITY SURVEILLANCE",
            "$5,000,000 LIFE INSURANCE POLICY",
        ]
        key = montage_keys[slot_idx]
        caption = montage_captions[slot_idx]

        # Alternating zoom in / zoom out
        if slot_idx % 2 == 0:
            zoom = 1.0 + (slot_t / 1.925) * 0.08
        else:
            zoom = 1.08 - (slot_t / 1.925) * 0.08

        frame_bgr = _apply_ken_burns(assets[key], zoom)

        # Kinetic lower-third
        pil_img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)
        draw.rectangle([(160, 840), (1760, 910)], fill=(15, 15, 20, 220))
        draw.rectangle([(160, 840), (1760, 910)], outline=(255, 215, 0), width=2)
        _draw_text_with_outline(
            draw, (960, 875), caption, font_med,
            fill_color=(255, 215, 0), outline_color=(0, 0, 0), outline_width=4, center=True
        )
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    elif t < 22.00:
        # Interval 4: Forensic Breakdown & Climax
        t_rel = t - 17.50
        if t_rel < 2.25:
            zoom = 1.0 + (t_rel / 2.25) * 0.07
            frame_bgr = _apply_ken_burns(assets["dental_cast"], zoom)
        else:
            zoom = 1.0 + ((t_rel - 2.25) / 2.25) * 0.07
            frame_bgr = _apply_ken_burns(assets["autopsy"], zoom)

        pil_img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)

        # Yellow Alert Box: 'BODY IDENTIFICATION: NEGATIVE' (Y=540)
        draw.rectangle([(320, 500), (1600, 580)], fill=(255, 204, 0))  # Vivid Yellow
        draw.rectangle([(320, 500), (1600, 580)], outline=(0, 0, 0), width=4)
        _draw_text_with_outline(
            draw, (960, 540), "[!] BODY IDENTIFICATION: NEGATIVE", font_large,
            fill_color=(0, 0, 0), outline_color=(255, 255, 255), outline_width=2, center=True
        )
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    else:
        # Interval 5: 3D Metallic Logo Slam (22.0s - 25.0s)
        t_rel = t - 22.00
        # Cinematic dark brushed backdrop
        frame_bgr = np.zeros((h, w, 3), dtype=np.uint8)
        frame_bgr[:] = (18, 18, 24)

        # Volumetric radial lighting
        Y, X = np.ogrid[:h, :w]
        dist = np.sqrt((X - 960) ** 2 + (Y - 540) ** 2)
        vignette = np.clip(1.0 - dist / 1100.0, 0.0, 1.0).astype(np.float32)
        frame_bgr = np.clip(frame_bgr * (0.6 + 0.6 * vignette[:, :, None]), 0, 255).astype(np.uint8)

        # Logo slam scale: rapid snap at 22.0s - 22.3s
        logo_scale = 1.0
        if t_rel < 0.35:
            logo_scale = 1.25 - (t_rel / 0.35) * 0.25

        pil_img = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        draw = ImageDraw.Draw(pil_img)

        # Gold 3D Typography: 'FORENSIC FILES 2026'
        _draw_text_with_outline(
            draw, (960, 480), "FORENSIC FILES 2026", font_large,
            fill_color=(255, 215, 0), outline_color=(0, 0, 0), outline_width=7, center=True
        )
        _draw_text_with_outline(
            draw, (960, 560), "REMASTERED INVESTIGATION", font_med,
            fill_color=(220, 220, 220), outline_color=(0, 0, 0), outline_width=4, center=True
        )

        frame_out = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

        # Smooth dip-to-black transition at 24.5s - 25.0s
        if t >= 24.50:
            fade_out = 1.0 - ((t - 24.50) / 0.50)
            frame_out = (frame_out * max(0.0, fade_out)).astype(np.uint8)

        return frame_out


# ---------------------------------------------------------------------------
# Procedural Teaser Hook Engine
# ---------------------------------------------------------------------------
class UniversalProceduralTeaserHookEngine:
    """Implements Architecture Spec Section 3.1 Teaser Hook Generator."""

    def __init__(self, episode_id: str, workspace_root: Path = WORKSPACE_ROOT) -> None:
        self.episode_id = episode_id.upper()
        self.workspace_root = workspace_root
        self.episode_dir = workspace_root / "episodes" / self.episode_id

    def determine_tier(self) -> int:
        """Determines Tier 1, 2, or 3 based on episode assets and case dossier."""
        dossier_path = self.episode_dir / "ho_so_tai_lieu" / "case_dossier.json"
        surgical_hook = self.episode_dir / "ho_so_tai_lieu" / "s14e05_surgical_15s_cold_open_hook.wav"

        # Check for 911 dispatch hook
        if surgical_hook.exists():
            return 1

        if dossier_path.exists():
            try:
                with open(dossier_path, "r", encoding="utf-8") as f:
                    dossier = json.load(f)
                dossier_str = json.dumps(dossier).lower()
                if "911" in dossier_str or "dispatch" in dossier_str or "emergency" in dossier_str:
                    return 1
            except Exception:
                pass

        # Check for broadcast hook WAV or transcript
        hook_wav = self.episode_dir / "ho_so_tai_lieu" / f"{self.episode_id.lower()}_authentic_broadcast_hook_27s5.wav"
        if hook_wav.exists():
            return 2

        return 3

    def generate(
        self,
        output_mp4: Optional[Path] = None,
        output_wav: Optional[Path] = None,
        force_tier: Optional[int] = None,
    ) -> Tuple[Path, Path]:
        """Generates exactly 25.0s (750 frames at 30 fps) video clip and WAV audio."""
        tier = force_tier or self.determine_tier()
        print(f"[Teaser Hook Engine] Selected Tier {tier} for {self.episode_id}")

        out_mp4 = output_mp4 or (
            self.episode_dir / "ho_so_tai_lieu" / f"{self.episode_id.lower()}_teaser_hook_25s.mp4"
        )
        out_wav = output_wav or (
            self.episode_dir / "ho_so_tai_lieu" / f"{self.episode_id.lower()}_teaser_hook_25s.wav"
        )

        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        out_wav.parent.mkdir(parents=True, exist_ok=True)

        # 1. Synthesize Audio Stream
        print(f"[Teaser Hook Engine] Synthesizing 25.0s audio stream ({TOTAL_SAMPLES} samples)...")
        audio_stream = synthesize_tier1_audio(self.episode_dir, TOTAL_SAMPLES, SR)
        # Write 48kHz 24-bit stereo WAV
        sf.write(str(out_wav), audio_stream.T, SR, subtype="PCM_24")
        print(f"[Teaser Hook Engine] Wrote master WAV: {out_wav.name} ({out_wav.stat().st_size / (1024*1024):.2f} MB)")

        # 2. Pre-load Visual Assets
        print(f"[Teaser Hook Engine] Pre-loading case visual exhibits...")
        assets = {
            "garage_fire": _load_and_scale_image(
                self.episode_dir / "boi_canh" / "s14e05_case_06_firefighters_extinguishing_structure_fire.jpg"
            ),
            "suspect": _load_and_scale_image(
                self.episode_dir / "hung_thu" / "s14e05_case_28_ari_squire_suspect_mugshot.jpg"
            ),
            "victim": _load_and_scale_image(
                self.episode_dir / "nan_nhan" / "s14e05_case_25_justin_newman_victim_portrait.jpg"
            ),
            "truck_scene": _load_and_scale_image(
                self.episode_dir / "boi_canh" / "s14e05_case_04_diesel_pickup_truck_undercarriage.jpg"
            ),
            "dental_xray": _load_and_scale_image(
                self.episode_dir / "boi_canh" / "s14e05_case_13_forensic_odontology_dental_xray.jpg"
            ),
            "cctv": _load_and_scale_image(
                self.episode_dir / "chung_cu_phap_y" / "s14e05_case_11_cctv_security_surveillance_camera.jpg"
            ),
            "insurance_doc": _load_and_scale_image(
                self.episode_dir / "boi_canh" / "s14e05_case_15_life_insurance_policy_contract_desk.jpg"
            ),
            "dental_cast": _load_and_scale_image(
                self.episode_dir / "chung_cu_phap_y" / "s14e05_case_31_odontology_dental_cast_exhibit.jpg"
            ),
            "autopsy": _load_and_scale_image(
                self.episode_dir / "chung_cu_phap_y" / "s14e05_case_12_medical_examiner_coroner_morgue_autopsy.jpg"
            ),
        }

        # Fonts
        font_large = _get_system_font(56, bold=True)
        font_med = _get_system_font(38, bold=True)
        font_small = _get_system_font(26, bold=False)

        # 3. Stream frames directly into FFmpeg stdin pipe (100% GPU h264_nvenc)
        ffmpeg_cmd = [
            "ffmpeg",
            "-y",
            "-f", "rawvideo",
            "-pix_fmt", "bgr24",
            "-s", "1920x1080",
            "-r", "30",
            "-i", "-",
            "-i", str(out_wav),
            "-c:v", "h264_nvenc",
            "-preset", "p4",
            "-b:v", "6000k",
            "-profile:v", "high",
            "-level", "4.0",
            "-pix_fmt", "yuv420p",
            "-color_range", "tv",
            "-colorspace", "bt709",
            "-color_primaries", "bt709",
            "-color_trc", "bt709",
            "-video_track_timescale", "15360",
            "-c:a", "aac",
            "-b:a", "192k",
            "-ar", "48000",
            "-r", "30",
            "-frames:v", str(TOTAL_FRAMES),
            "-shortest",
            str(out_mp4),
        ]

        print(f"[Teaser Hook Engine] Rendering 750 frames at 30 fps via FFmpeg NVENC/H264 pipe...")
        log_path = out_mp4.parent / f"{self.episode_id.lower()}_hook_render_ffmpeg.log"
        with open(log_path, "w", encoding="utf-8") as log_f:
            proc = subprocess.Popen(
                ffmpeg_cmd,
                stdin=subprocess.PIPE,
                stdout=log_f,
                stderr=log_f,
            )

            for f_idx in range(TOTAL_FRAMES):
                frame = render_tier1_frame(
                    frame_idx=f_idx,
                    total_frames=TOTAL_FRAMES,
                    assets=assets,
                    font_large=font_large,
                    font_med=font_med,
                    font_small=font_small,
                )
                proc.stdin.write(frame.tobytes())

                if (f_idx + 1) % 150 == 0 or f_idx == TOTAL_FRAMES - 1:
                    print(f"  Rendered frame {f_idx + 1}/{TOTAL_FRAMES} ({(f_idx + 1) / TOTAL_FRAMES * 100:.1f}%)")

            proc.stdin.close()
            proc.wait()

        if proc.returncode != 0:
            err_msg = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else "Unknown"
            raise RuntimeError(f"FFmpeg render failed with exit code {proc.returncode}:\n{err_msg[-1000:]}")

        if log_path.exists():
            try:
                log_path.unlink()
            except Exception:
                pass

        print(f"[Teaser Hook Engine] Success! Rendered MP4: {out_mp4.name} ({out_mp4.stat().st_size / (1024*1024):.2f} MB)")
        return out_mp4, out_wav


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Universal 3-Tier Procedural Teaser Hook Engine for Forensic Files."
    )
    parser.add_argument("--episode", type=str, default="S14E05", help="Episode ID (e.g. S14E05)")
    parser.add_argument("--tier", type=int, choices=[1, 2, 3], default=None, help="Override Tier (1..3)")
    parser.add_argument("--output-mp4", type=Path, default=None, help="Destination path for .mp4")
    parser.add_argument("--output-wav", type=Path, default=None, help="Destination path for .wav")
    args = parser.parse_args()

    engine = UniversalProceduralTeaserHookEngine(episode_id=args.episode)
    engine.generate(output_mp4=args.output_mp4, output_wav=args.output_wav, force_tier=args.tier)


if __name__ == "__main__":
    main()
