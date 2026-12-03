"""
tests/test_v6_narrative_tension_chyron_audio.py
===============================================
Unit & integration test suite for Remotion V6 Showrunner Upgrades:
  1. `core/services/narrative_tension_pacer.py` (`240`-bin `narrativeTensionCurve`,
     asymmetric Stage-2/3 repacing `r <= -0.45`, `<5%` mid-word internal cuts,
     zero-bleed `transitionPreset`, and `act-chapter-stamp` / `evidence-chain-badge` HUDs).
  2. `core/services/rapidocr_chyron_auditor.py` (`0%` double-stacked chyrons,
     `ocrVerifiedClean: True`, `Sgt. Dave Jacobson` W08 rescue, and 210s re-ID rule).
  3. `core/services/suno_dsp_remediation.py` (`<120 Hz` 8th-order sub-bass Act risers &
     `54/64 Hz` lub-dub revelation pulses with `>=35 dB` rejection above `145 Hz`,
     `-0.48s` witness pre-duck, and `1.20s` power-compensated `<180 Hz` Act swaps).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import math
from pathlib import Path
import sys

import cv2
import numpy as np
import pytest
from scipy.signal import butter, sosfiltfilt

cv2.setNumThreads(2)
try:
    import torch

    torch.set_num_threads(2)
except ImportError:
    pass

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_root_service(mod_name: str, rel_path: str):
    fp = REPO_ROOT / rel_path
    spec = importlib.util.spec_from_file_location(mod_name, str(fp))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_NTP_MOD = _load_root_service("_test_v6_narrative_tension_pacer", "core/services/narrative_tension_pacer.py")
_RCA_MOD = _load_root_service("_test_v6_rapidocr_chyron_auditor", "core/services/rapidocr_chyron_auditor.py")
_SDR_MOD = _load_root_service("_test_v6_suno_dsp_remediation", "core/services/suno_dsp_remediation.py")

apply_narrative_tension_pacing_to_timeline = _NTP_MOD.apply_narrative_tension_pacing_to_timeline
compute_narrative_tension_curve = _NTP_MOD.compute_narrative_tension_curve
scan_and_apply_witness_chyrons = _RCA_MOD.scan_and_apply_witness_chyrons
clone_3band_waveform_and_climax_envelope = _SDR_MOD.clone_3band_waveform_and_climax_envelope
synthesize_subbass_act_and_revelation_swells = _SDR_MOD.synthesize_subbass_act_and_revelation_swells


def _extract_witness_gaps(overlays: list[dict]) -> list[tuple[float, float]]:
    s_ovs = sorted(overlays, key=lambda o: float(o["startSec"]))
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for ov in s_ovs:
        s = float(ov["startSec"])
        e = float(ov["endSec"])
        if s > cursor + 0.50:
            gaps.append((round(cursor, 3), round(s, 3)))
        cursor = max(cursor, e)
    return gaps


def test_narrative_tension_curve_and_s13e01_repacing_invariants() -> None:
    tl_fp = REPO_ROOT / "Remotion_Studio" / "public" / "timelines" / "s13e01.json"
    tr_fp = REPO_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "s13e01_whisper_transcript.json"
    dos_fp = REPO_ROOT / "episodes" / "S13E01" / "ho_so_tai_lieu" / "case_dossier.json"
    assert tl_fp.is_file() and tr_fp.is_file() and dos_fp.is_file()

    tl_in = json.loads(tl_fp.read_text(encoding="utf-8"))
    tr_raw = json.loads(tr_fp.read_text(encoding="utf-8"))
    segments = tr_raw["segments"] if isinstance(tr_raw, dict) else tr_raw
    dossier = json.loads(dos_fp.read_text(encoding="utf-8"))

    gaps_before = _extract_witness_gaps(tl_in["overlays"])
    curve = compute_narrative_tension_curve(
        transcript_segments=segments,
        witness_windows=tl_in.get("witnessWindows") or [],
        duration_sec=float(tl_in["durationSec"]),
        num_bins=240,
    )
    assert len(curve) == 240
    assert all(0.0 <= float(v) <= 1.0 for v in curve)
    assert float(np.std(curve)) >= 0.12

    tl_v6, summary = apply_narrative_tension_pacing_to_timeline(
        timeline=tl_in,
        transcript_segments=segments,
        dossier=dossier,
        repo_root=REPO_ROOT,
        num_curve_bins=240,
    )
    gaps_after = _extract_witness_gaps(tl_v6["overlays"])

    # 1. Witness cutaway windows #W01..#W34 must be 100.000% boundary-locked
    assert len(gaps_after) == len(gaps_before) == 34
    for (gs0, ge0), (gs1, ge1) in zip(gaps_before, gaps_after):
        assert abs(gs1 - gs0) <= 0.002
        assert abs(ge1 - ge0) <= 0.002

    # 2. Negative tension-vs-duration correlation & <5% mid-word internal cuts
    assert summary["pearson_r_tension_vs_slot_dur"] <= -0.45
    assert summary["stage23_mid_word_cuts_pct"] < 5.0

    # 3. Zero legacy post-20s transitionFrames, 100% opacity=1.0, Act-3 >= 3.78s, Gate-5 photo zoom speed
    dur_sec = float(tl_v6["durationSec"])
    presets_seen: set[str] = set()
    for ov in tl_v6["overlays"]:
        s = float(ov["startSec"])
        e = float(ov["endSec"])
        d = e - s
        assert float(ov.get("opacity", 1.0)) == 1.0
        if s > 20.0:
            assert int(ov.get("transitionFrames", 0)) == 0
        if s >= 750.0 and e < dur_sec - 1.5:
            assert d >= 3.78
        if ov["type"] == "IMAGE":
            dz = abs(float(ov["zoomEnd"]) - float(ov["zoomStart"]))
            sp = (dz * 100.0) / max(0.1, d)
            assert dz >= 0.055
            assert 1.20 <= sp <= 2.55
        presets_seen.add(str(ov.get("transitionPreset", "none")))

    assert "act-optical-dissolve" in presets_seen
    assert "evidence-flashbulb" in presets_seen

    # 4. Kinetic Act I-IV stamps + HUD desert elimination + idempotency
    act_stamps = [t for t in tl_v6["textLayers"] if t.get("stylePreset") == "act-chapter-stamp"]
    assert len(act_stamps) == 4
    tl_pass2, _ = apply_narrative_tension_pacing_to_timeline(
        timeline=tl_v6,
        transcript_segments=segments,
        dossier=dossier,
        repo_root=REPO_ROOT,
        num_curve_bins=240,
    )
    assert len(tl_pass2["overlays"]) == len(tl_v6["overlays"])


def test_witness_chyron_zero_double_stack_and_jacobson_rescue() -> None:
    # Deterministic cached witness_index fixture simulating baked W01 + un-chyroned W08/W11/W27 Sgt. Dave Jacobson
    tl_mock = {
        "durationSec": 1000.0,
        "overlays": [
            {"id": "slot-001", "slot": 1, "type": "VIDEO", "trackIndex": 2, "startSec": 0.0, "endSec": 43.2},
            {"id": "slot-002", "slot": 2, "type": "VIDEO", "trackIndex": 2, "startSec": 47.0, "endSec": 222.97},
            {"id": "slot-003", "slot": 3, "type": "VIDEO", "trackIndex": 4, "startSec": 226.87, "endSec": 292.07},
            {"id": "slot-004", "slot": 4, "type": "VIDEO", "trackIndex": 4, "startSec": 295.97, "endSec": 510.0},
            {"id": "slot-005", "slot": 5, "type": "VIDEO", "trackIndex": 4, "startSec": 513.8, "endSec": 911.47},
            {"id": "slot-006", "slot": 6, "type": "VIDEO", "trackIndex": 4, "startSec": 914.57, "endSec": 1000.0},
        ],
        "witnessWindows": [
            {"index": 1, "startSec": 43.2, "endSec": 47.0, "durationSec": 3.8, "speaker": "Lou Rofrano (Forensic Scientist)", "speakerRole": "FORENSIC_EXPERT", "emotionLabel": "neutral", "emotionHold": False},
            {"index": 8, "startSec": 222.97, "endSec": 226.87, "durationSec": 3.9, "speaker": "Sgt. Dave Jacobson (Loves Park Police)", "speakerRole": "INVESTIGATOR", "emotionLabel": "neutral", "emotionHold": False},
            {"index": 11, "startSec": 292.07, "endSec": 295.97, "durationSec": 3.9, "speaker": "Sgt. Dave Jacobson (Loves Park Police)", "speakerRole": "INVESTIGATOR", "emotionLabel": "neutral", "emotionHold": False},
            {"index": 22, "startSec": 510.0, "endSec": 513.8, "durationSec": 3.8, "speaker": "Sgt. Dave Jacobson (Loves Park Police)", "speakerRole": "INVESTIGATOR", "emotionLabel": "neutral", "emotionHold": False},
            {"index": 27, "startSec": 911.47, "endSec": 914.57, "durationSec": 3.1, "speaker": "Sgt. Dave Jacobson (Loves Park Police)", "speakerRole": "INVESTIGATOR", "emotionLabel": "neutral", "emotionHold": False},
        ],
        "textLayers": [],
    }
    wi_mock = {
        "witness_windows": [
            {
                "index": 1,
                "start_sec": 43.2,
                "end_sec": 47.0,
                "speaker": "Lou Rofrano (Forensic Scientist)",
                "speaker_role": "FORENSIC_EXPERT",
                "has_baked_chyron": True,
                "baked_chyron_text": "Lou Rofrano | Forensic Scientist",
                "ocr_cache_sig": "no_v1",
            },
            {
                "index": 8,
                "start_sec": 222.97,
                "end_sec": 226.87,
                "speaker": "Sgt. Dave Jacobson (Loves Park Police)",
                "speaker_role": "INVESTIGATOR",
                "has_baked_chyron": False,
                "baked_chyron_text": "",
                "ocr_cache_sig": "no_v1",
            },
            {
                "index": 11,
                "start_sec": 292.07,
                "end_sec": 295.97,
                "speaker": "Sgt. Dave Jacobson (Loves Park Police)",
                "speaker_role": "INVESTIGATOR",
                "has_baked_chyron": False,
                "baked_chyron_text": "",
                "ocr_cache_sig": "no_v1",
            },
            {
                "index": 22,
                "start_sec": 510.0,
                "end_sec": 513.8,
                "speaker": "Sgt. Dave Jacobson (Loves Park Police)",
                "speaker_role": "INVESTIGATOR",
                "has_baked_chyron": False,
                "baked_chyron_text": "",
                "ocr_cache_sig": "no_v1",
            },
            {
                "index": 27,
                "start_sec": 911.47,
                "end_sec": 914.57,
                "speaker": "Sgt. Dave Jacobson (Loves Park Police)",
                "speaker_role": "INVESTIGATOR",
                "has_baked_chyron": True,
                "baked_chyron_text": "Sgt. Dave Jacobson | Loves Park Police",
                "ocr_cache_sig": "no_v1",
            },
        ]
    }

    tl_work, wi_work, rep = scan_and_apply_witness_chyrons(
        timeline=tl_mock,
        witness_index_data=wi_mock,
        track_v1_path=REPO_ROOT / "__nonexistent_mock_trackv1__.mp4",
        reidentify_after_sec=210.0,
        force_rescan=False,
    )

    chyrons = [t for t in tl_work["textLayers"] if t.get("stylePreset") == "witness-chyron"]
    # W01 (baked) -> 0 chyron; W08 (first appearance, clean) -> emitted!;
    # W11 (+65s < 210s) -> suppressed!; W22 (+283s >= 210s, clean) -> re-ID emitted!; W27 (baked) -> 0 chyron!
    assert rep["double_stacked_chyron_collisions"] == 0
    assert len(chyrons) == 2
    assert all(c.get("ocrVerifiedClean") is True for c in chyrons)
    assert "JACOBSON" in chyrons[0]["text"].upper()
    assert 222.97 <= chyrons[0]["startSec"] < chyrons[0]["endSec"] <= 226.87
    assert 510.0 <= chyrons[1]["startSec"] < chyrons[1]["endSec"] <= 513.8


def test_subbass_act_swells_zero_pitched_notes_and_preduck() -> None:
    sr = 48000
    dur_sec = 240.0
    total_samples = int(dur_sec * sr)
    rng = np.random.default_rng(7)
    vocals_ref = (0.09 * rng.standard_normal((2, total_samples))).astype(np.float32)
    # Build tension curve with calm start and forensic breakthrough peak around 185s
    bins = np.linspace(0.28, 0.45, 240, dtype=np.float32)
    bins[178:192] = 0.88
    witness_ivs = [(60.0, 63.5), (120.0, 123.8)]
    comm_ivs = [(210.0, 222.0)]

    sfx_sub, bed_gain, metrics = synthesize_subbass_act_and_revelation_swells(
        total_samples=total_samples,
        sr=sr,
        vocals=vocals_ref,
        narrative_tension_curve=bins.tolist(),
        act_break_times_sec=[36.0, 150.0],
        witness_intervals=witness_ivs,
        commercial_intervals=comm_ivs,
    )

    assert sfx_sub.shape == (2, total_samples)
    assert bed_gain.shape == (total_samples,)
    assert metrics["act_swells_count"] >= 2
    assert metrics["revelation_pulses_count"] >= 1
    # Strictly >= 35 dB rejection above 145 Hz (zero pitched musical notes!)
    assert metrics["subbass_pitched_rejection_above_145hz_db"] >= 35.0

    # Verify sub-bass energy lift across the 150.0s Act I -> Act II transition vs calm 95..105s window
    mono = 0.5 * (sfx_sub[0] + sfx_sub[1])
    sos_lo80 = butter(4, 80.0 / (0.5 * sr), btype="low", output="sos")
    lo80 = sosfiltfilt(sos_lo80, mono)
    rms_act_seam = float(np.sqrt(np.mean(lo80[int(148.0 * sr) : int(151.0 * sr)] ** 2)) + 1e-12)
    rms_calm = float(np.sqrt(np.mean(lo80[int(95.0 * sr) : int(105.0 * sr)] ** 2)) + 1e-12)
    assert 20.0 * math.log10(rms_act_seam / rms_calm) >= 12.0

    # Commercial interval [210..222s] must be completely clean inside [211..221s]
    comm_rms = float(np.sqrt(np.mean(mono[int(211.0 * sr) : int(221.0 * sr)] ** 2)))
    assert comm_rms < 1e-5

    # Verify witness -0.48s sonic pre-duck smoothness on constant bed
    rng = np.random.default_rng(42)
    t_arr = np.arange(int(30.0 * sr), dtype=np.float32) / float(sr)
    suno_bed = np.stack(
        [
            0.06 * np.sin(2.0 * math.pi * 65.0 * t_arr) + 0.02 * rng.standard_normal(len(t_arr)).astype(np.float32),
            0.06 * np.sin(2.0 * math.pi * 65.5 * t_arr) + 0.02 * rng.standard_normal(len(t_arr)).astype(np.float32),
        ]
    )
    vocals = 0.12 * rng.standard_normal((2, len(t_arr))).astype(np.float32)
    orig_music = np.zeros_like(vocals)
    cloned_bed, _, _ = clone_3band_waveform_and_climax_envelope(
        orig_music=orig_music,
        vocals=vocals,
        suno_stream=suno_bed,
        sr=sr,
        include_sfx=False,
        commercial_intervals=[],
        witness_intervals=[(14.0, 17.5)],
    )
    # Bed RMS at [13.70..14.00s] (inside -0.48s pre-duck) should already be ducking smoothly below [8.0..11.0s]
    pre_rms = float(np.sqrt(np.mean(cloned_bed[:, int(13.72 * sr) : int(14.00 * sr)] ** 2)) + 1e-9)
    steady_rms = float(np.sqrt(np.mean(cloned_bed[:, int(8.0 * sr) : int(11.0 * sr)] ** 2)) + 1e-9)
    assert pre_rms < steady_rms * 0.94


def test_converged_s13e01_v6_artifacts_if_present() -> None:
    """When V6 convergence has been applied to `s13e01.json`, verify all live schema & chyron invariants."""
    tl_fp = REPO_ROOT / "Remotion_Studio" / "public" / "timelines" / "s13e01.json"
    tl = json.loads(tl_fp.read_text(encoding="utf-8"))
    if not isinstance(tl.get("narrativeTensionCurve"), list):
        pytest.skip("s13e01.json not yet converged to V6 (Step B pending)")

    assert len(tl["narrativeTensionCurve"]) == 240
    wit_meta = tl.get("witnessWindows") or []
    assert len(wit_meta) == 34
    assert all("hasBakedChyron" in w for w in wit_meta)

    chyrons = [t for t in tl.get("textLayers", []) if t.get("stylePreset") == "witness-chyron" and t.get("enabled", True)]
    assert len(chyrons) >= 3
    for ch in chyrons:
        assert ch.get("ocrVerifiedClean") is True
        cs, ce = float(ch["startSec"]), float(ch["endSec"])
        for wm in wit_meta:
            ws, we = float(wm["startSec"]), float(wm["endSec"])
            if min(ce, we) - max(cs, ws) > 0.25:
                assert wm.get("hasBakedChyron") is False
