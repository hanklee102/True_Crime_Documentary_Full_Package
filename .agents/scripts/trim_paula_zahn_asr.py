"""
Faster-Whisper ASR Trimmer for On the Case with Paula Zahn.
Scans source audio to identify and excise:
1. Paula Zahn's opening studio monologue ("Hi, I'm Paula Zahn...", show title)
2. Network commercial bumpers ("On the Case will return...", "Investigation Discovery", etc.)
3. Host outro monologue in closing minutes.
Outputs a clean trim manifest with timestamps.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

if os.name == "nt":
    try:
        from ctypes import wintypes
        _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _k32.GetCurrentProcess.restype = wintypes.HANDLE
        _k32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        _k32.SetPriorityClass.restype = wintypes.BOOL
        _k32.SetPriorityClass(_k32.GetCurrentProcess(), 0x00004000)
    except Exception:
        pass

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)


def extract_audio_wav(video_path: Path, wav_path: Path) -> Path:
    if wav_path.exists() and wav_path.stat().st_size > 1000:
        print(f"[ASR Trimmer] Using existing audio WAV: {wav_path}")
        return wav_path

    print(f"[ASR Trimmer] Extracting 16kHz mono WAV from {video_path.name}...")
    cmd = [
        "ffmpeg", "-y",
        "-i", str(video_path),
        "-vn",
        "-acodec", "pcm_s16le",
        "-ar", "16000",
        "-ac", "1",
        str(wav_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    print(f"[ASR Trimmer] Extracted WAV: {wav_path.stat().st_size / (1024*1024):.1f} MB")
    return wav_path


def transcribe_and_detect_trims(wav_path: Path, model_size: str = "large-v3-turbo") -> Dict[str, Any]:
    import ctranslate2
    from faster_whisper import WhisperModel

    has_cuda = ctranslate2.get_cuda_device_count() > 0
    actual_device = "cuda" if has_cuda else "cpu"
    compute_type = "float16" if has_cuda else "int8"

    print(f"[ASR Trimmer] Loading Faster-Whisper ({model_size}, {actual_device}, {compute_type}, cpu_threads=2)...")
    try:
        model = WhisperModel(model_size, device=actual_device, compute_type=compute_type, cpu_threads=2)
    except Exception as e:
        if actual_device == "cuda":
            print(f"[ASR Trimmer Warning] CUDA load failed ({e}), falling back to CPU int8...")
            model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=2)
        else:
            raise

    print("[ASR Trimmer] Transcribing full audio with beam_size=5 and word timestamps...")
    segments, info = model.transcribe(
        str(wav_path),
        word_timestamps=True,
        beam_size=5,
        vad_filter=True,
        vad_parameters=dict(min_silence_duration_ms=500),
    )

    all_segments: List[Dict[str, Any]] = []
    duration_sec = float(info.duration)
    print(f"[ASR Trimmer] Audio duration: {duration_sec:.2f}s ({duration_sec/60:.2f} min)")

    # Regex patterns
    host_name_variants = (
        r"(?:paula\s*zahn|paula\s*zon|paulazon|paul\s*lozon|paula\s*son|paul\s*ison|"
        r"paul\s*isan|paul\s*asan|paul\s*asen|paul\s*azan|paula\s*zan|paul\s*zan)"
    )
    re_host_intro = re.compile(rf"\b(hi|hello|welcome|i'?m)\s+(?:{host_name_variants}|paula|paul)\b", re.IGNORECASE)
    re_show_title = re.compile(rf"\bon\s+the\s+case(\s+with\s+{host_name_variants})?\b", re.IGNORECASE)
    re_id_network = re.compile(r"\b(investigation\s+discovery|id\s+go|id\s+network)\b", re.IGNORECASE)
    re_bumper_out = re.compile(r"\b(will\s+return\s+in\s+a\s+moment|we'?ll\s+be\s+right\s+back|coming\s+up\s+on\s+the\s+case|stay\s+tuned)\b", re.IGNORECASE)
    re_bumper_in = re.compile(r"\b(welcome\s+back\s+to\s+on\s+the\s+case|now\s+back\s+to\s+on\s+the\s+case)\b", re.IGNORECASE)
    re_host_outro = re.compile(
        rf"\b(thank\s+you\s+for\s+watching|thanks\s+for\s+watching|i'?m\s+(?:{host_name_variants}|paula|paul)|{host_name_variants}|official\s+page\s+on\s+facebook|good\s+night|join\s+us\s+next\s+time)\b",
        re.IGNORECASE,
    )

    intro_end_candidate = 0.0
    outro_start_candidate = duration_sec
    bumper_ranges: List[Tuple[float, float, str]] = []

    for seg in segments:
        text = seg.text.strip()
        t0 = float(seg.start)
        t1 = float(seg.end)
        seg_dict = {
            "start": round(t0, 3),
            "end": round(t1, 3),
            "text": text,
            "words": [
                {"start": round(float(w.start), 3), "end": round(float(w.end), 3), "word": w.word}
                for w in (seg.words or [])
            ],
        }
        all_segments.append(seg_dict)

        # Check Host Intro in the opening 180 seconds
        if t0 < 180.0:
            if re_host_intro.search(text) or re_show_title.search(text) or re_id_network.search(text):
                print(f"  [INTRO DETECTED @ {t0:.2f}s - {t1:.2f}s]: {text}")
                # Cut slightly after Paula finishes introducing the show
                intro_end_candidate = max(intro_end_candidate, t1 + 1.0)

        # Check Bumper in the middle of the episode
        if 180.0 <= t0 <= (duration_sec - 180.0):
            if re_bumper_out.search(text) or re_id_network.search(text):
                print(f"  [BUMPER OUT DETECTED @ {t0:.2f}s - {t1:.2f}s]: {text}")
                bumper_ranges.append((max(0.0, t0 - 0.5), t1 + 0.5, "bumper_out"))
            elif re_bumper_in.search(text):
                print(f"  [BUMPER IN DETECTED @ {t0:.2f}s - {t1:.2f}s]: {text}")
                bumper_ranges.append((t0 - 0.5, t1 + 0.5, "bumper_in"))

        # Check Host Outro in the final 240 seconds
        if t0 >= (duration_sec - 240.0):
            if re_host_outro.search(text) or (re_host_intro.search(text) and t0 >= duration_sec - 180.0):
                print(f"  [OUTRO DETECTED @ {t0:.2f}s - {t1:.2f}s]: {text}")
                outro_start_candidate = min(outro_start_candidate, max(0.0, t0 - 1.0))

    # If intro was detected, align cut to first speech pause after intro
    start_time = intro_end_candidate
    end_time = outro_start_candidate

    print(f"\n[ASR Trimmer Summary]")
    print(f"  Raw Duration: {duration_sec:.2f}s")
    print(f"  Detected Intro End Cut: {start_time:.2f}s")
    print(f"  Detected Outro Start Cut: {end_time:.2f}s")
    print(f"  Bumper Cuts: {len(bumper_ranges)} ranges")
    print(f"  Trimmed Net Duration: {(end_time - start_time):.2f}s ({(end_time - start_time)/60:.2f} min)")

    return {
        "raw_duration_sec": duration_sec,
        "intro_end_sec": start_time,
        "outro_start_sec": end_time,
        "trimmed_duration_sec": end_time - start_time,
        "bumper_ranges": bumper_ranges,
        "segments": all_segments,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Paula Zahn Faster-Whisper ASR Trimmer")
    parser.add_argument("--input", required=True, help="Input video file path")
    parser.add_argument("--out-manifest", required=True, help="Output JSON trim manifest")
    parser.add_argument("--model", default="large-v3-turbo", help="Whisper model size (default: large-v3-turbo)")
    args = parser.parse_args()

    input_path = Path(args.input)
    manifest_path = Path(args.out_manifest)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)

    wav_path = input_path.with_suffix(".wav")
    extract_audio_wav(input_path, wav_path)

    result = transcribe_and_detect_trims(wav_path, model_size=args.model)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"[ASR Trimmer] Saved trim manifest to {manifest_path}")


if __name__ == "__main__":
    main()
