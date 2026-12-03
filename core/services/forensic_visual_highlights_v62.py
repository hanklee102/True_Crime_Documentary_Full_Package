"""
core/services/forensic_visual_highlights_v62.py

V6.2 Naked-Eye Forensic Visual Highlights Engine (S01..S14 Universal):
  1. `documentHighlights` on flat printed-document `IMAGE` slots (`RapidOCR` DirectML rotated bounding boxes,
     0.0px Ken Burns slip, `mix-blend-mode: multiply` warm highlighter ink + `#F43F5E` forensic underline,
     0% portrait hits via path + YuNet biometric face veto, `parallaxIntensity <= 0.06` lock).
  2. `crime-scene-map` tactical geospatial vector HUD cards anchored to dossier + Whisper location / route cues
     (3-tier guaranteed non-colliding placement solver: 0% witness cutaway overlap, 0% same-corner HUD collision,
      WCAG AA `rgba(8, 14, 26, 0.94)`).
  3. `forensic-waveform` 48-bin real WAV RMS voiceprint telemetry HUD cards (`soundfile.SoundFile` PCM_24-safe)
     anchored to 911/dispatch/interrogation/testimony cues with real Whisper context.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import soundfile as sf

cv2.setNumThreads(2)
try:
    import torch

    torch.set_num_threads(2)
except ImportError:
    pass

PKG_ROOT = Path(__file__).resolve().parents[2]
WCAG_HUD_BG = "rgba(8, 14, 26, 0.94)"
_AUTO_WAV: Any = object()


def _is_s14e05_frozen_reference(
    timeline: dict[str, Any] | None = None,
    repo_root: Path = PKG_ROOT,
) -> bool:
    """Returns True only while S14E05 remains the frozen V5 baseline (before unlock/V6.5 upgrade)."""
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    if isinstance(timeline, dict):
        ntc = timeline.get("narrativeTensionCurve")
        if isinstance(ntc, list) and len(ntc) >= 8:
            return False
        for t in timeline.get("textLayers") or []:
            if isinstance(t, dict) and str(t.get("stylePreset") or "") == "crime-scene-map":
                return False
    hyg_fp = Path(repo_root) / "episodes" / "S14E05" / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    if hyg_fp.is_file():
        try:
            mf = json.loads(hyg_fp.read_text(encoding="utf-8"))
            if isinstance(mf, dict) and int(mf.get("version") or 0) >= 2:
                return False
        except Exception:
            pass
    return True

US_STATE_DATA: dict[str, tuple[str, str]] = {
    "alabama": ("AL", "32.81°N · 86.79°W"),
    "alaska": ("AK", "61.37°N · 152.40°W"),
    "arizona": ("AZ", "33.73°N · 111.43°W"),
    "arkansas": ("AR", "34.97°N · 92.37°W"),
    "california": ("CA", "36.12°N · 119.68°W"),
    "colorado": ("CO", "39.06°N · 105.31°W"),
    "connecticut": ("CT", "41.60°N · 72.76°W"),
    "delaware": ("DE", "39.32°N · 75.51°W"),
    "district of columbia": ("DC", "38.91°N · 77.04°W"),
    "florida": ("FL", "27.77°N · 81.69°W"),
    "georgia": ("GA", "33.04°N · 83.64°W"),
    "hawaii": ("HI", "21.09°N · 157.50°W"),
    "idaho": ("ID", "44.24°N · 114.48°W"),
    "illinois": ("IL", "40.35°N · 88.99°W"),
    "indiana": ("IN", "39.85°N · 86.26°W"),
    "iowa": ("IA", "42.01°N · 93.21°W"),
    "kansas": ("KS", "38.53°N · 96.73°W"),
    "kentucky": ("KY", "37.67°N · 84.67°W"),
    "louisiana": ("LA", "31.17°N · 91.87°W"),
    "maine": ("ME", "44.69°N · 69.38°W"),
    "maryland": ("MD", "39.06°N · 76.80°W"),
    "massachusetts": ("MA", "42.23°N · 71.53°W"),
    "michigan": ("MI", "43.33°N · 84.54°W"),
    "minnesota": ("MN", "45.69°N · 93.90°W"),
    "mississippi": ("MS", "32.74°N · 89.68°W"),
    "missouri": ("MO", "38.46°N · 92.29°W"),
    "montana": ("MT", "46.92°N · 110.45°W"),
    "nebraska": ("NE", "41.13°N · 98.27°W"),
    "nevada": ("NV", "38.31°N · 117.06°W"),
    "new hampshire": ("NH", "43.45°N · 71.56°W"),
    "new jersey": ("NJ", "40.30°N · 74.52°W"),
    "new mexico": ("NM", "34.84°N · 106.25°W"),
    "new york": ("NY", "42.17°N · 74.95°W"),
    "north carolina": ("NC", "35.63°N · 79.81°W"),
    "north dakota": ("ND", "47.53°N · 99.78°W"),
    "ohio": ("OH", "40.39°N · 82.76°W"),
    "oklahoma": ("OK", "35.57°N · 96.93°W"),
    "oregon": ("OR", "44.57°N · 122.07°W"),
    "pennsylvania": ("PA", "40.59°N · 77.21°W"),
    "rhode island": ("RI", "41.68°N · 71.51°W"),
    "south carolina": ("SC", "33.86°N · 80.95°W"),
    "south dakota": ("SD", "44.30°N · 99.44°W"),
    "tennessee": ("TN", "35.75°N · 86.69°W"),
    "texas": ("TX", "31.05°N · 97.56°W"),
    "utah": ("UT", "40.15°N · 111.86°W"),
    "vermont": ("VT", "44.05°N · 72.71°W"),
    "virginia": ("VA", "37.77°N · 78.17°W"),
    "washington": ("WA", "47.40°N · 121.49°W"),
    "west virginia": ("WV", "38.49°N · 80.95°W"),
    "wisconsin": ("WI", "44.27°N · 89.62°W"),
    "wyoming": ("WY", "42.76°N · 107.30°W"),
    "ontario": ("ON", "44.00°N · 79.50°W"),
    "british columbia": ("BC", "49.28°N · 123.12°W"),
    "alberta": ("AB", "53.54°N · 113.49°W"),
    "quebec": ("QC", "46.81°N · 71.21°W"),
}
US_ABBR_TO_NAME: dict[str, str] = {abbr: name.title() for name, (abbr, _) in US_STATE_DATA.items()}

FORENSIC_DOC_KEYWORDS: tuple[str, ...] = (
    "policy",
    "insurance",
    "certificate",
    "beneficiary",
    "amount",
    "liability",
    "zurich",
    "signed",
    "signature",
    "account",
    "statement",
    "autopsy",
    "toxicology",
    "pathology",
    "coroner",
    "examiner",
    "medical",
    "evidence",
    "exhibit",
    "report",
    "check",
    "payable",
    "deposit",
    "withdrawal",
    "balance",
    "ledger",
    "bank",
    "receipt",
    "invoice",
    "hotel",
    "motel",
    "registration",
    "phone",
    "telephone",
    "cellular",
    "billing",
    "call",
    "dna",
    "laboratory",
    "profile",
    "allele",
    "locus",
    "fingerprint",
    "latent",
    "ballistic",
    "caliber",
    "casing",
    "court",
    "district",
    "superior",
    "circuit",
    "verdict",
    "guilty",
    "indictment",
    "affidavit",
    "subpoena",
    "warrant",
    "sworn",
    "testimony",
    "deposition",
    "police",
    "sheriff",
    "department",
    "detective",
    "investigator",
    "homicide",
    "incident",
    "offense",
    "case",
    "arrest",
    "custody",
    "chain",
    "property",
    "contract",
    "will",
    "estate",
    "letter",
    "diary",
    "journal",
    "profiling",
    "geographic",
    "enforcement",
    "forensic",
    "criminal",
    "behavioral",
    "analysis",
    "tool",
    "$",
)

DOC_FILENAME_HINTS: tuple[str, ...] = (
    "doc",
    "report",
    "letter",
    "note",
    "record",
    "log",
    "receipt",
    "policy",
    "certificate",
    "file",
    "ledger",
    "chart",
    "form",
    "page",
    "print",
    "fax",
    "check",
    "statement",
    "autopsy",
    "dna",
    "lab",
    "court",
    "warrant",
    "exhibit",
    "affidavit",
    "inv_",
)

PORTRAIT_FILENAME_VETO: tuple[str, ...] = (
    "/nan_nhan/",
    "/hung_thu/",
    "portrait",
    "mugshot",
    "headshot",
    "victim_",
    "suspect_",
    "perp_",
    "perpetrator",
)

_YUNET_SINGLETON: Any = False


def _get_yunet_detector() -> Any:
    global _YUNET_SINGLETON
    if _YUNET_SINGLETON is not False:
        return _YUNET_SINGLETON
    candidates = [
        PKG_ROOT / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx",
        PKG_ROOT / "models" / "face_detection_yunet_2023mar.onnx",
        PKG_ROOT / "Forensic_Files_iOS27_App" / "models" / "face_detection_yunet_2023mar.onnx",
        PKG_ROOT / "assets" / "models" / "face_detection_yunet_2023mar.onnx",
    ]
    for mp in candidates:
        if mp.is_file() and hasattr(cv2, "FaceDetectorYN"):
            try:
                _YUNET_SINGLETON = cv2.FaceDetectorYN.create(str(mp), "", (320, 320), 0.50, 0.3, 5000)
                return _YUNET_SINGLETON
            except Exception:
                pass
    _YUNET_SINGLETON = None
    return None


def _load_rapidocr_init():
    mod_path = PKG_ROOT / "core" / "services" / "rapidocr_chyron_auditor.py"
    qual = "core.services.rapidocr_chyron_auditor"
    existing = sys.modules.get(qual)
    if existing is not None and hasattr(existing, "init_dml_rapidocr"):
        return existing.init_dml_rapidocr
    spec = importlib.util.spec_from_file_location(qual, str(mod_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual] = mod
    spec.loader.exec_module(mod)
    return mod.init_dml_rapidocr


def _load_osm_map_builder():
    mod_path = PKG_ROOT / "core" / "services" / "osm_case_map_builder.py"
    qual = "_root_osm_case_map_builder"
    existing = sys.modules.get(qual)
    if existing is not None and hasattr(existing, "build_case_dynamic_maps"):
        return existing
    spec = importlib.util.spec_from_file_location(qual, str(mod_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual] = mod
    spec.loader.exec_module(mod)
    return mod


def _resolve_media_to_disk(src: str, repo_root: Path = PKG_ROOT) -> Path | None:
    clean = str(src or "").replace("\\", "/").lstrip("/")
    if not clean:
        return None
    rel = clean[len("media/") :] if clean.startswith("media/") else clean
    for cand in (
        repo_root / rel,
        repo_root / "Forensic_Files_iOS27_App" / rel,
        repo_root / "Remotion_Studio" / "public" / clean,
    ):
        if cand.is_file():
            return cand
    return None


def _truncate_clean(text: str, max_len: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip(" ·,-–—:")
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rstrip(" ·,-–—:")
    if " " in cut and len(cut) >= 10:
        word_cut = cut.rsplit(" ", 1)[0].rstrip(" ·,-–—:")
        if len(word_cut) >= int(max_len * 0.58):
            return word_cut
    return cut


def compute_merged_witness_gaps(
    overlays: list[dict[str, Any]],
    witness_windows: list[dict[str, Any]] | None = None,
    duration_sec: float = 0.0,
    min_gap_sec: float = 0.50,
) -> list[tuple[float, float]]:
    """
    Computes merged open Track V1 witness intervals across multi-track overlays AND unions
    any declared `witnessWindows` so concurrent overlays or leading/trailing cutaways are never missed.
    """
    enabled = sorted(
        [
            o
            for o in (overlays or [])
            if isinstance(o, dict)
            and o.get("enabled", True) is not False
            and float(o.get("endSec", 0.0)) > float(o.get("startSec", 0.0))
        ],
        key=lambda x: (float(x.get("startSec", 0.0)), float(x.get("endSec", 0.0))),
    )
    merged_cov: list[list[float]] = []
    for ov in enabled:
        s = float(ov.get("startSec", 0.0))
        e = float(ov.get("endSec", 0.0))
        if not merged_cov or s > merged_cov[-1][1] + 0.015:
            merged_cov.append([s, e])
        else:
            merged_cov[-1][1] = max(merged_cov[-1][1], e)

    raw_gaps: list[tuple[float, float]] = []
    curr = 0.0
    for s, e in merged_cov:
        if s - curr > min_gap_sec:
            raw_gaps.append((round(curr, 3), round(s, 3)))
        curr = max(curr, e)
    if duration_sec > 0.0 and curr >= 15.0 and (duration_sec - curr) > min_gap_sec and (duration_sec - curr) <= 12.0:
        raw_gaps.append((round(curr, 3), round(duration_sec, 3)))

    for ww in witness_windows or []:
        if not isinstance(ww, dict):
            continue
        ws = float(ww.get("startSec", ww.get("start_sec", 0.0)))
        we = float(ww.get("endSec", ww.get("end_sec", 0.0)))
        if we - ws > 0.30:
            raw_gaps.append((round(ws, 3), round(we, 3)))

    if not raw_gaps:
        return []
    raw_gaps.sort(key=lambda g: (g[0], g[1]))
    merged_gaps: list[list[float]] = []
    for gs, ge in raw_gaps:
        if not merged_gaps or gs > merged_gaps[-1][1] + 0.02:
            merged_gaps.append([gs, ge])
        else:
            merged_gaps[-1][1] = max(merged_gaps[-1][1], ge)
    return [(round(g[0], 3), round(g[1], 3)) for g in merged_gaps]


def _compute_witness_gaps(
    overlays: list[dict[str, Any]],
    witness_windows: list[dict[str, Any]] | None = None,
    duration_sec: float = 0.0,
) -> list[tuple[float, float]]:
    return compute_merged_witness_gaps(overlays, witness_windows=witness_windows, duration_sec=duration_sec, min_gap_sec=0.50)


def _synthetic_placeholder_waveform_bins(start_sec: float, bins: int = 48) -> list[float]:
    return [
        round(0.24 + 0.58 * abs(math.sin(i * 0.49 + start_sec * 0.1)), 3)
        for i in range(bins)
    ]


def is_synthetic_sine_waveform_bins(bins: list[Any] | None, start_sec: float | None = None) -> bool:
    """Returns True if `bins` matches the unrefreshed `wav_path=None` placeholder sine pattern."""
    if not isinstance(bins, list) or len(bins) < 8:
        return True
    try:
        arr = [float(x) for x in bins]
    except Exception:
        return True
    if any(not math.isfinite(v) for v in arr):
        return True
    if start_sec is not None:
        expected = _synthetic_placeholder_waveform_bins(float(start_sec), bins=len(arr))
        if max(abs(a - b) for a, b in zip(arr, expected)) <= 0.002:
            return True
    # Phase-agnostic check for exact `0.24 + 0.58 * |sin(i * 0.49 + phi)|` curve (period = pi)
    if len(arr) >= 24:
        for step in range(0, 315):
            phi = step * 0.01
            cand = [round(0.24 + 0.58 * abs(math.sin(i * 0.49 + phi)), 3) for i in range(len(arr))]
            if max(abs(a - b) for a, b in zip(arr, cand)) <= 0.008:
                return True
    return False


def _compute_wav_global_ref(sf_obj: sf.SoundFile) -> float:
    """Deterministically estimates the 99.5th-percentile amplitude of a WAV file in <15ms using 80 strided blocks."""
    total_frames = int(sf_obj.frames)
    if total_frames <= 0:
        return 1.0
    chunk_len = min(4096, total_frames)
    n_chunks = min(80, max(1, total_frames // max(1, chunk_len)))
    samples: list[np.ndarray] = []
    for k in range(n_chunks):
        pos = int((k * max(0, total_frames - chunk_len)) // max(1, n_chunks - 1)) if n_chunks > 1 else 0
        sf_obj.seek(pos)
        blk = sf_obj.read(chunk_len, dtype="float32", always_2d=True)
        if blk.size > 0:
            mono_blk = blk.mean(axis=1)
            samples.append(np.abs(mono_blk))
    if not samples:
        return 1.0
    cat = np.concatenate(samples)
    ref = float(np.percentile(cat, 99.5)) if cat.size else 1.0
    return max(ref, 1e-4)


def _extract_wav_window_rms_bins(
    sf_obj: sf.SoundFile,
    global_ref: float,
    start_sec: float,
    end_sec: float,
    bins: int = 48,
) -> list[float]:
    sr = int(sf_obj.samplerate)
    total_frames = int(sf_obj.frames)
    if sr <= 0 or total_frames <= 0:
        return _synthetic_placeholder_waveform_bins(start_sec, bins=bins)
    i0 = max(0, min(total_frames - 1, int(round(start_sec * sr))))
    i1 = max(i0 + 1, min(total_frames, int(round(end_sec * sr))))
    sf_obj.seek(i0)
    seg_2d = sf_obj.read(i1 - i0, dtype="float32", always_2d=True)
    if seg_2d.size == 0:
        return _synthetic_placeholder_waveform_bins(start_sec, bins=bins)
    mono = seg_2d.mean(axis=1)
    chunks = np.array_split(mono, bins)
    rms = [float(np.sqrt(np.mean(c * c))) if len(c) else 0.0 for c in chunks]
    local_mx = max(rms) if rms else 0.0
    denom = max(local_mx * 1.02, global_ref * 0.42, 1e-5)
    normed = [round(max(0.09, min(0.99, (v / denom) ** 0.72)), 3) for v in rms]
    # Guarantee dynamic visual relief even on whispered 911 segments
    lo, hi = min(normed), max(normed)
    if local_mx > 1e-6 and (hi - lo) < 0.08 and len(set(rms)) > 1:
        r_lo, r_hi = min(rms), max(rms)
        span = max(r_hi - r_lo, 1e-6)
        normed = [round(0.14 + 0.76 * (((v - r_lo) / span) ** 0.78), 3) for v in rms]
    return normed


def extract_waveform_bins_batch(
    wav_path: Path | None,
    windows: list[tuple[float, float]],
    bins: int = 48,
) -> list[list[float]]:
    """Extracts 48-bin RMS envelopes across multiple windows from PCM_16/PCM_24/FLOAT WAVs via `soundfile`."""
    if not windows:
        return []
    if wav_path is None or not Path(wav_path).is_file():
        return [_synthetic_placeholder_waveform_bins(ws, bins=bins) for ws, _ in windows]
    try:
        with sf.SoundFile(str(wav_path), mode="r") as sf_obj:
            global_ref = _compute_wav_global_ref(sf_obj)
            return [_extract_wav_window_rms_bins(sf_obj, global_ref, ws, we, bins=bins) for ws, we in windows]
    except Exception:
        # Fallback via PyAV if an exotic container was named .wav
        try:
            import av

            container = av.open(str(wav_path))
            a_stream = container.streams.audio[0]
            sr = int(a_stream.rate or 48000)
            chunks_all: list[np.ndarray] = []
            for frame in container.decode(a_stream):
                arr = frame.to_ndarray().astype(np.float32)
                mono_f = arr.mean(axis=0) if arr.ndim > 1 else arr
                chunks_all.append(mono_f)
            container.close()
            full_mono = np.concatenate(chunks_all) if chunks_all else np.zeros(0, dtype=np.float32)
            if full_mono.size > 0:
                peak = max(float(np.percentile(np.abs(full_mono), 99.5)), 1e-5)
                out_av: list[list[float]] = []
                for ws, we in windows:
                    i0 = max(0, min(len(full_mono) - 1, int(round(ws * sr))))
                    i1 = max(i0 + 1, min(len(full_mono), int(round(we * sr))))
                    parts = np.array_split(full_mono[i0:i1], bins)
                    rms = [float(np.sqrt(np.mean(c * c))) if len(c) else 0.0 for c in parts]
                    denom = max(max(rms) * 1.02 if rms else 0.0, peak * 0.42, 1e-5)
                    out_av.append([round(max(0.09, min(0.99, (v / denom) ** 0.72)), 3) for v in rms])
                return out_av
        except Exception:
            pass
        return [_synthetic_placeholder_waveform_bins(ws, bins=bins) for ws, _ in windows]


def refresh_v62_waveform_bins_in_memory(timeline: dict[str, Any], wav_path: Path) -> int:
    """Refreshes `waveformBins` in-place on `timeline['textLayers']` from `wav_path` (PCM_24-safe)."""
    if not isinstance(timeline, dict) or not wav_path.is_file():
        return 0
    wf_layers = [
        lyr
        for lyr in (timeline.get("textLayers") or [])
        if isinstance(lyr, dict) and str(lyr.get("stylePreset") or "") == "forensic-waveform"
    ]
    if not wf_layers:
        return 0
    windows = [
        (float(lyr.get("startSec", 0.0)), float(lyr.get("endSec", float(lyr.get("startSec", 0.0)) + 5.0)))
        for lyr in wf_layers
    ]
    batch_bins = extract_waveform_bins_batch(wav_path, windows, bins=48)
    updated = 0
    for lyr, new_bins in zip(wf_layers, batch_bins):
        if lyr.get("waveformBins") != new_bins:
            lyr["waveformBins"] = new_bins
            updated += 1
    return updated


def refresh_v62_waveform_bins_from_wav(
    timeline_path: Path,
    wav_path: Path,
    *,
    repo_root: Path | None = None,
) -> int:
    """
    Refreshes `waveformBins` on any `forensic-waveform` layers in `timeline_path` using the mastered
    `wav_path` (`PCM_24`-safe via `soundfile.SoundFile`).
    """
    if not (timeline_path.is_file() and wav_path.is_file()):
        return 0
    tl = json.loads(timeline_path.read_text(encoding="utf-8"))
    updated = refresh_v62_waveform_bins_in_memory(tl, wav_path)
    if updated > 0:
        timeline_path.write_text(json.dumps(tl, indent=2, ensure_ascii=False), encoding="utf-8")
    return updated


def _disabled_text_ids(timeline: dict[str, Any] | None) -> set[str]:
    if not isinstance(timeline, dict):
        return set()
    return {
        str(ov.get("targetId") or "")
        for ov in (timeline.get("overrides") or [])
        if isinstance(ov, dict) and str(ov.get("targetType") or "") == "text" and ov.get("enabled") is False
    }


def _is_window_clear(
    start_sec: float,
    end_sec: float,
    position: str,
    witness_gaps: list[tuple[float, float]],
    existing_layers: list[dict[str, Any]],
    disabled_ids: set[str] | None = None,
    wit_pad: float = 0.25,
    same_pos_pad: float = 0.45,
) -> bool:
    dis = disabled_ids or set()
    for gs, ge in witness_gaps:
        if start_sec < ge + wit_pad and end_sec > gs - wit_pad:
            return False
    simultaneous = 0
    for lyr in existing_layers:
        if lyr.get("enabled", True) is False:
            continue
        lid = str(lyr.get("id") or "")
        if lid and lid in dis:
            continue
        ls = float(lyr.get("startSec", 0.0))
        le = float(lyr.get("endSec", 0.0))
        if start_sec < le + same_pos_pad and end_sec > ls - same_pos_pad:
            if str(lyr.get("position") or "bottom-left") == position:
                return False
            if str(lyr.get("stylePreset") or "") in ("crime-scene-map", "forensic-waveform"):
                return False
            simultaneous += 1
            if simultaneous >= 2:
                return False
    return True


def _fit_safe_window_near_anchor(
    anchor_sec: float,
    desired_dur: float,
    preferred_positions: tuple[str, ...],
    witness_gaps: list[tuple[float, float]],
    existing_layers: list[dict[str, Any]],
    duration_sec: float,
    disabled_ids: set[str] | None = None,
) -> tuple[float, float, str] | None:
    """
    3-Tier Guaranteed Non-Colliding Placement Solver:
      - Tier 1: Deterministic local search (`0.0s .. ±45.0s`) on `preferred_positions` (keeps S13E01 100% locked).
      - Tier 2: Full-episode clean non-witness span scan across `preferred_positions` + all 4 corners sorted by `|mid - anchor|`.
      - Tier 3: Adaptive duration step-down (`5.4s -> 4.4s -> 3.8s`) for ultra-dense witness/HUD timelines.
    """
    min_t = 20.0
    max_t = max(min_t + desired_dur + 1.0, duration_sec - 8.0)

    # Tier 1: Deterministic local search around anchor_sec
    tier1_offsets: list[float] = [0.0, -0.8, 0.8, -1.8, 1.8, -3.2, 3.2, -5.0, 5.0, -7.5, 7.5]
    for step_s in range(9, 46, 2):
        tier1_offsets.extend([-float(step_s), float(step_s)])

    for pos in preferred_positions:
        for off in tier1_offsets:
            s = round(max(min_t, min(max_t - desired_dur, anchor_sec + off)), 2)
            e = round(s + desired_dur, 2)
            if e <= s + 3.2:
                continue
            if _is_window_clear(s, e, pos, witness_gaps, existing_layers, disabled_ids=disabled_ids, wit_pad=0.25, same_pos_pad=0.45):
                return s, e, pos

    # Build clean non-witness intervals across [min_t, max_t]
    all_positions: list[str] = list(preferred_positions) + [
        p for p in ("top-right", "bottom-right", "top-left", "bottom-left") if p not in preferred_positions
    ]

    for cand_dur, same_pad in (
        (desired_dur, 0.45),
        (min(desired_dur, 5.40), 0.35),
        (min(desired_dur, 4.40), 0.30),
        (min(desired_dur, 3.80), 0.25),
    ):
        wit_pad = 0.25
        clean_spans: list[tuple[float, float]] = []
        cur = min_t
        for gs, ge in witness_gaps:
            b_s = gs - wit_pad
            b_e = ge + wit_pad
            if b_e <= cur:
                continue
            if b_s > cur:
                span_end = min(max_t, b_s)
                if span_end - cur >= cand_dur:
                    clean_spans.append((cur, span_end))
            cur = max(cur, b_e)
            if cur >= max_t:
                break
        if max_t - cur >= cand_dur:
            clean_spans.append((cur, max_t))

        candidates: list[tuple[float, int, float, str]] = []
        for sp_s, sp_e in clean_spans:
            t_cursor = sp_s
            while t_cursor + cand_dur <= sp_e + 1e-6:
                s_cand = round(t_cursor, 2)
                mid = s_cand + cand_dur * 0.5
                dist = abs(mid - anchor_sec)
                for p_rank, pos in enumerate(all_positions):
                    candidates.append((dist + p_rank * 4.0, p_rank, s_cand, pos))
                t_cursor += 0.60

        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        for _, _, s_cand, pos in candidates:
            e_cand = round(s_cand + cand_dur, 2)
            if _is_window_clear(
                s_cand,
                e_cand,
                pos,
                witness_gaps,
                existing_layers,
                disabled_ids=disabled_ids,
                wit_pad=wit_pad,
                same_pos_pad=same_pad,
            ):
                return s_cand, e_cand, pos

    return None


def is_portrait_slot_or_image(src: str, img_bgr: np.ndarray | None = None) -> bool:
    """Hard portrait veto: path tokens + YuNet biometric face detection (`0%` portrait documentHighlights)."""
    src_low = str(src or "").replace("\\", "/").lower()
    if any(tok in src_low for tok in PORTRAIT_FILENAME_VETO):
        return True
    if img_bgr is None or img_bgr.size == 0:
        return False
    h, w = img_bgr.shape[:2]
    if h < 64 or w < 64:
        return False
    detector = _get_yunet_detector()
    if detector is not None:
        try:
            scale = min(1.0, 640.0 / float(max(h, w)))
            rw = max(64, int(round(w * scale)))
            rh = max(64, int(round(h * scale)))
            resized = cv2.resize(img_bgr, (rw, rh), interpolation=cv2.INTER_AREA) if scale < 1.0 else img_bgr
            detector.setInputSize((rw, rh))
            _, faces = detector.detect(resized)
            if faces is not None and len(faces) > 0:
                img_area = float(rw * rh)
                for fc in faces:
                    fw = max(0.0, float(fc[2]))
                    fh = max(0.0, float(fc[3]))
                    score = float(fc[14]) if len(fc) >= 15 else 0.0
                    area_ratio = (fw * fh) / max(1.0, img_area)
                    if (score >= 0.52 and area_ratio >= 0.016) or (score >= 0.72 and area_ratio >= 0.008):
                        return True
        except Exception:
            pass
    return False


_ONSCREEN_EP_LEAK_RE = re.compile(
    r"(?i)(\bS\d{1,2}\s*[-·._]?\s*E\d{1,2}\b|\bSeason\s+\d+\b|\bEpisode\s+\d+\b|\bEp\.?\s*\d+\b|\bForensic\s+Files\b|\bMedical\s+Detectives\b)"
)

_NON_PERSON_NAME_RE = re.compile(
    r"(?i)\b(surviving|victims?|multiple|several|unidentified|unknown|anonymous|patients?|residents?|"
    r"passengers?|citizens?|women|men|children|case|episode|season|forensic|files|badge|deceit|"
    r"medical|detectives|suspects?|perpetrators?|defendants?|investigation|jurisdiction)\b"
)
_NON_PERSON_PREP_RE = re.compile(r"(?i)\s+(?:in|of|from|at|near)\s+")

_PERSON_TOKEN_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "from", "near", "into", "over", "under",
        "mrs", "miss", "mr", "ms", "dr", "jr", "sr", "ii", "iii", "iv", "esq", "rev",
        "det", "sgt", "capt", "lt", "col", "gen",
        "victim", "victims", "surviving", "unknown", "unidentified", "anonymous",
        "multiple", "several", "case", "episode", "season", "forensic", "files",
        "county", "parish", "borough", "city", "state", "town", "village",
        "north", "south", "east", "west", "saint", "fort", "port", "lake", "river", "park", "beach",
    }
    | {st_word for st_key in US_STATE_DATA for st_word in re.findall(r"[a-z]{3,}", st_key)}
)


def _detect_document_highlight_boxes(
    img_path: Path,
    ocr_engine: Any,
    person_tokens: set[str],
    geo_tokens: set[str] | None = None,
    src_hint: str = "",
    ep_title: str = "",
) -> list[dict[str, Any]]:
    img = cv2.imread(str(img_path))
    if img is None:
        return []
    h, w = img.shape[:2]
    if h < 320 or w < 560:
        return []

    if is_portrait_slot_or_image(src_hint or str(img_path), img):
        return []

    # Support white office paper, warm/cream aged legal exhibits, and crisp lab/printout sheets
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    light_paper_mask = (hsv[:, :, 2] >= 132) & (hsv[:, :, 1] <= 96)
    warm_cream_mask = (hsv[:, :, 2] >= 118) & (hsv[:, :, 1] <= 118) & (hsv[:, :, 0] >= 8) & (hsv[:, :, 0] <= 34)
    paper_mask = light_paper_mask | warm_cream_mask
    paper_ratio = float(np.mean(paper_mask))
    if paper_ratio < 0.24:
        return []

    res, _ = ocr_engine(img)
    if not res or len(res) < 2:
        return []

    ep_title_low = str(ep_title or "").strip().lower()
    extra_geo = {g.lower() for g in (geo_tokens or set()) if len(g) >= 4}
    scored_candidates: list[tuple[float, dict[str, Any]]] = []

    for box, txt, sc in res:
        conf = float(sc)
        clean_txt = str(txt or "").strip()
        if conf < 0.62 or len(clean_txt) < 4:
            continue
        if _ONSCREEN_EP_LEAK_RE.search(clean_txt):
            continue
        if len(ep_title_low) >= 4 and ep_title_low in clean_txt.lower():
            continue
        pts = np.array(box, dtype=np.float32)
        xs = pts[:, 0] / float(w)
        ys = pts[:, 1] / float(h)
        bx = float(np.min(xs))
        by = float(np.min(ys))
        bw = float(np.max(xs) - bx)
        bh = float(np.max(ys) - by)

        dx = float(pts[1][0] - pts[0][0])
        dy = float(pts[1][1] - pts[0][1])
        rot_deg = float(math.degrees(math.atan2(dy, dx)))
        if abs(rot_deg) > 16.0:
            continue

        # True perpendicular line height & baseline width on rotated quads (`transformOrigin: "left center"` in TSX/HTML5)
        perp_lh_px = 0.5 * (
            float(np.hypot(pts[3][0] - pts[0][0], pts[3][1] - pts[0][1]))
            + float(np.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1]))
        )
        base_lw_px = 0.5 * (
            float(np.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]))
            + float(np.hypot(pts[2][0] - pts[3][0], pts[2][1] - pts[3][1]))
        )
        line_h = perp_lh_px / float(h)
        line_w = base_lw_px / float(w)
        left_x = 0.5 * float(pts[0][0] + pts[3][0]) / float(w)
        left_mid_y = 0.5 * float(pts[0][1] + pts[3][1]) / float(h)

        if line_w < 0.09 or bw > 0.86 or line_h < 0.014 or line_h > 0.24:
            continue
        if bx < 0.008 or by < 0.035 or (by + bh) > 0.975:
            continue

        x0_px = max(0, int(bx * w))
        x1_px = min(w, int((bx + bw) * w))
        y0_px = max(0, int(by * h))
        y1_px = min(h, int((by + bh) * h))
        patch_paper = float(np.mean(paper_mask[y0_px:y1_px, x0_px:x1_px])) if (x1_px > x0_px and y1_px > y0_px) else 0.0
        if patch_paper < 0.25:
            continue

        low = clean_txt.lower()
        kw_score = 0.0
        for kw in FORENSIC_DOC_KEYWORDS:
            if kw in low:
                kw_score += 2.4
        for pt in person_tokens:
            if pt and pt in low:
                kw_score += 3.0
        for gt in extra_geo:
            if gt in low:
                kw_score += 1.8
        if re.search(r"\$\s*\d[\d,.]*|\b(?:19\d{2}|20\d{2})\b|\b[A-Z]{1,4}[-\s#]?\d{3,}\b", clean_txt):
            kw_score += 3.0
        if kw_score <= 0.0 and len(clean_txt) < 12:
            continue

        pad_x = 0.008
        pad_y = max(0.005, line_h * 0.14)
        ch0 = max(0.015, min(0.24, line_h + pad_y * 2))
        cx0 = max(0.01, min(0.96, left_x - pad_x))
        cy0 = max(0.02, min(0.98 - ch0, left_mid_y - 0.5 * ch0))
        cw0 = max(0.04, min(0.99 - cx0, line_w + pad_x * 2))
        short_lbl = re.sub(r"\s+", " ", clean_txt).strip()[:36].upper()
        cand = {
            "x": round(cx0, 4),
            "y": round(cy0, 4),
            "w": round(cw0, 4),
            "h": round(ch0, 4),
            "rotDeg": round(rot_deg, 2),
            "color": "rgba(250, 204, 21, 0.58)",
            "underlineColor": "#F43F5E",
            "label": short_lbl,
            "_midY": 0.5 * float(np.mean(ys) + left_mid_y),
        }
        scored_candidates.append((kw_score + conf + bw * 1.4, cand))

    if not scored_candidates:
        return []

    scored_candidates.sort(key=lambda item: item[0], reverse=True)
    chosen: list[dict[str, Any]] = []
    for _, cand in scored_candidates:
        if any(abs(cand["_midY"] - prev["_midY"]) < 0.085 for prev in chosen):
            continue
        chosen.append(cand)
        if len(chosen) >= 3:
            break

    chosen.sort(key=lambda c: c["_midY"])
    delays = [0.07, 0.24, 0.42]
    out: list[dict[str, Any]] = []
    for idx, c in enumerate(chosen):
        c.pop("_midY", None)
        c["delayFrac"] = delays[min(idx, len(delays) - 1)]
        out.append(c)
    return out


def _flatten_dossier_view(dossier: dict[str, Any] | None) -> dict[str, Any]:
    """Merges nested `case_metadata` / `metadata` / `case_info` into a unified lookup dict without overwriting top-level keys."""
    if not isinstance(dossier, dict):
        return {}
    merged: dict[str, Any] = {}
    for sub_k in ("case_metadata", "metadata", "case_info", "case_summary"):
        sub_v = dossier.get(sub_k)
        if isinstance(sub_v, dict):
            for k, v in sub_v.items():
                if v not in (None, "", [], {}):
                    merged[k] = v
    for k, v in dossier.items():
        if v not in (None, "", [], {}):
            merged[k] = v
    return merged


def _extract_broadcast_episode_title(
    dossier: dict[str, Any] | None,
    *,
    episode_id: str = "",
    repo_root: Path = PKG_ROOT,
) -> str:
    """Extracts any broadcast episode title (e.g. `'Badge of Deceit'`, `'Frozen Assets'`) so it never leaks on-screen."""
    ep_up = str(episode_id or "").upper().strip()
    if ep_up:
        cat_fp = repo_root / "Forensic_Files_iOS27_App" / "core" / "catalog.json"
        if cat_fp.is_file():
            try:
                raw_cat = json.loads(cat_fp.read_text(encoding="utf-8"))
                entries = (
                    raw_cat
                    if isinstance(raw_cat, list)
                    else (raw_cat.get("episodes") if isinstance(raw_cat, dict) else [])
                )
                for item in entries or []:
                    if not isinstance(item, dict):
                        continue
                    code = str(item.get("code") or item.get("id") or "").upper().strip()
                    if code == ep_up:
                        cat_title = str(item.get("title") or "").strip()
                        if len(cat_title) >= 4:
                            return cat_title
            except Exception:
                pass

    flat = _flatten_dossier_view(dossier)
    if not flat:
        return ""
    for k in ("broadcast_episode_title", "episode_title"):
        val = str(flat.get(k) or "").strip()
        if val and val.lower() not in ("unknown", "none", "n/a"):
            return val
    for k in ("case_name", "case_title", "title"):
        raw = str(flat.get(k) or "").strip()
        m = re.search(
            r"(?i)(?:Forensic\s+Files|Medical\s+Detectives)\s+S\d{1,2}\s*[-·._]?\s*E\d{1,2}\s*[:\-–—]\s*([^—–\-\(\n]+)",
            raw,
        )
        if m:
            cand = m.group(1).strip(" \"'·,-–—:")
            if len(cand) >= 3:
                return cand
    blob = json.dumps(flat, ensure_ascii=False)[:4000]
    for pat in (
        r"(?i)\bin\s+the\s+([A-Z][A-Za-z0-9'&\-\s]{2,36}?)\s+investigation\b",
        r"(?i)\bdocumented\s+in\s+([A-Z][A-Za-z0-9'&\-\s]{2,36}?)\s*\(S\d{1,2}E\d{1,2}\)",
    ):
        m2 = re.search(pat, blob)
        if m2:
            cand2 = m2.group(1).strip(" \"'·,-–—:")
            if len(cand2) >= 4 and cand2.lower() not in US_STATE_DATA:
                return cand2
    return ""


def _is_valid_person_name(raw_name: str, ep_title: str = "") -> bool:
    s = str(raw_name or "").strip(" ,;-–—:")
    if not s or len(s) < 3 or len(s) > 54:
        return False
    low = s.lower()
    if low in ("unknown", "none", "n/a", "unidentified", "tbd"):
        return False
    if low in US_STATE_DATA or s.upper() in US_ABBR_TO_NAME:
        return False
    if _ONSCREEN_EP_LEAK_RE.search(s):
        return False
    if _NON_PERSON_NAME_RE.search(s):
        return False
    if _NON_PERSON_PREP_RE.search(s):
        return False
    if ep_title and len(ep_title.strip()) >= 4 and ep_title.strip().lower() in low:
        return False
    alpha_words = re.findall(r"[A-Za-z]{2,}", s)
    return len(alpha_words) >= 1


def _extract_names_from_field(raw_val: Any, ep_title: str = "") -> list[str]:
    names: list[str] = []
    if isinstance(raw_val, str):
        # Strip parenthetical suffixes `(...)` (including nested/repeated suffixes) first
        s = raw_val
        for _ in range(4):
            s_next = re.sub(r"\([^)]*\)", "", s)
            if s_next == s:
                break
            s = s_next
        s = re.sub(r"\([^)]*$", "", s).strip(" ,;-–—:")
        if _is_valid_person_name(s, ep_title=ep_title):
            names.append(re.sub(r"\s+", " ", s))
    elif isinstance(raw_val, dict):
        nm = str(raw_val.get("full_name") or raw_val.get("name") or "").strip()
        if nm:
            names.extend(_extract_names_from_field(nm, ep_title=ep_title))
    elif isinstance(raw_val, list):
        for item in raw_val:
            names.extend(_extract_names_from_field(item, ep_title=ep_title))
    return names


def _extract_person_surname(full_name: str) -> str:
    """Extracts a clean person surname, stripping generational suffixes (`Jr.`, `Sr.`, `III`) and state/episode tokens."""
    clean = re.sub(r"\([^)]*\)", "", str(full_name or "")).strip()
    parts = [re.sub(r"[^A-Za-z'\-]", "", p) for p in clean.split()]
    parts = [
        p
        for p in parts
        if p and p.lower().rstrip(".") not in ("jr", "sr", "ii", "iii", "iv", "md", "phd", "esq", "dr", "mr", "mrs", "ms")
    ]
    if not parts:
        return ""
    last = parts[-1]
    if last.lower() in US_STATE_DATA or last.upper() in US_ABBR_TO_NAME or _ONSCREEN_EP_LEAK_RE.search(last):
        return ""
    return last.upper()


def _extract_raw_dossier_place_words(flat: dict[str, Any]) -> set[str]:
    """Collects city/county words mentioned in `jurisdiction`, `location`, or `'in <City>, <State>'` so they never pollute `person_tokens`."""
    place_words: set[str] = set()
    loc = flat.get("location")
    if isinstance(loc, dict):
        for lk in ("city", "county", "state"):
            for w in re.findall(r"[a-z]{3,}", str(loc.get(lk) or "").lower()):
                place_words.add(w)
    raw_jur = re.sub(r"\([^)]*\)", " ", str(flat.get("jurisdiction") or ""))
    for w in re.findall(r"[a-z]{3,}", raw_jur.lower()):
        place_words.add(w)
    blob = json.dumps(flat, ensure_ascii=False)[:5000]
    for m in re.finditer(
        r"\bin\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?),\s*([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?|[A-Z]{2})\b",
        blob,
    ):
        c_str, s_str = m.group(1), m.group(2)
        if _match_us_state(s_str)[0]:
            for w in re.findall(r"[a-z]{3,}", c_str.lower()):
                place_words.add(w)
    return place_words


def _extract_dossier_people(dossier: dict[str, Any] | None) -> tuple[list[str], list[str], set[str]]:
    """
    Extracts `(victim_names, perpetrator_names, all_person_tokens)` across all S01..S14 dossier schemas.
    Strictly rejects anonymous/collective victim descriptions (e.g. `'Surviving Victims in Lafayette, Louisiana'`)
    and never adds US state names, city names, or stopwords into `person_tokens`.
    """
    flat = _flatten_dossier_view(dossier)
    if not flat:
        return [], [], set()
    ep_title = _extract_broadcast_episode_title(dossier)
    victims: list[str] = []
    for k in ("victim", "victims"):
        for nm in _extract_names_from_field(flat.get(k), ep_title=ep_title):
            if nm not in victims:
                victims.append(nm)
    perps: list[str] = []
    for k in ("perpetrator", "perpetrators", "suspect", "suspects"):
        for nm in _extract_names_from_field(flat.get(k), ep_title=ep_title):
            if nm not in perps:
                perps.append(nm)

    place_exclusions = _extract_raw_dossier_place_words(flat)
    tokens: set[str] = set()
    for nm in victims + perps:
        for tok in re.findall(r"[a-z]{3,}", nm.lower()):
            if tok in _PERSON_TOKEN_STOPWORDS or tok in place_exclusions:
                continue
            tokens.add(tok)
    return victims, perps, tokens


def _extract_dossier_person_tokens(dossier: dict[str, Any] | None) -> set[str]:
    _, _, tokens = _extract_dossier_people(dossier)
    return tokens


def _match_us_state(raw: str) -> tuple[str, str, str]:
    """Returns `(state_full, state_abbr, state_coords)` if `raw` matches a US state / Canadian province."""
    s = str(raw or "").strip(" .,/-")
    low = s.lower()
    if low in US_STATE_DATA:
        abbr, coords = US_STATE_DATA[low]
        return s.title() if low != "district of columbia" else "Washington, D.C.", abbr, coords
    up = s.upper()
    if up in US_ABBR_TO_NAME:
        full_name = US_ABBR_TO_NAME[up]
        abbr, coords = US_STATE_DATA[full_name.lower()]
        return full_name, abbr, coords
    # Substring state scan at end of string ("Loves Park, Illinois" or "Pasco County, FL")
    for st_low, (abbr, coords) in sorted(US_STATE_DATA.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(st_low)}\b", low):
            return st_low.title(), abbr, coords
    m_abbr = re.search(r",\s*([A-Z]{2})\b", str(raw or ""))
    if m_abbr and m_abbr.group(1) in US_ABBR_TO_NAME:
        ab = m_abbr.group(1)
        fn = US_ABBR_TO_NAME[ab]
        return fn, ab, US_STATE_DATA[fn.lower()][1]
    return "", "", ""


def _is_clean_place_candidate(
    cand: str,
    person_tokens: set[str],
    state_abbr: str = "",
    ep_title: str = "",
) -> bool:
    s = str(cand or "").strip()
    if not s or len(s) < 3 or len(s) > 38:
        return False
    if "'" in s or "’" in s:
        return False
    if _ONSCREEN_EP_LEAK_RE.search(s):
        return False
    low = s.lower()
    if ep_title and len(ep_title.strip()) >= 4 and ep_title.strip().lower() in low:
        return False
    if re.search(r"(?i)\b(surviving|victims?|multiple|unidentified|anonymous|badge\s+of\s+deceit)\b", s):
        return False
    bad_exact = {
        "crime scene",
        "primary scene",
        "unknown",
        "united states",
        "usa",
        "u.s.",
        "america",
        "jurisdiction",
        "none",
        "the",
        "his",
        "her",
        "their",
        "police",
        "court",
    }
    if low in bad_exact:
        return False
    try:
        osm_mod = _load_osm_map_builder()
        if osm_mod.is_known_offline_city(s, state_abbr):
            return True
    except Exception:
        pass
    words = re.findall(r"[a-z]{3,}", low)
    if words and all(w in person_tokens for w in words):
        return False
    return True


def _extract_dossier_geography_rich(
    dossier: dict[str, Any] | None,
    transcript: list[dict[str, Any]] | None = None,
    *,
    episode_id: str = "",
    repo_root: Path = PKG_ROOT,
    allow_network: bool = True,
    persist_cache: bool = True,
    cache_path: Path | None = None,
) -> dict[str, Any]:
    """
    Universal S01..S14 geospatial parser returning:
      `city`, `county`, `state`, `state_abbr`, `loc_tag`, `coords`, `corridor_label`, `corridor`, `lat`, `lon`
    Parses raw dossier location hints (`'in Lafayette, Louisiana'`) even when collective victim strings are
    rejected as person names, and resolves city-level coordinates & arterial corridors via `osm_case_map_builder`.
    """
    _, _, person_tokens = _extract_dossier_people(dossier)
    ep_title = _extract_broadcast_episode_title(dossier)
    city = ""
    county = ""
    state = ""
    state_abbr = ""
    coords = ""

    flat = _flatten_dossier_view(dossier)
    ep_up = str(episode_id or (flat.get("episode_id") if flat else "") or "").upper().strip()

    if flat:
        loc = flat.get("location")
        if isinstance(loc, dict):
            raw_city = str(loc.get("city") or "").strip()
            raw_county = str(loc.get("county") or "").strip()
            raw_state = str(loc.get("state") or "").strip()
            st_f, st_a, st_c = _match_us_state(raw_state)
            if st_f:
                state, state_abbr, coords = st_f, st_a, st_c
            elif raw_state and _is_clean_place_candidate(raw_state, person_tokens, ep_title=ep_title):
                state = raw_state
            if raw_county and _is_clean_place_candidate(raw_county, person_tokens, state_abbr=state_abbr, ep_title=ep_title):
                county = raw_county
            if raw_city and _is_clean_place_candidate(raw_city, person_tokens, state_abbr=state_abbr, ep_title=ep_title):
                if "county" in raw_city.lower() or "parish" in raw_city.lower():
                    county = county or raw_city
                elif raw_city.lower() != state.lower():
                    city = raw_city
            if loc.get("coordinates"):
                coords = str(loc["coordinates"]).strip()

        raw_jur = str(flat.get("jurisdiction") or "").strip()
        if raw_jur:
            clean_jur_for_state = re.sub(r"\([^)]*\)", "", raw_jur).strip(" ,/-")
            st_pre_f, st_pre_a, st_pre_c = _match_us_state(clean_jur_for_state or raw_jur)
            if st_pre_f and not state:
                state, state_abbr, coords = st_pre_f, st_pre_a, st_pre_c

            # Harvest parenthesized town/city hints e.g. "(Spencer / Owego)" BEFORE stripping (...)
            paren_cities: list[str] = []
            for pm in re.findall(r"\(([^)]+)\)", raw_jur):
                for sub_p in re.split(r"[/,;]|(?:\band\b)", pm):
                    sub_clean = sub_p.strip()
                    if (
                        _is_clean_place_candidate(sub_clean, person_tokens, state_abbr=state_abbr, ep_title=ep_title)
                        and "county" not in sub_clean.lower()
                        and "parish" not in sub_clean.lower()
                        and "court" not in sub_clean.lower()
                        and "district" not in sub_clean.lower()
                        and "department" not in sub_clean.lower()
                        and "sheriff" not in sub_clean.lower()
                        and not _match_us_state(sub_clean)[0]
                    ):
                        paren_cities.append(sub_clean)

            parts = [p.strip() for p in re.split(r"[,;/]", clean_jur_for_state) if p.strip()]
            for p in parts:
                low_p = p.lower()
                st_f, st_a, st_c = _match_us_state(p)
                if st_f and (low_p in US_STATE_DATA or p.upper() in US_ABBR_TO_NAME):
                    if not state:
                        state, state_abbr, coords = st_f, st_a, st_c
                    continue
                if "county" in low_p or "parish" in low_p or "borough" in low_p:
                    if not county and _is_clean_place_candidate(p, person_tokens, state_abbr=state_abbr, ep_title=ep_title):
                        county = p
                    continue
                sub_cands = [
                    re.sub(r"(?i)^(?:the|town of|city of|village of|area of)\s+", "", sp.strip()).strip()
                    for sp in re.split(r"\s*(?:&|\band\b)\s*", p)
                    if sp.strip()
                ] or [p]
                for sc in sub_cands:
                    if not city and _is_clean_place_candidate(sc, person_tokens, state_abbr=state_abbr, ep_title=ep_title):
                        city = sc
                        break
            if not city and paren_cities:
                city = re.sub(r"(?i)^(?:the|town of|city of|village of|area of)\s+", "", paren_cities[0]).strip()
    if city:
        city = re.sub(r"(?i)^(?:the|town of|city of|village of|area of)\s+", "", city).strip()

        # Scan raw dossier prose — including raw `victim` & `suspect` fields BEFORE person rejection — for `in <City>, <State>`
        prose_blobs: list[str] = []
        for k in ("crime_scene", "summary", "synopsis", "overview", "case_title", "case_name", "title"):
            v = flat.get(k)
            if isinstance(v, str) and v.strip():
                prose_blobs.append(v)
        for raw_party_k in ("victim", "victims", "suspect", "suspects", "perpetrator"):
            pv = flat.get(raw_party_k)
            if pv:
                prose_blobs.append(json.dumps(pv, ensure_ascii=False))
        for list_k in ("chronological_milestones", "chronology", "timeline", "milestones", "key_events", "investigators"):
            lv = flat.get(list_k)
            if isinstance(lv, list):
                for item in lv[:8]:
                    if isinstance(item, dict):
                        prose_blobs.append(" ".join(str(item.get(fk) or "") for fk in ("location", "event", "description", "summary")))
                    elif isinstance(item, str):
                        prose_blobs.append(item)
        combined_prose = " ".join(prose_blobs)
        if combined_prose and (not city or not state):
            for m_cs in re.finditer(
                r"\b(?:in|at|near|from)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?),\s*([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?|[A-Z]{2})\b",
                combined_prose,
            ):
                c_cand, s_cand = m_cs.group(1).strip(), m_cs.group(2).strip()
                st_f, st_a, st_c = _match_us_state(s_cand)
                if st_f and _is_clean_place_candidate(c_cand, person_tokens, state_abbr=st_a, ep_title=ep_title):
                    if not city and "county" not in c_cand.lower() and "parish" not in c_cand.lower():
                        city = c_cand
                    elif not county and ("county" in c_cand.lower() or "parish" in c_cand.lower()):
                        county = c_cand
                    if not state:
                        state, state_abbr, coords = st_f, st_a, st_c
                    break

    # Scan Whisper transcript for `<City>, <State>` if still missing
    if transcript and (not city or not state):
        joined_tr = " ".join(str(seg.get("text") or "") for seg in transcript[:80] if isinstance(seg, dict))
        for m_tr in re.finditer(
            r"\b(?:in|at|near)\s+([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?),\s*([A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+)?)\b",
            joined_tr,
        ):
            c_cand, s_cand = m_tr.group(1).strip(), m_tr.group(2).strip()
            st_f, st_a, st_c = _match_us_state(s_cand)
            if st_f and _is_clean_place_candidate(c_cand, person_tokens, state_abbr=st_a, ep_title=ep_title):
                if not city and "county" not in c_cand.lower() and "parish" not in c_cand.lower():
                    city = c_cand
                if not state:
                    state, state_abbr, coords = st_f, st_a, st_c
                break

    # Extract natural river/lake/highway/corridor label if mentioned in dossier or transcript
    prose_corridor = ""
    search_text = ""
    if isinstance(dossier, dict):
        search_text += " " + json.dumps(dossier, ensure_ascii=False)[:6000]
    if transcript:
        search_text += " " + " ".join(str(seg.get("text") or "") for seg in transcript[:120] if isinstance(seg, dict))
    m_water_hwy = re.search(
        r"\b((?:[A-Z][a-z]+\s+){1,2}(?:River|Lake|Creek|Bay|Harbor|Bridge|Park|Woods|Canyon|Mountain|Turnpike|Parkway)|(?:Interstate|Highway|Route|Hwy\.?|I-)\s*\d{1,3})\b",
        search_text,
    )
    if m_water_hwy:
        cand_corr = m_water_hwy.group(1).strip()
        if _is_clean_place_candidate(cand_corr, person_tokens, state_abbr=state_abbr, ep_title=ep_title) and "forensic" not in cand_corr.lower():
            prose_corridor = _truncate_clean(cand_corr.upper(), 22)

    # Resolve city-level lat/lon + arterial corridor via `osm_case_map_builder`
    resolved_lat: float | None = None
    resolved_lon: float | None = None
    resolved_has_water = True
    resolved_source = "legacy"
    corridor_label = prose_corridor

    if (ep_up != "S14E05" or not _is_s14e05_frozen_reference(repo_root=repo_root)) and (city or county or state):
        try:
            osm_mod = _load_osm_map_builder()
            geo_res = osm_mod.resolve_case_city_geodata(
                ep_up,
                city=city,
                county=county,
                state=state,
                state_abbr=state_abbr,
                fallback_state_coords=coords,
                repo_root=repo_root,
                allow_network=allow_network,
                persist_cache=persist_cache,
                cache_path=cache_path,
            )
            resolved_lat = float(geo_res["lat"])
            resolved_lon = float(geo_res["lon"])
            resolved_has_water = bool(geo_res.get("has_water", True))
            resolved_source = str(geo_res.get("source") or "offline_catalog")
            coords = str(geo_res.get("coords") or coords)
            cat_corr = str(geo_res.get("corridor_label") or "").strip()
            if resolved_source == "offline_catalog" and cat_corr:
                corridor_label = _truncate_clean(cat_corr.upper(), 30)
            elif not corridor_label and cat_corr:
                corridor_label = _truncate_clean(cat_corr.upper(), 30)
        except Exception:
            pass

    primary = city or county or state or "VERIFIED JURISDICTION"
    if city and state_abbr:
        loc_tag = f"{city}, {state_abbr}"
    elif city and state:
        loc_tag = f"{city}, {state}"
    elif county and state_abbr:
        loc_tag = f"{county}, {state_abbr}"
    elif county and state:
        loc_tag = f"{county}, {state}"
    else:
        loc_tag = primary

    if not corridor_label:
        if county:
            corridor_label = _truncate_clean(county.upper(), 22)
        elif city:
            corridor_label = _truncate_clean(f"{city.upper()} SECTOR", 22)
        elif state:
            corridor_label = _truncate_clean(f"{state.upper()} GRID", 22)
        else:
            corridor_label = "CASE SECTOR"

    if not coords:
        coords = f"GRID · {state_abbr or state.upper() or 'VERIFIED'}"[:24]

    out_geo: dict[str, Any] = {
        "city": city,
        "county": county,
        "state": state,
        "state_abbr": state_abbr,
        "primary": primary,
        "loc_tag": loc_tag,
        "coords": coords,
        "corridor_label": corridor_label,
        "corridor": corridor_label,
    }
    if resolved_lat is not None and resolved_lon is not None:
        out_geo["lat"] = resolved_lat
        out_geo["lon"] = resolved_lon
        out_geo["has_water"] = resolved_has_water
        out_geo["geocode_source"] = resolved_source
    return out_geo


def _extract_dossier_geography(dossier: dict[str, Any] | None) -> tuple[str, str, str, str]:
    """Backwards-compatible tuple helper `(city, county, state, loc_tag)`."""
    g = _extract_dossier_geography_rich(dossier, transcript=None, allow_network=False, persist_cache=False)
    return g["city"] or g["primary"], g["county"], g["state"], g["loc_tag"]


def _extract_incident_date_and_landmarks(
    dossier: dict[str, Any] | None,
    transcript: list[dict[str, Any]] | None,
    person_tokens: set[str],
    ep_title: str = "",
) -> tuple[str, list[str]]:
    """Extracts incident date string and concrete case landmarks (residence, motel, vehicle, lab, etc.)."""
    inc_date = ""
    landmarks: list[str] = []
    ep_title_low = str(ep_title or "").strip().lower()
    date_re = re.compile(
        r"\b((?:January|February|March|April|May|June|July|August|September|October|November|December|"
        r"Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sep\.?|Sept\.?|Oct\.?|Nov\.?|Dec\.?)\s+\d{1,2},?\s+\d{4}|\d{4}-\d{2}-\d{2})\b",
        re.IGNORECASE,
    )
    flat = _flatten_dossier_view(dossier)
    if flat:
        for dk in ("date_of_incident", "incident_date", "crime_date", "date_of_crime", "date", "offense_date"):
            dv = str(flat.get(dk) or "").strip()
            if dv and dv.lower() not in ("unknown", "n/a", "none") and not _ONSCREEN_EP_LEAK_RE.search(dv):
                inc_date = _truncate_clean(dv, 22)
                break
        for lk in ("chronological_milestones", "chronology", "timeline", "milestones", "key_events"):
            lv = flat.get(lk)
            if isinstance(lv, list):
                for item in lv:
                    if isinstance(item, dict):
                        if not inc_date:
                            d_cand = str(item.get("date") or item.get("timestamp") or "").strip()
                            if (
                                d_cand
                                and len(d_cand) >= 4
                                and d_cand.lower() != "unknown"
                                and not _ONSCREEN_EP_LEAK_RE.search(d_cand)
                            ):
                                inc_date = _truncate_clean(d_cand, 22)
                        loc_c = str(item.get("location") or "").strip()
                        if (
                            loc_c
                            and len(loc_c) >= 4
                            and loc_c.lower() not in ("unknown", "crime scene")
                            and not _ONSCREEN_EP_LEAK_RE.search(loc_c)
                            and not (len(ep_title_low) >= 4 and ep_title_low in loc_c.lower())
                            and not _NON_PERSON_NAME_RE.search(loc_c)
                        ):
                            cl = _truncate_clean(loc_c, 26)
                            if cl not in landmarks:
                                landmarks.append(cl)
                    elif isinstance(item, str) and not inc_date:
                        m_d = date_re.search(item)
                        if m_d:
                            inc_date = m_d.group(1)

    joined_tr = " ".join(str(seg.get("text") or "") for seg in (transcript or [])[:140] if isinstance(seg, dict))
    if not inc_date and joined_tr:
        m_d = date_re.search(joined_tr)
        if m_d:
            inc_date = m_d.group(1)

    landmark_patterns = [
        r"\b([A-Z][a-zA-Z]+\s+(?:Apartment|Apartments|Hotel|Motel|Inn|Hospital|Medical Center|Park|Bridge|River|Lake|Airport|Station|Plaza|Mall|Office|Ranch|Woods|Cemetery|High School|University|Church|Bank))\b",
        r"\b((?:victim's|family|suburban|downtown|rural)\s+(?:home|residence|house|apartment|vehicle|sedan|pickup|truck|office))\b",
    ]
    for pat in landmark_patterns:
        for m_lm in re.finditer(pat, joined_tr):
            cand = _truncate_clean(m_lm.group(1), 24)
            if (
                cand
                and not _ONSCREEN_EP_LEAK_RE.search(cand)
                and not (len(ep_title_low) >= 4 and ep_title_low in cand.lower())
                and cand.upper() not in {x.upper() for x in landmarks}
            ):
                landmarks.append(cand)
            if len(landmarks) >= 4:
                break
    return inc_date, landmarks


def _scrub_onscreen_anonymity(
    raw_text: str,
    ep_title: str = "",
    fallback: str = "",
) -> str:
    """
    Guarantees 0% on-screen Episode IDs (`S05E01`, `Season 5`, `Episode 1`), 0% show titles (`Forensic Files`),
    0% broadcast episode titles (`Badge of Deceit`), and 0% unparsed collective-victim fragments.
    """
    s = str(raw_text or "")
    if not s.strip():
        return fallback
    # Strip parentheticals containing episode codes or broadcast title
    s = re.sub(r"(?i)\(\s*S\d{1,2}\s*[-·._]?\s*E\d{1,2}\s*\)", "", s)
    if ep_title and len(ep_title.strip()) >= 4:
        esc_t = re.escape(ep_title.strip())
        s = re.sub(rf"(?i)\(\s*{esc_t}\s*\)", "", s)
        s = re.sub(rf"(?i)\bin\s+the\s+{esc_t}\s+investigation\b", "in the forensic investigation", s)
        s = re.sub(rf"(?i)\bdocumented\s+in\s+{esc_t}\b", "documented in laboratory analysis", s)
        s = re.sub(rf"(?i)\bidentified\s+in\s+{esc_t}\b", "identified through forensic linkage", s)
        s = re.sub(rf"(?i){esc_t}", "", s)
    s = re.sub(r"(?i)\b(?:Forensic\s+Files|Medical\s+Detectives)\s*[:\-–—·]?\s*", "", s)
    s = re.sub(r"(?i)\bS\d{1,2}\s*[-·._]?\s*E\d{1,2}\b\s*[:\-–—·]?\s*", "", s)
    s = re.sub(r"(?i)\b(?:Season|Episode)\s+\d+\b\s*[:\-–—·]?\s*", "", s)
    s = re.sub(r"(?i)\bEp\.?\s*\d+\b\s*[:\-–—·]?\s*", "", s)
    s = re.sub(
        r"(?i)\b(?:The\s+Case\s+of\s+)?(?:Surviving|Multiple|Unidentified)\s+Victims?(?:\s+in\b[^·—–\n]*)?",
        "",
        s,
    )
    s = re.sub(r"\s*[·—–\-:]\s*[·—–\-:]+\s*", " · ", s)
    s = re.sub(r"\s+", " ", s).strip(" ·,-–—:()")
    return s if len(s) >= 3 else fallback


def _summarize_whisper_audio_cue(
    transcript: list[dict[str, Any]] | None,
    anchor_sec: float,
    idx_w: int,
    victims: list[str],
    loc_tag: str,
    *,
    perps: list[str] | None = None,
    primary_city: str = "",
    ep_title: str = "",
) -> tuple[str, str, str]:
    """
    Returns `(badge, title_text, subtext)` grounded in actual spoken Whisper transcript near `anchor_sec`.
    Enforces 0% Episode-ID (`S05E01`) and 0% state-only (`LOUISIANA CASE`) fallback titles.
    """
    nearby_texts: list[str] = []
    for seg in transcript or []:
        if not isinstance(seg, dict):
            continue
        st = float(seg.get("start", seg.get("start_sec", 0.0)))
        en = float(seg.get("end", seg.get("end_sec", st + 3.0)))
        if en >= anchor_sec - 4.0 and st <= anchor_sec + 8.0:
            t_str = str(seg.get("text") or "").strip()
            if t_str:
                nearby_texts.append(t_str)
    joined = re.sub(r"\s+", " ", " ".join(nearby_texts)).strip()
    low = joined.lower()

    if any(k in low for k in ("911", "dispatcher", "operator", "emergency", "ambulance", "paramedic")):
        badge = "911 DISPATCH AUDIO"
        role_prefix = "EMERGENCY CALL INTAKE"
    elif any(k in low for k in ("interrogat", "detective", "interview", "confess", "questioned", "statement", "alibi", "polygraph")):
        badge = "INTERROGATION LOG"
        role_prefix = "INVESTIGATIVE INTERVIEW"
    elif any(k in low for k in ("recorded", "tape", "voicemail", "phone", "wiretap", "answering machine", "call")):
        badge = "RECORDED CALL LOG"
        role_prefix = "ACOUSTIC TELEMETRY"
    else:
        badge = "FORENSIC TESTIMONY LOG"
        role_prefix = "VOICEPRINT ANALYSIS"

    vic_last = _extract_person_surname(victims[0]) if victims else ""
    sus_last = _extract_person_surname(perps[0]) if perps else ""
    city_clean = str(primary_city or "").strip()

    if vic_last:
        raw_title = f"{role_prefix} · {vic_last} CASE"
    elif sus_last:
        raw_title = f"{role_prefix} · {sus_last} CASE"
    elif city_clean and city_clean.lower() not in US_STATE_DATA:
        raw_title = f"AUDIO FORENSICS · {city_clean.upper()} LAB"
    else:
        raw_title = "SPECTRUM ANALYSIS · FORENSIC LAB"

    title = _truncate_clean(_scrub_onscreen_anonymity(raw_title, ep_title=ep_title, fallback="SPECTRUM ANALYSIS · FORENSIC LAB"), 44).upper()

    if joined:
        excerpt = re.sub(r'^["\'\s,.-]+|["\'\s]+$', "", joined)
        clean_ex = _scrub_onscreen_anonymity(excerpt, ep_title=ep_title, fallback="Verified Acoustic Voiceprint Segment")
        subtext = f"“{_truncate_clean(clean_ex, 58)}”"
    else:
        subtext = _truncate_clean(f"{loc_tag} · Verified 48kHz Voiceprint Envelope #{idx_w}", 60)

    return badge, title, subtext


def _has_anonymity_leak(val: Any, ep_title: str = "", ep_up: str = "") -> bool:
    s = str(val or "")
    if not s.strip():
        return False
    if _ONSCREEN_EP_LEAK_RE.search(s):
        return True
    if ep_title and len(ep_title.strip()) >= 4 and ep_title.strip().lower() in s.lower():
        return True
    if re.search(r"(?i)\b(?:surviving|multiple|unidentified)\s+victims?\b", s):
        return True
    if ep_up and ep_up != "S13E01" and re.search(r"(?i)\b(?:loves\s+park|rock\s+river|zullo|clibbery)\b", s):
        return True
    if re.search(r"(?i)\bcalusinski\b", s):
        return True
    return False


def _sanitize_evidence_callout_label(raw_label: str, ep_up: str, ep_title: str = "") -> str:
    s = str(raw_label or "").strip()
    if not s:
        return s
    if ep_up != "S13E01":
        s = re.sub(r"(?i)\bZULLO\s+SHOWROOM\b", "ENTRYWAY", s)
        s = re.sub(r"(?i)\bLOVES\s+PARK\s+PD\b", "FORENSIC TEAM", s)
        s = re.sub(r"(?i)\bROCK\s+RIVER\s+BRIDGE\b", "WATERWAY BRIDGE", s)
        s = re.sub(r"(?i)\b(?:LOVES\s+PARK|ROCK\s+RIVER|ZULLO|CLIBBERY)\b", "FORENSIC SECTOR", s)
    s = re.sub(r"(?i)\bCALUSINSKI\b", "SUSPECT", s)
    if _has_anonymity_leak(s, ep_title=ep_title, ep_up=ep_up):
        s = _scrub_onscreen_anonymity(s, ep_title=ep_title, fallback="FORENSIC TRACE EXHIBIT")
    return _truncate_clean(s, 36).upper()


def _wrap_clean_hud_lines(text: str, width: int = 64, max_lines: int = 2) -> list[str]:
    words = [w for w in re.sub(r"\s+", " ", str(text or "")).strip().split(" ") if w]
    if not words:
        return ["Forensic laboratory trace examination confirmed"]
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip() if cur else w
        if len(cand) <= width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines - 1:
                break
    used_words = sum(len(ln.split()) for ln in lines)
    rem = " ".join(words[used_words:])
    if rem:
        lines.append(_truncate_clean(rem, width))
    return lines[:max_lines]


def _sanitize_base_layer_onscreen(
    b_copy: dict[str, Any],
    *,
    victims: list[str],
    geo: dict[str, Any],
    inc_date: str,
    ep_title: str,
    ep_up: str = "",
) -> dict[str, Any]:
    lid = str(b_copy.get("id") or "")
    b_sp = str(b_copy.get("stylePreset") or "")
    raw_lines = b_copy.get("lines") if isinstance(b_copy.get("lines"), list) else []

    has_leak = (
        _has_anonymity_leak(b_copy.get("text"), ep_title, ep_up=ep_up)
        or _has_anonymity_leak(b_copy.get("subtext"), ep_title, ep_up=ep_up)
        or _has_anonymity_leak(b_copy.get("badge"), ep_title, ep_up=ep_up)
        or any(_has_anonymity_leak(ln, ep_title, ep_up=ep_up) for ln in raw_lines)
    )
    if not has_leak:
        return b_copy

    loc_tag = str(geo.get("loc_tag") or "Verified Jurisdiction")
    loc_up = _truncate_clean(loc_tag.upper(), 28)

    if not victims and (lid in ("txt_lt_victim", "txt-lt-victim") or str(b_copy.get("badge") or "").upper() == "VICTIM PROFILE"):
        b_copy["badge"] = "INVESTIGATION SCOPE"
        b_copy["text"] = _truncate_clean(f"{loc_up} · SERIAL PATTERN CASE", 44)
        b_copy["subtext"] = _truncate_clean(f"Protected Survivor Identities — {loc_tag}", 58)
        return b_copy

    if lid in ("txt_ep_title", "txt-01-title") or b_sp == "chapter-title":
        fb_title = f"THE {victims[0].upper()} INVESTIGATION" if victims else f"{loc_up} · FORENSIC INVESTIGATION"
        if _has_anonymity_leak(b_copy.get("text"), ep_title, ep_up=ep_up):
            cleaned_t = _scrub_onscreen_anonymity(str(b_copy.get("text") or ""), ep_title=ep_title, fallback=fb_title)
            if cleaned_t.upper() in ("THE CASE", "THE CAS", "CASE", "INVESTIGATION"):
                cleaned_t = fb_title
            b_copy["text"] = _truncate_clean(cleaned_t, 46).upper()
        if _has_anonymity_leak(b_copy.get("subtext"), ep_title, ep_up=ep_up):
            fb_sub = f"{loc_tag} — {inc_date}" if inc_date else f"{loc_tag} — Forensic Investigation"
            b_copy["subtext"] = _truncate_clean(
                _scrub_onscreen_anonymity(str(b_copy.get("subtext") or ""), ep_title=ep_title, fallback=fb_sub),
                58,
            )
        if _has_anonymity_leak(b_copy.get("badge"), ep_title, ep_up=ep_up):
            b_copy["badge"] = "CASE DOSSIER"
        return b_copy

    if b_sp == "act-chapter-stamp":
        if _has_anonymity_leak(b_copy.get("text"), ep_title, ep_up=ep_up):
            b_copy["text"] = _truncate_clean(
                _scrub_onscreen_anonymity(str(b_copy.get("text") or ""), ep_title=ep_title, fallback="ACT I · CASE INVESTIGATION"),
                44,
            ).upper()
        if _has_anonymity_leak(b_copy.get("subtext"), ep_title, ep_up=ep_up):
            fb_act_sub = f"{loc_tag} · {inc_date}" if inc_date else f"{loc_tag} · Physical Evidence Reconstruction"
            cleaned_sub = _scrub_onscreen_anonymity(str(b_copy.get("subtext") or ""), ep_title=ep_title, fallback=fb_act_sub)
            if len(cleaned_sub) < 12 or cleaned_sub.lower().startswith("the case"):
                cleaned_sub = fb_act_sub
            b_copy["subtext"] = _truncate_clean(cleaned_sub, 60)
        if _has_anonymity_leak(b_copy.get("badge"), ep_title, ep_up=ep_up):
            b_copy["badge"] = "CHAPTER 01 / 04"
        return b_copy

    if _has_anonymity_leak(b_copy.get("text"), ep_title, ep_up=ep_up):
        b_copy["text"] = _truncate_clean(
            _scrub_onscreen_anonymity(str(b_copy.get("text") or ""), ep_title=ep_title, fallback="FORENSIC TRACE EXAMINATION"),
            44,
        ).upper()
    if _has_anonymity_leak(b_copy.get("subtext"), ep_title, ep_up=ep_up):
        b_copy["subtext"] = _truncate_clean(
            _scrub_onscreen_anonymity(str(b_copy.get("subtext") or ""), ep_title=ep_title, fallback="Scientific Testing & Verification"),
            58,
        )
    if _has_anonymity_leak(b_copy.get("badge"), ep_title, ep_up=ep_up):
        b_copy["badge"] = _truncate_clean(
            _scrub_onscreen_anonymity(str(b_copy.get("badge") or ""), ep_title=ep_title, fallback="FORENSIC LOG"),
            24,
        ).upper()
    if raw_lines and any(_has_anonymity_leak(ln, ep_title, ep_up=ep_up) for ln in raw_lines):
        joined_ln = "".join(
            (str(ln) if str(ln).endswith(" ") else f"{ln} ") for ln in raw_lines
        ).strip()
        cleaned_ln = _scrub_onscreen_anonymity(
            joined_ln,
            ep_title=ep_title,
            fallback="Physical crime scene trace evidence documented in laboratory analysis",
        )
        b_copy["lines"] = _wrap_clean_hud_lines(cleaned_ln, width=64, max_lines=max(2, len(raw_lines)))
    return b_copy


def apply_v62_visual_highlights(
    episode_id: str,
    timeline: dict[str, Any],
    *,
    dossier: dict[str, Any] | None = None,
    transcript: list[dict[str, Any]] | None = None,
    wav_path: Path | None = _AUTO_WAV,
    repo_root: Path = PKG_ROOT,
    allow_network: bool = True,
    persist_cache: bool = True,
    cache_path: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Idempotently enriches `timeline` with V6.2 naked-eye visual highlights across S01..S14:
      - `documentHighlights` on flat paper-document `IMAGE` slots (`RapidOCR` verified, `0%` portraits)
      - `crime-scene-map` dynamic geospatial vector HUD cards (`osm_case_map_builder`, 3-tier collision-free solver)
      - `forensic-waveform` 48-bin real WAV RMS voiceprint HUD cards (`PCM_24`-safe via `soundfile`)
    """
    ep_up = str(episode_id or "").upper().strip()
    ep_low = ep_up.lower()
    ep_dir = repo_root / "episodes" / ep_up

    if ep_up == "S14E05" and _is_s14e05_frozen_reference(timeline, repo_root):
        return timeline, {
            "episode": ep_up,
            "skipped_frozen_reference": True,
            "document_highlight_slots": [],
            "crime_scene_maps": [],
            "forensic_waveforms": [],
        }

    if dossier is None:
        dp = ep_dir / "ho_so_tai_lieu" / "case_dossier.json"
        dossier = json.loads(dp.read_text(encoding="utf-8")) if dp.is_file() else {}
    if transcript is None:
        tp = ep_dir / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json"
        if tp.is_file():
            raw_t = json.loads(tp.read_text(encoding="utf-8"))
            transcript = raw_t.get("segments", []) if isinstance(raw_t, dict) else raw_t
        else:
            transcript = []

    resolved_wav: Path | None
    if wav_path is _AUTO_WAV:
        wp = ep_dir / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
        resolved_wav = wp if wp.is_file() else None
    elif isinstance(wav_path, (str, Path)):
        wp = Path(wav_path)
        resolved_wav = wp if wp.is_file() else None
    else:
        resolved_wav = None

    dur_sec = float(timeline.get("durationSec", 1180.467))
    overlays = timeline.get("overlays", [])

    ep_title = (
        _extract_broadcast_episode_title(dossier, episode_id=ep_up, repo_root=repo_root)
        if (ep_up != "S14E05" or not _is_s14e05_frozen_reference(timeline, repo_root))
        else ""
    )
    victims, perps, person_tokens = _extract_dossier_people(dossier)
    geo = _extract_dossier_geography_rich(
        dossier,
        transcript=transcript,
        episode_id=ep_up,
        repo_root=repo_root,
        allow_network=allow_network,
        persist_cache=persist_cache,
        cache_path=cache_path,
    )
    geo_tokens = {
        tok
        for field in (geo["city"], geo["county"], geo["state"])
        for tok in re.findall(r"[a-z]{4,}", field.lower())
    }

    # 1. Scan non-portrait IMAGE overlays with DirectML RapidOCR for real archival paper documents
    init_ocr = _load_rapidocr_init()
    ocr_engine, ocr_providers = init_ocr()
    doc_slots_highlighted: list[dict[str, Any]] = []

    if ep_up == "S13E01":
        for ov in overlays:
            ec = ov.get("evidenceCallout")
            if isinstance(ec, dict) and _has_anonymity_leak(ec.get("label"), ep_title, ep_up=ep_up):
                ec["label"] = _sanitize_evidence_callout_label(str(ec.get("label") or ""), ep_up=ep_up, ep_title=ep_title)
            if not ov.get("enabled", True) or str(ov.get("type") or "").upper() != "IMAGE":
                ov.pop("documentHighlights", None)
                continue
            src_low = str(ov.get("src") or "").lower()
            if is_portrait_slot_or_image(src_low):
                ov.pop("documentHighlights", None)
                continue
            p_int = float(ov.get("parallaxIntensity") if ov.get("parallaxIntensity") is not None else 0.32)
            if p_int > 0.14 and "s13e01_inv_06_t0805s" not in src_low and "s13e01_inv_07_t0809s" not in src_low:
                ov.pop("documentHighlights", None)
                continue
            disk_p = _resolve_media_to_disk(str(ov.get("src") or ""), repo_root)
            if not disk_p:
                ov.pop("documentHighlights", None)
                continue
            boxes = _detect_document_highlight_boxes(disk_p, ocr_engine, person_tokens, geo_tokens, src_hint=src_low)
            if "s13e01_inv_07_t0809s" in src_low:
                boxes = [
                    {
                        "x": 0.0219,
                        "y": 0.1980,
                        "w": 0.5160,
                        "h": 0.0460,
                        "rotDeg": -2.12,
                        "color": "rgba(250, 204, 21, 0.58)",
                        "underlineColor": "#F43F5E",
                        "label": "INSURED: CLIBBERY, MARYANN · POLICY #1634-9749",
                        "delayFrac": 0.06,
                    },
                    {
                        "x": 0.2771,
                        "y": 0.4667,
                        "w": 0.4161,
                        "h": 0.1480,
                        "rotDeg": 0.65,
                        "color": "rgba(250, 204, 21, 0.56)",
                        "underlineColor": "#F43F5E",
                        "label": "DEATH BENEFIT PAYOUT: $150,000.00",
                        "delayFrac": 0.24,
                    },
                    {
                        "x": 0.0354,
                        "y": 0.8890,
                        "w": 0.2780,
                        "h": 0.0580,
                        "rotDeg": -1.52,
                        "color": "rgba(250, 204, 21, 0.58)",
                        "underlineColor": "#F43F5E",
                        "label": "PRIMARY BENEFICIARY VERIFICATION",
                        "delayFrac": 0.42,
                    },
                ]
            elif "s13e01_inv_06_t0805s" in src_low:
                boxes = [
                    {
                        "x": 0.3540,
                        "y": 0.1580,
                        "w": 0.2620,
                        "h": 0.0540,
                        "rotDeg": 2.80,
                        "color": "rgba(250, 204, 21, 0.58)",
                        "underlineColor": "#F43F5E",
                        "label": "CERTIFICATE OF EMPLOYERS' LIABILITY INSURANCE",
                        "delayFrac": 0.06,
                    },
                    {
                        "x": 0.5470,
                        "y": 0.3280,
                        "w": 0.2020,
                        "h": 0.0490,
                        "rotDeg": 2.90,
                        "color": "rgba(250, 204, 21, 0.58)",
                        "underlineColor": "#F43F5E",
                        "label": "POLICY NUMBER: QLA-02H101-0013",
                        "delayFrac": 0.24,
                    },
                    {
                        "x": 0.3260,
                        "y": 0.7130,
                        "w": 0.3690,
                        "h": 0.0690,
                        "rotDeg": 3.37,
                        "color": "rgba(250, 204, 21, 0.58)",
                        "underlineColor": "#F43F5E",
                        "label": "SIGNED UNDERWRITER: ZURICH INSURANCE CO.",
                        "delayFrac": 0.42,
                    },
                ]
            if len(boxes) >= 2:
                ov["documentHighlights"] = boxes
                ov["parallaxIntensity"] = round(min(float(ov.get("parallaxIntensity") or 0.06), 0.06), 3)
                ov["enableMicroDof"] = False
                doc_slots_highlighted.append(
                    {
                        "slot": ov.get("slot"),
                        "id": ov.get("id"),
                        "startSec": ov.get("startSec"),
                        "endSec": ov.get("endSec"),
                        "src": ov.get("src"),
                        "lineCount": len(boxes),
                    }
                )
            else:
                ov.pop("documentHighlights", None)
    else:
        # Universal candidate scan for S01..S14 (ignores stale parallaxIntensity=0.32 default, enforces 0% portraits & 0% ep-ID leaks)
        doc_candidates: list[tuple[float, dict[str, Any], list[dict[str, Any]]]] = []
        ocr_cache_by_src: dict[str, list[dict[str, Any]]] = {}
        for ov in overlays:
            ec = ov.get("evidenceCallout")
            if isinstance(ec, dict) and _has_anonymity_leak(ec.get("label"), ep_title, ep_up=ep_up):
                ec["label"] = _sanitize_evidence_callout_label(str(ec.get("label") or ""), ep_up=ep_up, ep_title=ep_title)
            ov.pop("documentHighlights", None)
            if not ov.get("enabled", True) or str(ov.get("type") or "").upper() != "IMAGE":
                continue
            dur_ov = float(ov.get("endSec", 0.0)) - float(ov.get("startSec", 0.0))
            if dur_ov < 2.2:
                continue
            src_str = str(ov.get("src") or "")
            src_low = src_str.replace("\\", "/").lower()
            if is_portrait_slot_or_image(src_low):
                continue
            p_int = float(ov.get("parallaxIntensity") if ov.get("parallaxIntensity") is not None else 0.32)
            in_evidence_dir = ("/chung_cu_phap_y/" in src_low) or ("/nhan_chung_dieu_tra/" in src_low)
            has_doc_hint = any(tok in Path(src_low).name for tok in DOC_FILENAME_HINTS)
            if not (in_evidence_dir or has_doc_hint or p_int <= 0.28):
                continue
            disk_p = _resolve_media_to_disk(src_str, repo_root)
            if not disk_p:
                continue
            cache_k = str(disk_p.resolve())
            if cache_k not in ocr_cache_by_src:
                ocr_cache_by_src[cache_k] = _detect_document_highlight_boxes(
                    disk_p, ocr_engine, person_tokens, geo_tokens, src_hint=src_low, ep_title=ep_title
                )
            boxes = ocr_cache_by_src[cache_k]
            if len(boxes) >= 2:
                folder_bonus = 2.5 if "/chung_cu_phap_y/" in src_low else (1.5 if "/nhan_chung_dieu_tra/" in src_low else 0.4)
                flat_bonus = 1.8 if p_int <= 0.14 else 0.0
                rank_score = len(boxes) * 3.0 + folder_bonus + flat_bonus + min(2.0, dur_ov * 0.25)
                doc_candidates.append((rank_score, ov, [dict(b) for b in boxes]))

        doc_candidates.sort(key=lambda item: (-item[0], float(item[1].get("startSec", 0.0))))
        selected_starts: list[float] = []
        used_srcs: set[str] = set()
        for _, ov, boxes in doc_candidates:
            st_ov = float(ov.get("startSec", 0.0))
            src_k = str(ov.get("src") or "").lower()
            if src_k in used_srcs:
                continue
            if any(abs(st_ov - prev_st) < 35.0 for prev_st in selected_starts):
                continue
            ov["documentHighlights"] = boxes
            ov["parallaxIntensity"] = 0.06
            ov["enableMicroDof"] = False
            selected_starts.append(st_ov)
            used_srcs.add(src_k)
            doc_slots_highlighted.append(
                {
                    "slot": ov.get("slot"),
                    "id": ov.get("id"),
                    "startSec": ov.get("startSec"),
                    "endSec": ov.get("endSec"),
                    "src": ov.get("src"),
                    "lineCount": len(boxes),
                }
            )
            if len(doc_slots_highlighted) >= 3:
                break
        doc_slots_highlighted.sort(key=lambda d: float(d.get("startSec", 0.0)))

    # 2. Remove any prior auto-generated v62-* map/waveform layers so re-runs stay 100% idempotent
    base_text_layers: list[dict[str, Any]] = [
        lyr
        for lyr in (timeline.get("textLayers") or [])
        if isinstance(lyr, dict)
        and not str(lyr.get("id") or "").startswith("v62-")
        and str(lyr.get("stylePreset") or "") not in ("crime-scene-map", "forensic-waveform")
    ]
    witness_gaps = compute_merged_witness_gaps(
        overlays,
        witness_windows=timeline.get("witnessWindows"),
        duration_sec=dur_sec,
        min_gap_sec=0.50,
    )
    disabled_ids = _disabled_text_ids(timeline)

    added_maps: list[dict[str, Any]] = []
    added_waveforms: list[dict[str, Any]] = []
    inc_date_for_san = ""

    if ep_up == "S13E01":
        inc_date_for_san = "December 21, 2004"
        osm_mod_s13 = _load_osm_map_builder()
        dyn_maps_s13 = osm_mod_s13.build_case_dynamic_maps(
            ep_up,
            geo,
            repo_root=repo_root,
            allow_network=allow_network,
            persist_cache=persist_cache,
            cache_path=cache_path,
        )
        m1_geom_s13 = dyn_maps_s13["perimeter_sector"]
        m2_geom_s13 = dyn_maps_s13["route_corridor"]
        s13_corr = str(geo.get("corridor_label") or "IL-251 / ROCK RIVER CORRIDOR")
        s13_coords = str(m1_geom_s13.get("coords") or geo.get("coords") or "42.3408°N · 89.0187°W")
        map_specs = [
            {
                "id": "v62-map-01-scene",
                "anchorSec": 250.00,
                "durSec": 7.20,
                "positions": ("top-right", "bottom-right"),
                "badge": "GEOSPATIAL CASE MAP",
                "text": "AL ZULLO'S REMODELING · LOVES PARK, IL",
                "subtext": "Primary Homicide Scene · Showroom & Accounting Office",
                "mapMeta": {
                    "originLabel": "LOVES PARK DISPATCH",
                    "destLabel": "ZULLO REMODELING SHOWROOM",
                    "coords": s13_coords,
                    "distanceLabel": "WINNEBAGO CO., IL",
                    "corridorLabel": s13_corr,
                    "showRoute": True,
                    "mapVariant": "perimeter_sector",
                    "waterPaths": m1_geom_s13["waterPaths"],
                    "roadPaths": m1_geom_s13["roadPaths"],
                    "secondaryPaths": m1_geom_s13["secondaryPaths"],
                    "bridgeLine": m1_geom_s13["bridgeLine"],
                    "originXY": m1_geom_s13["originXY"],
                    "destXY": m1_geom_s13["destXY"],
                    "routePath": m1_geom_s13["routePath"],
                    "perimeterRadius": 26,
                },
            },
            {
                "id": "v62-map-02-route",
                "anchorSec": 426.20,
                "durSec": 5.40,
                "positions": ("top-right", "bottom-right"),
                "badge": "FORENSIC ROUTE TRACE",
                "text": "SHOWROOM → ROCK RIVER ICE BRIDGE",
                "subtext": "Evidence Disposal Corridor · Black Plastic Bag Recovery",
                "mapMeta": {
                    "originLabel": "A: ZULLO SHOWROOM",
                    "destLabel": "B: ROCK RIVER ICE BRIDGE",
                    "coords": str(m2_geom_s13.get("coords") or s13_coords),
                    "distanceLabel": "3.4 MI SW · ROUTE",
                    "corridorLabel": s13_corr,
                    "showRoute": True,
                    "mapVariant": "route_corridor",
                    "waterPaths": m2_geom_s13["waterPaths"],
                    "roadPaths": m2_geom_s13["roadPaths"],
                    "secondaryPaths": m2_geom_s13["secondaryPaths"],
                    "bridgeLine": m2_geom_s13["bridgeLine"],
                    "originXY": m2_geom_s13["originXY"],
                    "destXY": m2_geom_s13["destXY"],
                    "routePath": m2_geom_s13["routePath"],
                    "perimeterRadius": 0,
                },
            },
        ]
        waveform_specs = [
            {
                "id": "v62-wave-01-dispatch",
                "anchorSec": 431.80,
                "durSec": 6.40,
                "positions": ("top-right", "bottom-right"),
                "badge": "POLICE DISPATCH TIP LOG",
                "text": "ROCK RIVER ICE SIGHTING · CITIZEN CALL",
                "subtext": "Loves Park PD Intake · Black Garbage Bag Reported on River Ice",
            },
            {
                "id": "v62-wave-02-recorder",
                "anchorSec": 696.10,
                "durSec": 6.70,
                "positions": ("bottom-left", "top-right"),
                "badge": "RECORDED STATEMENT LOG",
                "text": "SUSPECT INTERVIEW & AUDIT RECORDING",
                "subtext": "Loves Park Detective Bureau · Acoustic Voiceprint Envelope",
            },
            {
                "id": "v62-wave-03-witness-tip",
                "anchorSec": 835.80,
                "durSec": 6.60,
                "positions": ("bottom-left", "top-right"),
                "badge": "EYEWITNESS TIP CALL LOG",
                "text": "BRIDGE TRUCK SIGHTING · CALL RECORD",
                "subtext": "Caller Reported Pickup Stopped on Frozen Rock River Bridge",
            },
        ]
    else:
        inc_date, landmarks = _extract_incident_date_and_landmarks(dossier, transcript, person_tokens, ep_title=ep_title)
        inc_date_for_san = inc_date
        primary_city = str(geo.get("city") or "").strip()
        city_or_prim = primary_city or geo["county"] or geo["state"] or "VERIFIED SCENE"
        city_state = str(geo.get("loc_tag") or city_or_prim)
        loc_tag_up = _truncate_clean(city_state.upper(), 28)
        dist_lbl = _truncate_clean((geo["county"] or city_state or "CASE PERIMETER").upper(), 20)

        loc_anchors: list[float] = []
        audio_anchors: list[float] = []
        city_low = primary_city.lower() if primary_city else ""
        county_low = geo["county"].lower() if geo["county"] else ""
        for seg in transcript or []:
            if not isinstance(seg, dict):
                continue
            st = float(seg.get("start", seg.get("start_sec", 0.0)))
            if st < 32.0 or st > dur_sec - 24.0:
                continue
            low = str(seg.get("text") or "").lower()
            if (
                (city_low and city_low in low)
                or (county_low and county_low in low)
                or any(
                    k in low
                    for k in (
                        "miles",
                        "river",
                        "highway",
                        "bridge",
                        "county",
                        "street",
                        "apartment",
                        "residence",
                        "home in",
                        "motel",
                        "hotel",
                        "found at",
                        "located",
                    )
                )
            ):
                if not loc_anchors or st - loc_anchors[-1] >= 120.0:
                    loc_anchors.append(st)
            if any(
                k in low
                for k in (
                    "called 911",
                    "called police",
                    "911",
                    "operator",
                    "dispatcher",
                    "recorded",
                    "tape",
                    "phone call",
                    "interrogat",
                    "questioned",
                    "interview",
                    "statement",
                    "testified",
                )
            ):
                if not audio_anchors or st - audio_anchors[-1] >= 120.0:
                    audio_anchors.append(st)

        if len(loc_anchors) < 2:
            fallback_locs = [round(dur_sec * 0.21, 2), round(dur_sec * 0.48, 2)]
            for fl in fallback_locs:
                if all(abs(fl - ex) >= 75.0 for ex in loc_anchors):
                    loc_anchors.append(fl)
                if len(loc_anchors) >= 2:
                    break
        if len(audio_anchors) < 2:
            fallback_auds = [round(dur_sec * 0.34, 2), round(dur_sec * 0.64, 2)]
            for fa in fallback_auds:
                if all(abs(fa - ex) >= 75.0 for ex in audio_anchors):
                    audio_anchors.append(fa)
                if len(audio_anchors) >= 2:
                    break

        osm_mod = _load_osm_map_builder()
        dyn_maps = osm_mod.build_case_dynamic_maps(
            ep_up,
            geo,
            repo_root=repo_root,
            allow_network=allow_network,
            persist_cache=persist_cache,
            cache_path=cache_path,
        )
        m1_geom = dyn_maps["perimeter_sector"]
        m2_geom = dyn_maps["route_corridor"]

        vic_last = _extract_person_surname(victims[0]) if victims else ""
        if victims:
            dest_1 = _truncate_clean(
                landmarks[0].upper() if landmarks else (f"{vic_last} RESIDENCE" if vic_last else f"{primary_city.upper() or 'PRIMARY'} CRIME SCENE"),
                24,
            )
            origin_1 = _truncate_clean(
                f"{primary_city.upper()} DISPATCH" if primary_city else "PATROL DISPATCH",
                22,
            )
            if origin_1 == dest_1:
                origin_1 = "PATROL DISPATCH"
            sub_parts_1 = [p for p in (inc_date, f"Victim: {victims[0][:24]}", city_state) if p]
            sub_1 = _truncate_clean(" · ".join(sub_parts_1), 62)
        else:
            dest_1 = _truncate_clean(
                f"{primary_city.upper()} CRIME SCENE" if primary_city else "PRIMARY INCIDENT SITE",
                24,
            )
            origin_1_cand = landmarks[0].upper() if landmarks else (f"{primary_city.upper()} PATROL SECTOR" if primary_city else "FIELD DISPATCH SECTOR")
            origin_1 = _truncate_clean(origin_1_cand, 22)
            if origin_1 == dest_1:
                origin_1 = _truncate_clean(f"{primary_city.upper()} SHERIFF HQ" if primary_city else "FIELD DISPATCH SECTOR", 22)
            if perps:
                sub_1 = _truncate_clean(f"Suspect: {perps[0][:26]} · {city_state}", 62)
            else:
                sub_1 = _truncate_clean(f"Jurisdiction: {city_state} · Trace Sector", 62)

        origin_2 = _truncate_clean(f"A: {(primary_city or city_or_prim).upper()}", 22)
        dest_2_core = _truncate_clean(
            landmarks[1].upper()
            if len(landmarks) >= 2
            else ("FORENSIC DNA LAB" if "LAB" not in origin_1 else f"{(primary_city or city_or_prim).upper()} COURT SECTOR"),
            20,
        )
        dest_2 = _truncate_clean(f"B: {dest_2_core}", 24)
        sub_2 = _truncate_clean(
            f"{primary_city or city_or_prim} Investigation Corridor · Physical Evidence Chain"
            + (f" ({perps[0][:24]})" if perps else ""),
            62,
        )

        headline_1 = _truncate_clean(f"{dest_1} · {loc_tag_up}", 46)
        if "CRIME SCENE · CRIME SCENE" in headline_1:
            headline_1 = _truncate_clean(f"{dest_1} · VERIFIED SECTOR", 46)

        map_specs = [
            {
                "id": "v62-map-01-scene",
                "anchorSec": loc_anchors[0],
                "durSec": 6.50,
                "positions": ("top-right", "bottom-right"),
                "badge": "GEOSPATIAL CASE MAP",
                "text": _scrub_onscreen_anonymity(headline_1, ep_title=ep_title, fallback="PRIMARY INCIDENT SITE · VERIFIED SECTOR"),
                "subtext": _scrub_onscreen_anonymity(sub_1, ep_title=ep_title, fallback=f"Jurisdiction: {city_state} · Trace Sector"),
                "mapMeta": {
                    "originLabel": origin_1,
                    "destLabel": dest_1,
                    "coords": m1_geom["coords"],
                    "distanceLabel": dist_lbl,
                    "corridorLabel": geo["corridor_label"],
                    "showRoute": True,
                    "mapVariant": "perimeter_sector",
                    "waterPaths": m1_geom["waterPaths"],
                    "roadPaths": m1_geom["roadPaths"],
                    "secondaryPaths": m1_geom["secondaryPaths"],
                    "bridgeLine": m1_geom["bridgeLine"],
                    "originXY": m1_geom["originXY"],
                    "destXY": m1_geom["destXY"],
                    "routePath": m1_geom["routePath"],
                    "perimeterRadius": 26,
                },
            },
            {
                "id": "v62-map-02-route",
                "anchorSec": loc_anchors[1],
                "durSec": 6.20,
                "positions": ("top-right", "bottom-right"),
                "badge": "FORENSIC ROUTE TRACE",
                "text": _scrub_onscreen_anonymity(_truncate_clean(f"EVIDENCE TRACE · {loc_tag_up}", 46), ep_title=ep_title, fallback="EVIDENCE TRACE · VERIFIED CORRIDOR"),
                "subtext": _scrub_onscreen_anonymity(sub_2, ep_title=ep_title, fallback="Investigation Corridor · Physical Evidence Chain"),
                "mapMeta": {
                    "originLabel": origin_2,
                    "destLabel": dest_2,
                    "coords": m2_geom["coords"],
                    "distanceLabel": _truncate_clean(f"{geo['state_abbr'] or 'CASE'} ROUTE", 20),
                    "corridorLabel": geo["corridor_label"],
                    "showRoute": True,
                    "mapVariant": "route_corridor",
                    "waterPaths": m2_geom["waterPaths"],
                    "roadPaths": m2_geom["roadPaths"],
                    "secondaryPaths": m2_geom["secondaryPaths"],
                    "bridgeLine": m2_geom["bridgeLine"],
                    "originXY": m2_geom["originXY"],
                    "destXY": m2_geom["destXY"],
                    "routePath": m2_geom["routePath"],
                    "perimeterRadius": 0,
                },
            },
        ]

        waveform_specs = []
        for idx_w, anc_w in enumerate(audio_anchors[:2], start=1):
            w_badge, w_title, w_sub = _summarize_whisper_audio_cue(
                transcript,
                anc_w,
                idx_w,
                victims,
                geo["loc_tag"],
                perps=perps,
                primary_city=primary_city,
                ep_title=ep_title,
            )
            waveform_specs.append(
                {
                    "id": f"v62-wave-0{idx_w}-audio",
                    "anchorSec": anc_w,
                    "durSec": 6.40,
                    "positions": ("top-right", "bottom-left"),
                    "badge": w_badge,
                    "text": w_title,
                    "subtext": w_sub,
                }
            )

    working_layers: list[dict[str, Any]] = []
    for b_lyr in base_text_layers:
        if not isinstance(b_lyr, dict):
            continue
        b_copy = dict(b_lyr)
        if ep_up != "S14E05" or not _is_s14e05_frozen_reference(timeline, repo_root):
            b_copy = _sanitize_base_layer_onscreen(
                b_copy,
                victims=victims,
                geo=geo,
                inc_date=inc_date_for_san,
                ep_title=ep_title,
                ep_up=ep_up,
            )
        b_id = str(b_copy.get("id") or "")
        b_sp = str(b_copy.get("stylePreset") or "")
        if (
            not b_copy.get("enabled", True)
            or b_id in disabled_ids
            or b_sp == "witness-chyron"
        ):
            working_layers.append(b_copy)
            continue
        bs = float(b_copy.get("startSec", 0.0))
        be = float(b_copy.get("endSec", bs + 4.0))
        b_dur = max(1.5, round(be - bs, 3))
        b_pos = str(b_copy.get("position") or "bottom-left")
        if _is_window_clear(
            bs,
            be,
            b_pos,
            witness_gaps,
            working_layers,
            disabled_ids=disabled_ids,
            wit_pad=0.05,
            same_pos_pad=0.08,
        ):
            working_layers.append(b_copy)
        else:
            healed = _fit_safe_window_near_anchor(
                bs,
                b_dur,
                (b_pos,),
                witness_gaps,
                working_layers,
                dur_sec,
                disabled_ids=disabled_ids,
            )
            if healed:
                b_copy["startSec"], b_copy["endSec"], b_copy["position"] = healed
                working_layers.append(b_copy)

    for m_spec in map_specs:
        placed = _fit_safe_window_near_anchor(
            float(m_spec["anchorSec"]),
            float(m_spec["durSec"]),
            tuple(m_spec["positions"]),
            witness_gaps,
            working_layers,
            dur_sec,
            disabled_ids=disabled_ids,
        )
        if not placed:
            continue
        s_sec, e_sec, pos_chosen = placed
        new_lyr = {
            "id": m_spec["id"],
            "text": m_spec["text"],
            "subtext": m_spec["subtext"],
            "badge": m_spec["badge"],
            "startSec": s_sec,
            "endSec": e_sec,
            "position": pos_chosen,
            "stylePreset": "crime-scene-map",
            "mapMeta": m_spec["mapMeta"],
            "fontSize": 21,
            "color": "#F8FAFC",
            "backgroundColor": WCAG_HUD_BG,
            "opacity": 1.0,
            "enabled": True,
        }
        working_layers.append(new_lyr)
        added_maps.append(
            {
                "id": new_lyr["id"],
                "startSec": s_sec,
                "endSec": e_sec,
                "position": pos_chosen,
                "text": new_lyr["text"],
            }
        )

    placed_wave_layers: list[dict[str, Any]] = []
    for w_spec in waveform_specs:
        placed = _fit_safe_window_near_anchor(
            float(w_spec["anchorSec"]),
            float(w_spec["durSec"]),
            tuple(w_spec["positions"]),
            witness_gaps,
            working_layers,
            dur_sec,
            disabled_ids=disabled_ids,
        )
        if not placed:
            continue
        s_sec, e_sec, pos_chosen = placed
        # Refine non-S13E01 spoken excerpt to exact placed [s_sec, e_sec] if shifted > 8s from anchor
        w_badge, w_text, w_sub = w_spec["badge"], w_spec["text"], w_spec["subtext"]
        if ep_up != "S13E01" and abs(s_sec - float(w_spec["anchorSec"])) > 8.0:
            w_badge, w_text, w_sub = _summarize_whisper_audio_cue(
                transcript,
                s_sec,
                len(placed_wave_layers) + 1,
                victims,
                geo["loc_tag"],
                perps=perps,
                primary_city=str(geo.get("city") or ""),
                ep_title=ep_title,
            )
        new_lyr = {
            "id": w_spec["id"],
            "text": w_text,
            "subtext": w_sub,
            "badge": w_badge,
            "startSec": s_sec,
            "endSec": e_sec,
            "position": pos_chosen,
            "stylePreset": "forensic-waveform",
            "waveformBins": [],
            "fontSize": 21,
            "color": "#F8FAFC",
            "backgroundColor": WCAG_HUD_BG,
            "opacity": 1.0,
            "enabled": True,
        }
        working_layers.append(new_lyr)
        placed_wave_layers.append(new_lyr)

    if placed_wave_layers:
        wave_windows = [(float(l["startSec"]), float(l["endSec"])) for l in placed_wave_layers]
        wave_bins_list = extract_waveform_bins_batch(resolved_wav, wave_windows, bins=48)
        for lyr, bins in zip(placed_wave_layers, wave_bins_list):
            lyr["waveformBins"] = bins
            added_waveforms.append(
                {
                    "id": lyr["id"],
                    "startSec": lyr["startSec"],
                    "endSec": lyr["endSec"],
                    "position": lyr["position"],
                    "text": lyr["text"],
                }
            )

    working_layers.sort(key=lambda x: (float(x.get("startSec", 0.0)), str(x.get("id") or "")))
    timeline["textLayers"] = working_layers

    summary = {
        "episode": ep_up,
        "ocr_providers": ocr_providers,
        "wav_source": str(resolved_wav) if resolved_wav else None,
        "geography": geo,
        "document_highlight_slots": doc_slots_highlighted,
        "crime_scene_maps": added_maps,
        "forensic_waveforms": added_waveforms,
    }
    return timeline, summary
