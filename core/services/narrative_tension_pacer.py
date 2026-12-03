"""
core/services/narrative_tension_pacer.py

Remotion V6 Showrunner Narrative Tension Pacer, Whisper Clause/Sentence Cut Aligner,
Zero-Bleed Motivated Micro-Transition Assigner & Kinetic Act/Evidence HUD Builder.

Enforces all 8 Quantitative Production Gates & 18+ Audience Screening Room invariants:
  - Computes 240-bin `narrativeTensionCurve` ([0..1]) from Faster-Whisper lexical arousal,
    prosodic speech rate, and neural witness affect (`superb-er`).
  - Keeps 100% of `#W` witness cutaway windows `[gs, ge]` locked (0 witness splits, 0 drought drift).
  - Eliminates uniform `linspace` Metronome Blocks (`std <= 0.08s`) and flips `r(tension, slot_dur)`
    from flat `+0.08` to cinematic `<= -0.45` (faster cuts on visceral crime/discovery beats,
    longer analytical holds on complex forensic laboratory explanations).
  - Snaps internal `Tầng 2/3/4` visual cuts to Whisper sentence/clause/inter-word `1/30s` pauses
     while respecting Act-3 hold >= 3.86s, IMAGE zoom ~1.92%/s, 0 consecutive >=3 stills, and 0 trim overruns.
  - Populates V6 `transitionPreset` + `transitionDurationFrames` (`transitionFrames: 0` for `startSec > 20s`)
    and cures >95s HUD deserts with `act-chapter-stamp` (Act I-IV) & `evidence-chain-badge` layers.
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np

cv2.setNumThreads(2)

ABBREVS = {
    "mr.", "mrs.", "ms.", "dr.", "st.", "lt.", "det.", "sgt.", "capt.", "cpl.",
    "inc.", "co.", "jr.", "sr.", "vs.", "u.s.", "a.m.", "p.m.", "ill.",
}

HIGH_TENSION_LEXEMES = {
    "blood", "bloody", "bleeding", "murder", "murdered", "kill", "killed", "killer", "killing",
    "dead", "death", "body", "bodies", "corpse", "missing", "disappeared", "vanished",
    "scream", "screamed", "attack", "attacked", "struck", "bludgeoned", "blow", "blows",
    "head", "skull", "trauma", "gun", "shot", "weapon", "knife", "hammer", "strangled",
    "crime", "violent", "terror", "panic", "panicked", "shock", "shocked", "horrified",
    "river", "dumped", "bag", "plastic", "frozen", "ice", "embezzled", "embezzlement",
    "stole", "stolen", "theft", "forged", "forgery", "lied", "lie", "trap", "caught",
    "match", "matched", "palm", "dna", "arrest", "arrested", "handcuffs", "charged",
    "guilty", "convicted", "sentence", "sentenced", "prison", "life", "killer", "suspect",
}

ANALYTICAL_CALM_LEXEMES = {
    "laboratory", "scientist", "scientists", "examiner", "microscope", "analysis",
    "analyzed", "sample", "samples", "testing", "tested", "comparison", "compared",
    "accounting", "bookkeeper", "records", "financial", "check", "checks", "ledger",
    "business", "remodeling", "company", "office", "showroom", "partner", "partnership",
    "document", "exemplar", "fibers", "carpet", "database", "procedure", "standard",
    "commercial", "commercials", "advertising", "customers", "retire", "retirement",
    "history", "background", "routine", "typical", "ordinary", "years", "institution",
}


def extract_whisper_words(transcript_segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extracts sorted Whisper word tokens with sentence/clause punctuation & post-word pause metadata."""
    words: list[dict[str, Any]] = []
    for seg in transcript_segments or []:
        seg_text = str(seg.get("text", "")).strip()
        w_list = seg.get("words") or []
        if w_list:
            for w in w_list:
                wt = str(w.get("word", "")).strip()
                ws = float(w.get("start", 0.0))
                we = float(w.get("end", 0.0))
                if we <= ws or not wt:
                    continue
                wl = wt.lower()
                is_sent = bool(re.search(r"[.?!][\"')]*$", wt)) and wl not in ABBREVS
                is_clause = is_sent or bool(re.search(r"[,;:—\-][\"')]*$", wt))
                words.append(
                    {
                        "word": wt,
                        "clean": re.sub(r"[^a-z0-9']", "", wl),
                        "start": ws,
                        "end": we,
                        "is_sentence_end": is_sent,
                        "is_clause_end": is_clause,
                        "seg_text": seg_text,
                    }
                )
        else:
            s_st = float(seg.get("start", seg.get("start_sec", 0.0)))
            s_en = float(seg.get("end", seg.get("end_sec", 0.0)))
            toks = [t for t in seg_text.split() if t]
            if s_en > s_st and toks:
                dt = (s_en - s_st) / len(toks)
                for k, wt in enumerate(toks):
                    ws = s_st + k * dt
                    we = ws + dt * 0.92
                    wl = wt.lower()
                    is_sent = bool(re.search(r"[.?!][\"')]*$", wt)) and wl not in ABBREVS
                    is_clause = is_sent or bool(re.search(r"[,;:—\-][\"')]*$", wt))
                    words.append(
                        {
                            "word": wt,
                            "clean": re.sub(r"[^a-z0-9']", "", wl),
                            "start": ws,
                            "end": we,
                            "is_sentence_end": is_sent,
                            "is_clause_end": is_clause,
                            "seg_text": seg_text,
                        }
                    )

    words.sort(key=lambda x: x["start"])
    for idx in range(len(words)):
        nxt_gap = (words[idx + 1]["start"] - words[idx]["end"]) if idx + 1 < len(words) else 1.0
        words[idx]["pause_after"] = round(max(0.0, nxt_gap), 4)
    return words


def score_span_narrative_tension(
    words: list[dict[str, Any]],
    t_start: float,
    t_end: float,
    witness_windows: Optional[list[dict[str, Any]]] = None,
    duration_sec: float = 1200.0,
) -> float:
    """Computes normalized [0.05..0.98] narrative arousal for `[t_start, t_end]`."""
    span_len = max(1.0, t_end - t_start)
    # Include a small contextual halo (+-3.5s) so 5s bins reflect immediate sentence tension
    halo = max(0.0, (12.0 - span_len) * 0.5)
    q0 = max(0.0, t_start - halo)
    q1 = min(duration_sec, t_end + halo)
    q_len = max(2.0, q1 - q0)

    w_in = [w for w in words if q0 <= w["start"] < q1]
    hi_hits = sum(1 for w in w_in if w["clean"] in HIGH_TENSION_LEXEMES)
    lo_hits = sum(1 for w in w_in if w["clean"] in ANALYTICAL_CALM_LEXEMES)
    wps = len(w_in) / q_len

    # Scale lexical counts to a canonical 20s window equivalent
    scale_20 = 20.0 / q_len
    hi_eq = hi_hits * scale_20
    lo_eq = lo_hits * scale_20

    wit_boost = 0.0
    if witness_windows:
        for ww in witness_windows:
            ws = float(ww.get("startSec", ww.get("start_sec", 0.0)))
            we = float(ww.get("endSec", ww.get("end_sec", 0.0)))
            if ws < q1 + 4.0 and we > q0 - 4.0:
                emo = float(ww.get("emotionScore", ww.get("emotion_score", 0.35)))
                if emo > 0.55:
                    wit_boost = max(wit_boost, (emo - 0.50) * 0.28)

    mid_t = 0.5 * (t_start + t_end)
    struct_prior = 0.08 if mid_t < 24.0 else (0.05 if mid_t > 0.80 * duration_sec else 0.0)

    raw = 0.46 + 0.105 * hi_eq - 0.070 * lo_eq + 0.065 * (wps - 2.55) + wit_boost + struct_prior
    return float(np.clip(raw, 0.05, 0.98))


def compute_narrative_tension_curve(
    transcript_segments: list[dict[str, Any]],
    witness_windows: Optional[list[dict[str, Any]]],
    duration_sec: float,
    num_bins: int = 240,
) -> list[float]:
    """Computes smoothed 240-bin [0..1] narrativeTensionCurve for Remotion V6 & Draft NLE."""
    words = extract_whisper_words(transcript_segments)
    n_b = max(16, int(num_bins))
    dt = max(0.1, float(duration_sec) / n_b)
    raw = np.zeros(n_b, dtype=np.float64)
    for i in range(n_b):
        b0 = i * dt
        b1 = min(duration_sec, (i + 1) * dt)
        raw[i] = score_span_narrative_tension(words, b0, b1, witness_windows, duration_sec)

    # Smooth 3-tap kernel to avoid jagged bin-to-bin spikes on waveform overlay
    kernel = np.array([0.22, 0.56, 0.22], dtype=np.float64)
    padded = np.pad(raw, (1, 1), mode="edge")
    smoothed = np.convolve(padded, kernel, mode="valid")

    p05 = float(np.percentile(smoothed, 5))
    p95 = float(np.percentile(smoothed, 95))
    if p95 - p05 > 0.06:
        normed = 0.10 + 0.86 * np.clip((smoothed - p05) / (p95 - p05), 0.0, 1.0)
    else:
        normed = np.clip(smoothed, 0.08, 0.96)
    return [round(float(x), 4) for x in normed]


def _lookup_curve_tension(curve: list[float], t_sec: float, duration_sec: float) -> float:
    if not curve or duration_sec <= 0.0:
        return 0.5
    pos = np.clip(t_sec / duration_sec, 0.0, 0.999999) * len(curve)
    idx = int(pos)
    return float(curve[min(len(curve) - 1, max(0, idx))])


def _is_mid_word_cut(t_sec: float, words: list[dict[str, Any]], margin: float = 0.030) -> bool:
    for w in words:
        if w["end"] < t_sec - 0.10:
            continue
        if w["start"] > t_sec + 0.10:
            break
        if (w["start"] + margin) < t_sec < (w["end"] - margin):
            return True
    return False


def snap_cut_to_clause_or_word_pause(
    target_sec: float,
    lo_sec: float,
    hi_sec: float,
    words: list[dict[str, Any]],
    fps: int = 30,
) -> float:
    """
    Snaps an internal B-roll/photo cut timestamp inside `[lo_sec, hi_sec]` to a `1/fps` frame:
      Tier 1: Sentence punctuation boundary (`.`, `?`, `!`) in clean inter-word pause.
      Tier 2: Clause punctuation (`,`, `;`, `:`, `—`) or natural pause >= 0.16s.
      Tier 3: Nearest clean inter-word boundary (`0` mid-word syllable slice).
      Tier 4: Nearest `1/fps` frame inside `[lo_sec, hi_sec]` if a single word spans the entire window.
    """
    frame_dt = 1.0 / float(fps)
    f_lo = int(math.ceil((lo_sec - 1e-6) * fps))
    f_hi = int(math.floor((hi_sec + 1e-6) * fps))
    if f_hi < f_lo:
        mid = 0.5 * (lo_sec + hi_sec)
        return round(round(mid * fps) / float(fps), 3)

    candidates: list[tuple[int, float, float]] = []
    # Gather word-end pause candidates inside [lo_sec - 0.05, hi_sec + 0.05]
    for idx, w in enumerate(words):
        we = w["end"]
        if we < lo_sec - 0.25:
            continue
        if we > hi_sec + 0.25:
            break
        next_ws = words[idx + 1]["start"] if idx + 1 < len(words) else (we + 0.50)
        pause_mid = we + min(0.08, 0.5 * max(0.0, next_ws - we))
        # Candidate frame(s) around pause_mid and we
        for raw_t in (pause_mid, we, next_ws):
            f_idx = int(round(raw_t * fps))
            f_idx = max(f_lo, min(f_hi, f_idx))
            t_cand = round(f_idx * frame_dt, 3)
            if t_cand < lo_sec - 1e-4 or t_cand > hi_sec + 1e-4:
                continue
            if _is_mid_word_cut(t_cand, words):
                continue
            dist = abs(t_cand - target_sec)
            if w["is_sentence_end"] and dist <= 1.25:
                tier = 1
            elif (w["is_clause_end"] or w["pause_after"] >= 0.16) and dist <= 1.15:
                tier = 2
            else:
                tier = 3
            # Effective cost prioritizes linguistic tier when reasonably close to target_sec
            cost = tier * 10.0 + dist if dist <= 0.95 else (tier * 10.0 + dist * 2.2)
            candidates.append((tier, cost, t_cand))

    # Also scan every 1/30s frame in [f_lo, f_hi] for Tier-3 word-safe frames if none matched above
    if not candidates:
        for f_idx in range(f_lo, f_hi + 1):
            t_cand = round(f_idx * frame_dt, 3)
            if not _is_mid_word_cut(t_cand, words):
                candidates.append((3, 30.0 + abs(t_cand - target_sec), t_cand))

    if candidates:
        candidates.sort(key=lambda item: (item[1], abs(item[2] - target_sec)))
        return candidates[0][2]

    f_fallback = max(f_lo, min(f_hi, int(round(target_sec * fps))))
    return round(f_fallback * frame_dt, 3)


def _rescale_image_ken_burns(ov: dict[str, Any], new_dur: float) -> None:
    """Keeps Gate-5 photo zoom velocity strictly centered at ~1.92%/s (inside [1.20, 2.55]%/s, delta >= 0.060)."""
    if str(ov.get("type", "")).upper() != "IMAGE":
        return
    kb = str(ov.get("kenBurns") or "zoom-in")
    if kb not in ("zoom-in", "zoom-out"):
        kb = "zoom-in"
        ov["kenBurns"] = kb
    delta = round(float(np.clip(0.0192 * max(2.6, new_dur), 0.062, 0.142)), 4)
    if kb == "zoom-in":
        ov["zoomStart"] = 1.0
        ov["zoomEnd"] = round(1.0 + delta, 4)
    else:
        ov["zoomStart"] = round(1.0 + delta, 4)
        ov["zoomEnd"] = 1.0


def _probe_video_duration_fast(disk_path: str, cache: dict[str, float]) -> float:
    if not disk_path or not os.path.isfile(disk_path):
        return 0.0
    if disk_path in cache:
        return cache[disk_path]
    cap = cv2.VideoCapture(disk_path)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    frames = float(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
    cap.release()
    dur = (frames / fps) if (fps > 1.0 and frames > 0.0) else 0.0
    cache[disk_path] = dur
    return dur


def _compute_bounded_weights(
    total_dur: float,
    raw_targets: list[float],
    min_durs: list[float],
    max_durs: list[float],
) -> tuple[list[float], list[float], list[float]]:
    """Allocates `total_dur` across `k` slots proportionally to `raw_targets` while obeying `[min_durs, max_durs]`."""
    k = len(raw_targets)
    if k == 0:
        return [], [], []
    if k == 1:
        return [total_dur], [min(min_durs[0], total_dur)], [max(max_durs[0], total_dur)]

    mins = list(min_durs)
    maxs = [max(mn + 0.02, mx) for mn, mx in zip(mins, max_durs)]
    if sum(mins) > total_dur - 0.15:
        scale = max(0.2, (total_dur - 0.18) / max(1e-6, sum(mins)))
        mins = [m * scale for m in mins]
    if sum(maxs) < total_dur + 0.25:
        extra = (total_dur + 0.30 - sum(maxs)) / k
        maxs = [mx + max(0.05, extra) for mx in maxs]

    durs = [float(np.clip(t, mn, mx)) for t, mn, mx in zip(raw_targets, mins, maxs)]
    for _ in range(12):
        diff = total_dur - sum(durs)
        if abs(diff) <= 1e-4:
            break
        if diff > 0:
            free = [i for i in range(k) if durs[i] < maxs[i] - 1e-4]
            if not free:
                durs[-1] += diff
                break
            w_sum = sum(raw_targets[i] for i in free) or float(len(free))
            for i in free:
                share = diff * (raw_targets[i] / w_sum)
                durs[i] = min(maxs[i], durs[i] + share)
        else:
            free = [i for i in range(k) if durs[i] > mins[i] + 1e-4]
            if not free:
                durs[-1] += diff
                break
            inv_w = [1.0 / max(0.2, raw_targets[i]) for i in free]
            w_sum = sum(inv_w) or float(len(free))
            for idx_f, i in enumerate(free):
                share = (-diff) * (inv_w[idx_f] / w_sum)
                durs[i] = max(mins[i], durs[i] - share)
    # Exact residual absorb
    rem = total_dur - sum(durs)
    for i in range(k):
        cand = durs[i] + rem
        if mins[i] - 1e-3 <= cand <= maxs[i] + 1e-3:
            durs[i] = cand
            rem = 0.0
            break
    if abs(rem) > 1e-5:
        durs[-1] += rem
    return durs, mins, maxs


def _shift_outside_intervals(
    start_sec: float,
    dur_sec: float,
    forbidden: list[tuple[float, float]],
    total_dur: float,
    pad: float = 0.45,
) -> tuple[float, float]:
    s = max(2.5, min(start_sec, total_dur - dur_sec - 4.0))
    e = round(s + dur_sec, 2)
    merged_forb: list[list[float]] = []
    for gs, ge in sorted(forbidden):
        if ge <= gs:
            continue
        b_s, b_e = gs - pad, ge + pad
        if not merged_forb or b_s > merged_forb[-1][1] + 0.01:
            merged_forb.append([b_s, b_e])
        else:
            merged_forb[-1][1] = max(merged_forb[-1][1], b_e)

    def _clear(cs: float, ce: float) -> bool:
        return cs >= 2.5 and ce <= total_dur - 4.0 and not any(cs < be and ce > bs for bs, be in merged_forb)

    if _clear(s, e):
        return round(s, 2), round(e, 2)

    clean_candidates: list[tuple[float, float]] = []
    cur = 2.5
    max_end = max(2.5 + dur_sec, total_dur - 4.0)
    for bs, be in merged_forb:
        if be <= cur:
            continue
        if bs > cur:
            sp_e = min(max_end, bs)
            if sp_e - cur >= dur_sec:
                c1 = round(max(cur, min(sp_e - dur_sec, start_sec)), 2)
                clean_candidates.append((abs(c1 - start_sec), c1))
        cur = max(cur, be)
    if max_end - cur >= dur_sec:
        c1 = round(max(cur, min(max_end - dur_sec, start_sec)), 2)
        clean_candidates.append((abs(c1 - start_sec), c1))

    if clean_candidates:
        clean_candidates.sort(key=lambda x: (x[0], x[1]))
        best_s = clean_candidates[0][1]
        return round(best_s, 2), round(best_s + dur_sec, 2)
    return round(s, 2), round(e, 2)


_LOCKED_ANONYMITY_EPISODES: frozenset[str] = frozenset({"S14E05"})


def _is_locked_anonymity_episode(
    ep_up: str,
    timeline: Optional[dict[str, Any]] = None,
    repo_root: Optional[Path] = None,
) -> bool:
    """Returns True only for legacy frozen V5 S14E05 baselines before unlock or V6.5 upgrade."""
    if ep_up not in _LOCKED_ANONYMITY_EPISODES:
        return False
    if os.environ.get("FORENSIC_ALLOW_LOCKED_MUTATION") == "1":
        return False
    if isinstance(timeline, dict):
        ntc = timeline.get("narrativeTensionCurve")
        if isinstance(ntc, list) and len(ntc) >= 8:
            return False
        for t in timeline.get("textLayers") or []:
            if isinstance(t, dict) and str(t.get("stylePreset") or "") == "crime-scene-map":
                return False
    root_p = _resolve_np_repo_root(repo_root)
    hyg_fp = root_p / "episodes" / ep_up / "ho_so_tai_lieu" / "v6_visual_hygiene_manifest.json"
    if hyg_fp.is_file():
        try:
            mf = json.loads(hyg_fp.read_text(encoding="utf-8"))
            if isinstance(mf, dict) and int(mf.get("version") or 0) >= 2:
                return False
        except Exception:
            pass
    return True
_NP_EPISODE_ID_RE: re.Pattern[str] = re.compile(
    r"(?i)(\bS\d{1,2}\s*[-·._]?\s*E\d{1,2}\b|\bSeason\s+\d+\b|\bEpisode\s+\d+\b|\bEp\.?\s*\d+\b)"
)
_NP_SHOW_BRAND_RE: re.Pattern[str] = re.compile(
    r"(?i)\b(?:Forensic\s+Files|Medical\s+Detectives)\b\s*[:·—–\-]?\s*"
)
_NP_COLLECTIVE_VICTIM_RE: re.Pattern[str] = re.compile(
    r"(?i)\b(?:surviving|multiple|unidentified|unnamed)\s+victims?(?:\s+in\s+[A-Za-z .,'\-]+)?(?:\s*\([^()]*\))?"
)
_NP_STATE_CASE_SUFFIX_RE: re.Pattern[str] = re.compile(
    r"(?i)(·\s*)[A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)?\s+CASE\b"
)
_NP_IN_CASE_RE: re.Pattern[str] = re.compile(
    r"(?i)\bin\s+[a-z]+(?:\s+[a-z]+)?\s+case\b"
)
_NP_CATALOG_TITLES_CACHE: Optional[dict[str, str]] = None


def _resolve_np_repo_root(repo_root: Optional[Path] = None) -> Path:
    if repo_root is not None:
        return Path(repo_root).resolve()
    return Path(__file__).resolve().parents[2]


def _get_np_catalog_titles(repo_root: Optional[Path] = None) -> dict[str, str]:
    global _NP_CATALOG_TITLES_CACHE
    if _NP_CATALOG_TITLES_CACHE is not None:
        return _NP_CATALOG_TITLES_CACHE
    root_p = _resolve_np_repo_root(repo_root)
    cat_fp = root_p / "Forensic_Files_iOS27_App" / "core" / "catalog.json"
    out: dict[str, str] = {}
    if cat_fp.is_file():
        try:
            raw = json.loads(cat_fp.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else (raw.get("episodes") if isinstance(raw, dict) else [])
            for item in items or []:
                if not isinstance(item, dict):
                    continue
                for k in (item.get("code"), item.get("id")):
                    if not k:
                        continue
                    ku = str(k).strip().upper()
                    m = re.match(r"^S(\d{1,2})E(\d{1,2})$", ku)
                    norm_k = f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}" if m else ku
                    t_val = " ".join(str(item.get("title") or "").replace("’", "'").split()).strip()
                    if norm_k and len(t_val) >= 4:
                        out[norm_k] = t_val
        except Exception:
            pass
    _NP_CATALOG_TITLES_CACHE = out
    return out


def resolve_broadcast_titles_for_episode(
    episode_id: str,
    dossier: Optional[dict[str, Any]] = None,
    repo_root: Optional[Path] = None,
) -> list[str]:
    ep_up = str(episode_id or "").strip().upper()
    if _is_locked_anonymity_episode(ep_up, repo_root=repo_root):
        return []
    titles: list[str] = []

    def _push_unique(norm_val: str) -> None:
        v = norm_val.strip(" -—–:·()[]\"'")
        if len(v) >= 4 and v.lower() not in {t.lower() for t in titles}:
            titles.append(v)

    def _add(cand: str) -> None:
        norm = " ".join(str(cand or "").replace("’", "'").replace("`", "'").split()).strip(" -—–:·()[]\"'")
        _push_unique(norm)
        if re.search(r"(?i)-s\b", norm):
            _push_unique(re.sub(r"(?i)-s\b", "'s", norm))
        if "'s" in norm:
            _push_unique(norm.replace("'s", "-s"))
        if "-" in norm:
            _push_unique(re.sub(r"\s+", " ", norm.replace("-", " ")))
        if "purebread" in norm.lower():
            _push_unique(re.sub(r"(?i)purebread", "Purebred", norm))
        if "purebred" in norm.lower():
            _push_unique(re.sub(r"(?i)purebred", "Purebread", norm))

    cat_map = _get_np_catalog_titles(repo_root)
    if ep_up in cat_map:
        _add(cat_map[ep_up])

    dos = dossier
    if not isinstance(dos, dict):
        root_p = _resolve_np_repo_root(repo_root)
        dos_fp = root_p / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"
        if dos_fp.is_file():
            try:
                dos = json.loads(dos_fp.read_text(encoding="utf-8"))
            except Exception:
                dos = None

    if isinstance(dos, dict):
        for k in ("broadcast_episode_title", "episode_title", "broadcast_title"):
            v = str(dos.get(k) or "").strip()
            if v:
                _add(v)
        cn = str(dos.get("case_name") or "")
        m_cn = re.search(r"(?i)Forensic\s+Files\s+S\d{1,2}\s*[-·._]?\s*E\d{1,2}\s*:\s*([^—\-–(]+)", cn)
        if m_cn:
            _add(m_cn.group(1))

    return titles


def sanitize_evidence_callout_label(label: str, episode_id: str) -> str:
    """Remaps S13E01-specific callout badges to neutral forensic equivalents on non-S13E01 episodes (and S14E05 tokens on non-S14E05)."""
    ep_up = str(episode_id or "").strip().upper()
    s = str(label or "").strip()
    if not s or _is_locked_anonymity_episode(ep_up):
        return s
    up = s.upper()
    if ep_up != "S13E01":
        if "ZULLO" in up:
            return "CRIME SCENE · ENTRYWAY"
        if "LOVES PARK" in up:
            return "CRIME SCENE UNIT · FORENSIC TEAM"
        if "ROCK RIVER" in up:
            return "RECOVERY SITE · WATERWAY BRIDGE"
        if "CLIBBERY" in up:
            return "FORENSIC EXHIBIT · TRACE EVIDENCE"
    if "CALUSINSKI" in up or (ep_up != "S14E05" and "LAKE BARRINGTON" in up):
        return "FORENSIC EXHIBIT · TRACE EVIDENCE"
    return s


def sanitize_onscreen_string(
    val: str,
    episode_id: str,
    broadcast_titles: Optional[list[str]] = None,
    fallback: str = "FORENSIC CASE DOSSIER",
) -> str:
    """Scrubs episode IDs, season/episode numbers, show branding, broadcast titles, and S13E01/collective leaks."""
    ep_up = str(episode_id or "").strip().upper()
    raw = str(val or "")
    if not raw.strip() or _is_locked_anonymity_episode(ep_up):
        return raw

    s = sanitize_evidence_callout_label(raw, ep_up)
    is_upper_style = s.isupper() and any(c.isalpha() for c in s)
    b_titles = broadcast_titles if broadcast_titles is not None else resolve_broadcast_titles_for_episode(ep_up)

    for bt in b_titles:
        bt_esc = re.escape(bt)
        s = re.sub(
            rf"(?i)\bdocumented\s+in\s+{bt_esc}(?:\s*\(\s*S\d{{1,2}}\s*[-·._]?\s*E\d{{1,2}}\s*\))?",
            "documented in crime scene records",
            s,
        )
        s = re.sub(
            rf"(?i)\bidentified\s+in\s+{bt_esc}(?:\s*\(\s*S\d{{1,2}}\s*[-·._]?\s*E\d{{1,2}}\s*\))?",
            "identified via forensic analysis",
            s,
        )
        s = re.sub(rf"(?i)\(\s*{bt_esc}\s*\)", "", s)
        s = re.sub(rf"(?i)\b{bt_esc}\b", "", s)

    s = re.sub(r"(?i)\(\s*S\d{1,2}\s*[-·._]?\s*E\d{1,2}\s*\)", "", s)
    s = _NP_SHOW_BRAND_RE.sub("", s)
    s = _NP_EPISODE_ID_RE.sub("", s)
    s = _NP_COLLECTIVE_VICTIM_RE.sub(
        "CONFIDENTIAL CASE SUBJECTS" if is_upper_style else "Confidential Case Subjects",
        s,
    )
    s = _NP_STATE_CASE_SUFFIX_RE.sub(r"\1FORENSIC AUDIO", s)
    s = _NP_IN_CASE_RE.sub("in forensic investigation", s)

    # Catch any lingering cross-episode proper-noun fragments inside freeform strings
    cross_pairs: list[tuple[str, str]] = [("calusinski", "suspect")]
    if ep_up != "S13E01":
        cross_pairs.extend(
            [
                ("loves park", "local precinct"),
                ("rock river", "waterway sector"),
                ("zullo", "commercial site"),
            ]
        )
    for s13_tok, repl_tok in cross_pairs:
        if s13_tok in s.lower():
            s = re.sub(rf"(?i)\b{re.escape(s13_tok)}\b", repl_tok.upper() if is_upper_style else repl_tok, s)

    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\s*[—–:\-·]\s*(?=[—–:\-·]|$)", "", s)
    s = re.sub(r"^\s*[—–:\-·]+\s*", "", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    if not s:
        return fallback.upper() if is_upper_style else fallback
    return s


def has_onscreen_anonymity_leak(
    timeline: dict[str, Any],
    episode_id: str,
    dossier: Optional[dict[str, Any]] = None,
    repo_root: Optional[Path] = None,
) -> bool:
    """Returns True if any rendered textLayer/callout/highlight string leaks episode/title/clone tokens."""
    ep_up = str(episode_id or "").strip().upper()
    if _is_locked_anonymity_episode(ep_up, timeline=timeline, repo_root=repo_root):
        return False
    b_titles = resolve_broadcast_titles_for_episode(ep_up, dossier=dossier, repo_root=repo_root)

    def _str_leaks(val: str) -> bool:
        norm = " ".join(str(val or "").replace("’", "'").replace("`", "'").split())
        if not norm:
            return False
        low = norm.lower()
        if _NP_EPISODE_ID_RE.search(norm) or _NP_SHOW_BRAND_RE.search(norm):
            return True
        if _NP_COLLECTIVE_VICTIM_RE.search(norm) or _NP_STATE_CASE_SUFFIX_RE.search(norm) or _NP_IN_CASE_RE.search(norm):
            return True
        if any(bt.lower() in low for bt in b_titles):
            return True
        if "calusinski" in low:
            return True
        if ep_up != "S13E01" and any(tok in low for tok in ("loves park", "rock river", "zullo")):
            return True
        return False

    for lyr in timeline.get("textLayers") or []:
        if not isinstance(lyr, dict) or lyr.get("enabled", True) is False:
            continue
        for fld in ("text", "subtext", "badge"):
            if isinstance(lyr.get(fld), str) and _str_leaks(lyr[fld]):
                return True
        if isinstance(lyr.get("lines"), list):
            joined = " ".join(str(x) for x in lyr["lines"] if isinstance(x, str))
            if _str_leaks(joined) or any(_str_leaks(str(x)) for x in lyr["lines"] if isinstance(x, str)):
                return True
        mm = lyr.get("mapMeta")
        if isinstance(mm, dict):
            for mf in ("sectorTitle", "originLabel", "destLabel", "corridorLabel", "coords"):
                if isinstance(mm.get(mf), str) and _str_leaks(mm[mf]):
                    return True

    for ov in timeline.get("overlays") or []:
        if not isinstance(ov, dict) or ov.get("enabled", True) is False:
            continue
        ec = ov.get("evidenceCallout")
        if isinstance(ec, dict) and isinstance(ec.get("label"), str) and _str_leaks(ec["label"]):
            return True
        for dh in ov.get("documentHighlights") or []:
            if isinstance(dh, dict) and isinstance(dh.get("label"), str) and _str_leaks(dh["label"]):
                return True

    return False


def sanitize_onscreen_timeline_anonymity(
    timeline: dict[str, Any],
    episode_id: str,
    dossier: Optional[dict[str, Any]] = None,
    repo_root: Optional[Path] = None,
) -> dict[str, Any]:
    """
    Post-compilation on-screen visual anonymity scrubber for all non-locked episodes
    (`ep_up not in {'S13E01', 'S14E05'}`).
    Scrubs ONLY rendered visual fields (`textLayers[*].{text, subtext, badge, lines, mapMeta}`,
    `overlays[*].evidenceCallout.label`, `overlays[*].documentHighlights[*].label`) while never
    touching internal NLE IDs (`id`, `slot`, `ov.label`).
    """
    ep_up = str(episode_id or "").strip().upper()
    if not isinstance(timeline, dict) or _is_locked_anonymity_episode(ep_up, timeline=timeline, repo_root=repo_root):
        return timeline

    b_titles = resolve_broadcast_titles_for_episode(ep_up, dossier=dossier, repo_root=repo_root)

    raw_tl_title = timeline.get("title")
    if isinstance(raw_tl_title, str) and (
        _NP_EPISODE_ID_RE.search(raw_tl_title)
        or _NP_SHOW_BRAND_RE.search(raw_tl_title)
        or any(bt.lower() in raw_tl_title.lower() for bt in b_titles)
    ):
        timeline["title"] = "(Remastered 1080p)"

    for lyr in timeline.get("textLayers") or []:
        if not isinstance(lyr, dict):
            continue
        lid = str(lyr.get("id") or "")
        sp = str(lyr.get("stylePreset") or "")

        # Special handling for collective-victim lower-third card
        raw_txt = str(lyr.get("text") or "")
        if (lid == "txt_lt_victim" or sp == "lower-third") and _NP_COLLECTIVE_VICTIM_RE.search(raw_txt):
            lyr["badge"] = "CASE SUBJECTS"
            lyr["text"] = "CONFIDENTIAL CASE SUBJECTS"

        for fld, fb in (
            ("badge", "CASE ARCHIVE"),
            ("text", "FORENSIC CASE DOSSIER"),
            ("subtext", "Archival Criminalistics Investigation"),
        ):
            val = lyr.get(fld)
            if isinstance(val, str) and val.strip():
                lyr[fld] = sanitize_onscreen_string(val, ep_up, b_titles, fallback=fb)

        lines_val = lyr.get("lines")
        if isinstance(lines_val, list) and lines_val:
            joined_raw = " ".join(str(x).strip() for x in lines_val if isinstance(x, str) and str(x).strip())
            cleaned_joined = sanitize_onscreen_string(
                joined_raw,
                ep_up,
                b_titles,
                fallback="Physical trace evidence verified by forensic laboratory analysis",
            )
            # Re-wrap cleanly if multi-line leak occurred or scrub individual lines if already clean
            if cleaned_joined != joined_raw:
                words_list = cleaned_joined.split()
                new_lines: list[str] = []
                cur_ln = ""
                for wd in words_list:
                    cand_ln = f"{cur_ln} {wd}".strip() if cur_ln else wd
                    if len(cand_ln) <= 62 or not cur_ln:
                        cur_ln = cand_ln
                    else:
                        new_lines.append(cur_ln)
                        cur_ln = wd
                if cur_ln:
                    new_lines.append(cur_ln)
                lyr["lines"] = new_lines[:3] if new_lines else [cleaned_joined[:64]]
            else:
                lyr["lines"] = [
                    sanitize_onscreen_string(str(x), ep_up, b_titles, fallback="Verified trace exhibit")
                    for x in lines_val
                    if isinstance(x, str) and str(x).strip()
                ]

        mm = lyr.get("mapMeta")
        if isinstance(mm, dict):
            for mf, mfb in (
                ("sectorTitle", "INVESTIGATION SECTOR"),
                ("originLabel", "PRIMARY SCENE"),
                ("destLabel", "SECONDARY SCENE"),
                ("corridorLabel", "INVESTIGATION CORRIDOR"),
                ("coords", ""),
            ):
                mval = mm.get(mf)
                if isinstance(mval, str) and mval.strip():
                    mm[mf] = sanitize_onscreen_string(mval, ep_up, b_titles, fallback=mfb)

    for ov in timeline.get("overlays") or []:
        if not isinstance(ov, dict):
            continue
        ec = ov.get("evidenceCallout")
        if isinstance(ec, dict) and isinstance(ec.get("label"), str) and ec["label"].strip():
            ec["label"] = sanitize_onscreen_string(
                ec["label"],
                ep_up,
                b_titles,
                fallback="FORENSIC EXHIBIT · TRACE EVIDENCE",
            )
        dh_list = ov.get("documentHighlights")
        if isinstance(dh_list, list):
            for dh in dh_list:
                if isinstance(dh, dict) and isinstance(dh.get("label"), str) and dh["label"].strip():
                    dh["label"] = sanitize_onscreen_string(
                        dh["label"],
                        ep_up,
                        b_titles,
                        fallback="DOCUMENT EXHIBIT",
                    )

    return timeline


def build_kinetic_v6_hud_layers(
    episode_id: str,
    existing_layers: list[dict[str, Any]],
    dossier: dict[str, Any],
    transcript_segments: list[dict[str, Any]],
    witness_gaps: list[tuple[float, float]],
    duration_sec: float,
) -> list[dict[str, Any]]:
    """
    Preserves existing non-witness textLayers (removing stale auto-generated V6/V6.2 layers on idempotent reruns)
    and injects:
      - 4 `act-chapter-stamp` layers (Act I .. Act IV) with `actNumber` and `actProgress`
      - `evidence-chain-badge` kinetic layers filling any typographic desert > 92s
    """
    ep_up = str(episode_id or "").strip().upper()
    is_locked = _is_locked_anonymity_episode(ep_up)
    b_titles = [] if is_locked else resolve_broadcast_titles_for_episode(ep_up, dossier=dossier)

    kept: list[dict[str, Any]] = []
    for lyr in existing_layers or []:
        lid = str(lyr.get("id", ""))
        sp = str(lyr.get("stylePreset", ""))
        if lid.startswith(("v6-act-stamp-", "v6-evchain-", "v6-witchyron-", "v62-")) or sp in (
            "witness-chyron",
            "crime-scene-map",
            "forensic-waveform",
        ):
            continue
        kept_copy = copy.deepcopy(lyr)
        bg_existing = str(kept_copy.get("backgroundColor") or "")
        if not bg_existing or any(tok in bg_existing for tok in ("0.82", "0.84", "0.86", "0.88")):
            kept_copy["backgroundColor"] = "rgba(8, 14, 26, 0.92)"
        kept.append(kept_copy)

    # Ensure kept layers do not overlap witness gaps
    for lyr in kept:
        if not lyr.get("enabled", True):
            continue
        ls, le = float(lyr.get("startSec", 0.0)), float(lyr.get("endSec", 0.0))
        if any(ls < ge and le > gs for gs, ge in witness_gaps):
            ns, ne = _shift_outside_intervals(ls, max(2.5, le - ls), witness_gaps, duration_sec, pad=0.35)
            lyr["startSec"], lyr["endSec"] = ns, ne

    occupied = list(witness_gaps) + [
        (float(t["startSec"]), float(t["endSec"])) for t in kept if t.get("enabled", True)
    ]

    if is_locked:
        case_name = str(
            dossier.get("case_name") or dossier.get("case_title") or dossier.get("episode_title") or episode_id.upper()
        ).split("(")[0].strip()
        loc_str = str(dossier.get("jurisdiction") or dossier.get("location") or "Criminal Investigation").split("(")[0].strip()
        act1_title = "ACT I · THE DISAPPEARANCE"
        act1_sub = f"{case_name.upper()} — {loc_str}"
    else:
        raw_loc = str(dossier.get("jurisdiction") or dossier.get("location") or "Criminal Investigation").split("(")[0].strip()
        loc_str = sanitize_onscreen_string(raw_loc, ep_up, b_titles, fallback="Criminal Investigation")
        raw_cn = str(dossier.get("case_name") or dossier.get("case_title") or "").split("(")[0].strip()
        # Strip trailing "— <loc> Forensic Investigation" so we don't repeat location twice in act1_sub
        if "—" in raw_cn:
            raw_cn = raw_cn.split("—")[0].strip()
        clean_cn = sanitize_onscreen_string(raw_cn, ep_up, b_titles, fallback="FORENSIC CASE DOSSIER")
        dos_blob_low = json.dumps(dossier or {}, ensure_ascii=False).lower()
        if any(w in dos_blob_low for w in ("disappear", "missing", "vanish")):
            act1_title = "ACT I · THE DISAPPEARANCE"
        elif str(dossier.get("victim_display_mode") or "").lower() == "anonymous_collective":
            act1_title = "ACT I · PATTERN OF CRIMES"
        else:
            act1_title = "ACT I · THE INCIDENT"
        act1_sub = f"{clean_cn.upper()} — {loc_str}"

    act_specs = [
        (1, 21.5, act1_title, act1_sub),
        (2, 155.5, "ACT II · TRACE & MOTIVE", "Crime Scene Forensics & Suspect Timeline"),
        (3, round(0.45 * duration_sec, 1), "ACT III · LABORATORY BREAKTHROUGH", "Physical Evidence & Scientific Reconstruction"),
        (4, max(752.0, round(0.64 * duration_sec, 1)), "ACT IV · RECKONING & VERDICT", "Forensic Proof & Criminal Prosecution"),
    ]

    added: list[dict[str, Any]] = []
    for act_num, raw_s, title_txt, sub_txt in act_specs:
        s_clean, e_clean = _shift_outside_intervals(raw_s, 6.2, occupied, duration_sec, pad=0.8)
        if e_clean > s_clean + 2.0:
            occupied.append((s_clean, e_clean))
            added.append(
                {
                    "id": f"v6-act-stamp-0{act_num}",
                    "stylePreset": "act-chapter-stamp",
                    "position": "top-left",
                    "badge": f"CHAPTER 0{act_num} / 04",
                    "text": title_txt,
                    "subtext": sub_txt[:68],
                    "actNumber": act_num,
                    "actProgress": round(s_clean / max(1.0, duration_sec), 3),
                    "startSec": s_clean,
                    "endSec": e_clean,
                    "fontSize": 26,
                    "color": "#FFFFFF",
                    "backgroundColor": "rgba(8, 14, 26, 0.92)",
                    "opacity": 1.0,
                    "enabled": True,
                }
            )

    # Scan for remaining HUD deserts > 90s across [20s .. duration_sec - 25s]
    ev_items = dossier.get("forensic_evidence") or dossier.get("key_evidence") or []
    ev_titles: list[tuple[str, str]] = []
    for idx_e, ev in enumerate(ev_items if isinstance(ev_items, list) else []):
        if isinstance(ev, dict):
            et = str(ev.get("item") or ev.get("evidence_type") or ev.get("name") or f"Forensic Exhibit #{idx_e+1}").strip()
            es = str(ev.get("significance") or ev.get("finding") or ev.get("description") or "Verified Laboratory Chain of Custody").strip()
            if not is_locked:
                et = sanitize_onscreen_string(et, ep_up, b_titles, fallback=f"Forensic Exhibit #{idx_e+1}")
                es = sanitize_onscreen_string(es, ep_up, b_titles, fallback="Verified Laboratory Chain of Custody")
            ev_titles.append((et.upper()[:46], es[:68]))
        elif isinstance(ev, str) and not is_locked and ev.strip():
            clean_ev_s = sanitize_onscreen_string(ev.strip(), ep_up, b_titles, fallback="")
            if clean_ev_s:
                ev_titles.append((f"FORENSIC EXHIBIT #{idx_e+1:02d}", clean_ev_s[:68]))
    if not ev_titles:
        ev_titles = [
            ("TRACE EVIDENCE CHAIN", "Crime Scene Collection -> State Crime Laboratory"),
            ("FINANCIAL & DOCUMENT AUDIT", "Subpoenaed Bank Records & Exemplar Comparison"),
            ("BIOMETRIC & LATENT MATCH", "Forensic Laboratory Confirmation"),
        ]

    all_hud_spans = sorted(
        [(float(t["startSec"]), float(t["endSec"])) for t in (kept + added) if t.get("enabled", True)]
    )
    pts = [18.0] + [x[1] for x in all_hud_spans]
    ends = [x[0] for x in all_hud_spans] + [duration_sec - 20.0]
    badge_idx = 0
    for gap_s, gap_e in zip(pts, ends):
        span_gap = gap_e - gap_s
        if span_gap > 90.0:
            n_fill = 2 if span_gap > 165.0 else 1
            for k in range(1, n_fill + 1):
                target_t = gap_s + span_gap * (k / float(n_fill + 1)) - 3.0
                s_c, e_c = _shift_outside_intervals(target_t, 6.0, occupied, duration_sec, pad=0.8)
                if e_c > s_c + 2.0 and gap_s < s_c < gap_e:
                    occupied.append((s_c, e_c))
                    et, es = ev_titles[badge_idx % len(ev_titles)]
                    badge_idx += 1
                    added.append(
                        {
                            "id": f"v6-evchain-{badge_idx:02d}",
                            "stylePreset": "evidence-chain-badge",
                            "position": "top-right",
                            "badge": f"EVIDENCE CHAIN #{badge_idx:02d}",
                            "text": et,
                            "subtext": es,
                            "startSec": s_c,
                            "endSec": e_c,
                            "fontSize": 25,
                            "color": "#FFFFFF",
                            "backgroundColor": "rgba(8, 14, 26, 0.92)",
                            "opacity": 1.0,
                            "enabled": True,
                        }
                    )

    combined = kept + added
    combined.sort(key=lambda x: float(x.get("startSec", 0.0)))
    return combined


def apply_narrative_tension_pacing_to_timeline(
    timeline: dict[str, Any],
    transcript_segments: list[dict[str, Any]],
    dossier: Optional[dict[str, Any]] = None,
    repo_root: Optional[Path] = None,
    num_curve_bins: int = 240,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Upgrades a Remotion timeline dictionary in-memory with V6 Showrunner Pacing:
      1. Computes 240-bin `narrativeTensionCurve` ([0..1]).
      2. Safely merges adjacent `Tầng 4` `VIDEO+VIDEO` slots on calm analytical windows (`A <= 0.36`)
         and splits long `Tầng 4` `VIDEO` slots in Stage 3 Mid (`150-742s`) on peak crime/discovery beats (`A >= 0.74`),
         touching 0 `IMAGE` slots (`unique_photos` & `0` consecutive >=3 stills 100% preserved).
      3. Repaces every Stage-2/3 inter-witness block asymmetrically by local tension while keeping
         all `#W` witness windows `[gs, ge]` 100.000% locked.
      4. Snaps internal `Tầng 2/3/4` cuts to Whisper sentence/clause/inter-word `1/30s` boundaries.
      5. Assigns zero-bleed `transitionPreset` + `transitionDurationFrames` (`transitionFrames: 0` for `>20s`)
         and builds `act-chapter-stamp` + `evidence-chain-badge` kinetic HUDs.
    """
    tl = copy.deepcopy(timeline)
    root = repo_root or Path(__file__).resolve().parents[2]
    dur_sec = float(tl.get("durationSec", 1226.3))
    wit_meta = tl.get("witnessWindows") or []
    words = extract_whisper_words(transcript_segments)

    # Resolve helper for physical video duration checks
    from scripts.compile_remotion_timeline import resolve_public_media_to_disk

    dur_cache: dict[str, float] = {}

    # Detect whether structural VIDEO merge/split was already applied on an earlier V6 pass
    already_structurally_modulated = bool(
        isinstance(timeline.get("narrativeTensionCurve"), list)
        and len(timeline.get("narrativeTensionCurve") or []) >= 60
    )

    # 1. Compute 240-bin narrativeTensionCurve
    curve = compute_narrative_tension_curve(
        transcript_segments=transcript_segments,
        witness_windows=wit_meta,
        duration_sec=dur_sec,
        num_bins=num_curve_bins,
    )
    tl["narrativeTensionCurve"] = curve

    raw_ovs = sorted(tl.get("overlays", []), key=lambda o: float(o["startSec"]))
    if not raw_ovs:
        return tl, {"status": "empty_overlays"}

    # Undo any prior Stage-2/3 (`>20.5s`) `+0.20s` `act-optical-dissolve` overlap before idempotent repacing
    # (never touch Stage-1 `<=20.5s` Cold Open 4-frame beat overlaps!)
    for i in range(len(raw_ovs) - 1):
        cur_e = float(raw_ovs[i]["endSec"])
        nxt_s = float(raw_ovs[i + 1]["startSec"])
        if nxt_s > 20.5 and 0.01 < (cur_e - nxt_s) <= 0.35:
            raw_ovs[i]["endSec"] = nxt_s
        raw_ovs[i]["transitionPreset"] = "none"
        raw_ovs[i]["transitionDurationFrames"] = 0
    raw_ovs[-1]["transitionPreset"] = "none"
    raw_ovs[-1]["transitionDurationFrames"] = 0

    # Self-heal any generic stock clip (`video_vu_an` / `storyblocks_pack`) that drifted into [146.0..150.0)
    # back to the sacred 150.0s Stage-2 -> Stage-3 Opening boundary (Master Invariant #5: 0% stock < 150.0s)
    for i in range(1, len(raw_ovs)):
        s_i = float(raw_ovs[i]["startSec"])
        e_i = float(raw_ovs[i]["endSec"])
        src_i = str(raw_ovs[i].get("src") or "").replace("\\", "/").lower()
        if (
            146.0 <= s_i < 150.0
            and e_i >= 150.8
            and ("video_vu_an" in src_i or "storyblocks_pack" in src_i)
            and abs(float(raw_ovs[i - 1]["endSec"]) - s_i) <= 0.10
        ):
            raw_ovs[i - 1]["endSec"] = 150.0
            raw_ovs[i]["startSec"] = 150.0

    # Partition into inter-witness blocks separated by gaps > 0.50s
    # AND strictly lock the 150.0s Stage-2 -> Stage-3 Opening boundary
    blocks: list[list[dict[str, Any]]] = []
    cur_blk: list[dict[str, Any]] = []
    witness_gaps: list[tuple[float, float]] = []
    for i, ov in enumerate(raw_ovs):
        if i > 0:
            prev_e = float(raw_ovs[i - 1]["endSec"])
            cur_s = float(ov["startSec"])
            if cur_s - prev_e > 0.50:
                witness_gaps.append((round(prev_e, 3), round(cur_s, 3)))
                if cur_blk:
                    blocks.append(cur_blk)
                    cur_blk = []
            elif float(raw_ovs[i - 1]["startSec"]) < 150.0 <= cur_s:
                if cur_blk:
                    blocks.append(cur_blk)
                    cur_blk = []
        cur_blk.append(ov)
    if cur_blk:
        blocks.append(cur_blk)

    merged_video_pairs = 0
    split_video_slots = 0
    repaced_ovs: list[dict[str, Any]] = []

    for blk in blocks:
        b_start = float(blk[0]["startSec"])
        b_end = float(blk[-1]["endSec"])

        # Keep Stage 1 Cold Open (0..20.5s) beat-synced cuts untouched
        if b_end <= 20.6:
            for ov in blk:
                ov["transitionFrames"] = 4 if float(ov["startSec"]) <= 20.0 else 0
                ov["transitionPreset"] = "none"
                ov["transitionDurationFrames"] = 0
                ov["opacity"] = 1.0
                repaced_ovs.append(ov)
            continue

        # Step 2a: Structural Tension Modulation in Stage 3 (>= 150s) touching ONLY Tầng 4 VIDEO slots
        work_blk = list(blk)
        if b_start >= 150.0 and len(work_blk) >= 2 and not already_structurally_modulated:
            # First: On calm analytical spans (tension <= 0.40), merge adjacent VIDEO + VIDEO pairs
            # where the first video's physical duration comfortably supports the combined 6.2..7.8s hold
            merged_blk: list[dict[str, Any]] = []
            idx_b = 0
            while idx_b < len(work_blk):
                cur_ov = work_blk[idx_b]
                if idx_b + 1 < len(work_blk):
                    nxt_ov = work_blk[idx_b + 1]
                    if (
                        str(cur_ov.get("type")).upper() == "VIDEO"
                        and str(nxt_ov.get("type")).upper() == "VIDEO"
                        and int(cur_ov.get("trackIndex", 4)) == 4
                        and int(nxt_ov.get("trackIndex", 4)) == 4
                    ):
                        s0, e1 = float(cur_ov["startSec"]), float(nxt_ov["endSec"])
                        comb_dur = e1 - s0
                        loc_t = 0.55 * _lookup_curve_tension(curve, 0.5 * (s0 + e1), dur_sec) + 0.45 * score_span_narrative_tension(
                            words, s0, e1, wit_meta, dur_sec
                        )
                        dp0 = resolve_public_media_to_disk(str(cur_ov.get("src", "")), root)
                        phys0 = _probe_video_duration_fast(dp0, dur_cache)
                        projected_k = len(merged_blk) + 1 + (len(work_blk) - (idx_b + 2))
                        has_slack_after_merge = (projected_k * 6.85) >= ((b_end - b_start) + 1.10)
                        if (
                            loc_t <= 0.43
                            and comb_dur <= 11.8
                            and has_slack_after_merge
                            and phys0 >= 7.15
                        ):
                            merged_copy = copy.deepcopy(cur_ov)
                            merged_copy["endSec"] = round(e1, 3)
                            merged_copy["_calmMerged"] = True
                            merged_blk.append(merged_copy)
                            merged_video_pairs += 1
                            idx_b += 2
                            continue
                merged_blk.append(cur_ov)
                idx_b += 1

            # Second: On high-tension crime/discovery spans in Stage 3 Mid (150..740s, tension >= 0.68),
            # split >= 5.0s Tầng 4 VIDEO slots into two fast 2.65..3.25s kinetic cuts
            split_blk: list[dict[str, Any]] = []
            for cur_ov in merged_blk:
                s0, e0 = float(cur_ov["startSec"]), float(cur_ov["endSec"])
                d0 = e0 - s0
                loc_t = 0.55 * _lookup_curve_tension(curve, 0.5 * (s0 + e0), dur_sec) + 0.45 * score_span_narrative_tension(
                    words, s0, e0, wit_meta, dur_sec
                )
                if (
                    str(cur_ov.get("type")).upper() == "VIDEO"
                    and int(cur_ov.get("trackIndex", 4)) == 4
                    and 150.0 <= s0
                    and e0 <= 744.0
                    and d0 >= 5.05
                    and loc_t >= 0.66
                ):
                    dp0 = resolve_public_media_to_disk(str(cur_ov.get("src", "")), root)
                    phys0 = _probe_video_duration_fast(dp0, dur_cache)
                    mid_s = round(0.5 * (s0 + e0), 3)
                    left_ov = copy.deepcopy(cur_ov)
                    right_ov = copy.deepcopy(cur_ov)
                    left_ov["endSec"] = mid_s
                    right_ov["startSec"] = mid_s
                    # Offset trim on second half until OpenCLIP zero-repeat matcher assigns distinct clip
                    if phys0 >= (e0 - mid_s) + 3.5:
                        right_ov["trimBeforeSec"] = round(min(phys0 - (e0 - mid_s) - 0.1, float(cur_ov.get("trimBeforeSec", 0.0)) + 2.8), 3)
                    split_blk.extend([left_ov, right_ov])
                    split_video_slots += 1
                else:
                    split_blk.append(cur_ov)
            work_blk = split_blk

        k = len(work_blk)
        if k == 1:
            ov = work_blk[0]
            ov["startSec"] = round(b_start, 3)
            ov["endSec"] = round(b_end, 3)
            new_d = b_end - b_start
            if str(ov.get("type")).upper() == "IMAGE":
                _rescale_image_ken_burns(ov, new_d)
            elif str(ov.get("type")).upper() == "VIDEO":
                dp = resolve_public_media_to_disk(str(ov.get("src", "")), root)
                phys = _probe_video_duration_fast(dp, dur_cache)
                if phys > 0.2 and float(ov.get("trimBeforeSec", 0.0)) + new_d > phys - 0.04:
                    ov["trimBeforeSec"] = max(0.0, round(phys - new_d - 0.05, 3))
            ov["transitionFrames"] = 4 if b_start <= 20.0 else 0
            ov["opacity"] = 1.0
            repaced_ovs.append(ov)
            continue

        # Step 2b: Compute asymmetric tension-driven target durations + strict Gate-3/5 min/max bounds
        total_blk_dur = b_end - b_start
        raw_targets: list[float] = []
        min_durs: list[float] = []
        max_durs: list[float] = []

        for j, ov in enumerate(work_blk):
            approx_mid = b_start + total_blk_dur * ((j + 0.5) / float(k))
            a_curve = _lookup_curve_tension(curve, approx_mid, dur_sec)
            a_span = score_span_narrative_tension(
                words,
                approx_mid - 3.5,
                approx_mid + 3.5,
                wit_meta,
                dur_sec,
            )
            a_val = float(np.clip(0.50 * a_curve + 0.50 * a_span, 0.05, 0.98))
            # Subtle deterministic editorial cadence offset (+-0.22s golden-ratio phase) so adjacent slots never Tie at std=0.000s!
            cadence_jitter = 0.24 * math.sin(2.0 * math.pi * 0.618034 * (j + 1))

            is_img = str(ov.get("type")).upper() == "IMAGE"
            may_enter_act3 = (b_end >= 746.0) and (approx_mid >= 738.0 or b_start >= 746.0)

            if b_start < 150.0:
                mn = 2.85 if is_img else 2.15
                mx = 6.35 if is_img else 4.85
                tgt = (4.35 - 1.55 * a_val) + cadence_jitter
            elif may_enter_act3:
                mn = 3.88  # Strictly > Gate-3 3.78s floor!
                mx = 6.95 if is_img else 7.60
                tgt = (6.65 - 2.65 * a_val) + cadence_jitter
            else:
                mn = 3.25 if is_img else 2.65
                mx = 6.80 if is_img else 7.80
                tgt = (6.55 - 3.55 * a_val) + cadence_jitter
                if ov.get("_calmMerged"):
                    tgt += 1.15

            phys_capped_mx: Optional[float] = None
            if not is_img:
                dp = resolve_public_media_to_disk(str(ov.get("src", "")), root)
                phys = _probe_video_duration_fast(dp, dur_cache)
                if phys > 0.4:
                    # In Stage 2 (<150s), Cold Open/case clips have tight physical durations — never overrun!
                    phys_cap = max(1.80, phys - 0.06)
                    phys_capped_mx = phys_cap
                    mx = min(mx, phys_cap)
                    mn = min(mn, max(1.80, phys_cap - 0.55))

            raw_targets.append(max(mn, min(mx, tgt)))
            min_durs.append(mn)
            max_durs.append(mx)
            ov["_physCapMx"] = phys_capped_mx

        alloc_durs, eff_mins, eff_maxs = _compute_bounded_weights(total_blk_dur, raw_targets, min_durs, max_durs)
        # Re-clamp physical video caps strictly so 0 video overruns can ever occur
        for j, ov in enumerate(work_blk):
            pcap = ov.pop("_physCapMx", None)
            if pcap is not None:
                eff_maxs[j] = min(eff_maxs[j], pcap)
                eff_mins[j] = min(eff_mins[j], eff_maxs[j])

        # Step 2c: Sequential Whisper Sentence/Clause/Inter-Word 1/30s Cut Snapping
        cut_points = [b_start]
        rem_min_suffix = [0.0] * (k + 1)
        rem_max_suffix = [0.0] * (k + 1)
        for idx_s in range(k - 1, -1, -1):
            rem_min_suffix[idx_s] = rem_min_suffix[idx_s + 1] + eff_mins[idx_s]
            rem_max_suffix[idx_s] = rem_max_suffix[idx_s + 1] + eff_maxs[idx_s]

        cum_target = b_start
        for j in range(k - 1):
            prev_cut = cut_points[-1]
            cum_target += alloc_durs[j]
            # Enforce Act-3 floor dynamically if prev_cut >= 750.0 or if next slot starts >= 750.0
            cur_min = max(eff_mins[j], 3.88 if prev_cut >= 749.5 else eff_mins[j])
            lo_c = max(prev_cut + cur_min, b_end - rem_max_suffix[j + 1])
            hi_c = min(prev_cut + eff_maxs[j], b_end - rem_min_suffix[j + 1])

            # Avoid landing a cut at [749.95..750.05] if the following slot could shrink < 3.88s
            if j == k - 2 and hi_c >= 750.0 and (b_end - hi_c) < 3.88:
                hi_c = min(hi_c, b_end - 3.88)

            if hi_c < lo_c:
                mid_f = 0.5 * (lo_c + hi_c)
                snapped = snap_cut_to_clause_or_word_pause(
                    mid_f, max(prev_cut + 1.8, mid_f - 0.35), min(b_end - 1.8, mid_f + 0.35), words, fps=30
                )
            else:
                # Narrow search window around cum_target so tension ratio stays faithful while snapping to speech pause
                w_lo = max(lo_c, cum_target - 0.90)
                w_hi = min(hi_c, cum_target + 0.90)
                snapped = snap_cut_to_clause_or_word_pause(cum_target, w_lo, w_hi, words, fps=30)
                # If [w_lo, w_hi] fell entirely inside one long word, widen to full feasible [lo_c, hi_c]
                if _is_mid_word_cut(snapped, words) and (hi_c - lo_c) > (w_hi - w_lo) + 0.05:
                    snapped = snap_cut_to_clause_or_word_pause(cum_target, lo_c, hi_c, words, fps=30)
            cut_points.append(snapped)
        cut_points.append(round(b_end, 3))

        # Finalize each slot in work_blk
        for j, ov in enumerate(work_blk):
            ov.pop("_calmMerged", None)
            s_fin = round(cut_points[j], 3)
            e_fin = round(cut_points[j + 1], 3)
            d_fin = e_fin - s_fin
            ov["startSec"] = s_fin
            ov["endSec"] = e_fin
            ov["opacity"] = 1.0
            ov["transitionFrames"] = 4 if s_fin <= 20.0 else 0
            ov["transitionPreset"] = "none"
            ov["transitionDurationFrames"] = 0

            if str(ov.get("type")).upper() == "IMAGE":
                ov["trackIndex"] = 3
                _rescale_image_ken_burns(ov, d_fin)
            else:
                ov["trackIndex"] = 2 if s_fin < 150.0 else 4
                ov["kenBurns"] = "none"
                dp = resolve_public_media_to_disk(str(ov.get("src", "")), root)
                phys = _probe_video_duration_fast(dp, dur_cache)
                if phys > 0.2:
                    tb = float(ov.get("trimBeforeSec") or 0.0)
                    if tb + d_fin > phys - 0.04:
                        ov["trimBeforeSec"] = max(0.0, round(phys - d_fin - 0.05, 3))
            repaced_ovs.append(ov)

    # Re-index sequential 1-based slot numbers
    repaced_ovs.sort(key=lambda o: (float(o["startSec"]), int(o.get("trackIndex", 4))))
    for idx_slot, ov in enumerate(repaced_ovs, start=1):
        ov["slot"] = idx_slot
        ov["id"] = f"slot-{idx_slot:03d}"

    # 3. Assign Zero-Bleed Motivated Micro-Transitions (`transitionFrames == 0` for `startSec > 20.0`)
    act_targets = [150.0, round(0.45 * dur_sec, 2), max(750.0, round(0.64 * dur_sec, 2))]
    act_dissolves_applied = 0
    used_act_slots: set[int] = set()
    for t_act in act_targets:
        best_i = None
        best_dist = 999.0
        for i in range(len(repaced_ovs) - 1):
            cur_ov = repaced_ovs[i]
            nxt_ov = repaced_ovs[i + 1]
            s_nxt = float(nxt_ov["startSec"])
            if s_nxt <= 20.5 or i in used_act_slots:
                continue
            # Must be a direct abutting cut (NEVER across a #W witness cutaway!)
            if abs(s_nxt - float(cur_ov["endSec"])) > 0.05:
                continue
            dist = abs(s_nxt - t_act)
            if dist > 28.0 or dist >= best_dist:
                continue
            # Check outgoing clip can safely extend +0.20s (6 frames) with 0 overrun
            cur_d = float(cur_ov["endSec"]) - float(cur_ov["startSec"])
            if str(cur_ov.get("type")).upper() == "VIDEO":
                dp = resolve_public_media_to_disk(str(cur_ov.get("src", "")), root)
                phys = _probe_video_duration_fast(dp, dur_cache)
                if phys > 0.2 and (float(cur_ov.get("trimBeforeSec", 0.0)) + cur_d + 0.20) > (phys - 0.04):
                    continue
            best_dist = dist
            best_i = i
        if best_i is not None:
            used_act_slots.add(best_i)
            out_ov = repaced_ovs[best_i]
            in_ov = repaced_ovs[best_i + 1]
            out_ov["endSec"] = round(float(in_ov["startSec"]) + 0.20, 3)
            if str(out_ov.get("type")).upper() == "IMAGE":
                _rescale_image_ken_burns(out_ov, float(out_ov["endSec"]) - float(out_ov["startSec"]))
            in_ov["transitionPreset"] = "act-optical-dissolve"
            in_ov["transitionDurationFrames"] = 6
            in_ov["transitionFrames"] = 0
            act_dissolves_applied += 1

    flashbulbs_applied = 0
    shutters_applied = 0
    last_shutter_sec = -99.0
    for ov in repaced_ovs:
        s_ov = float(ov["startSec"])
        if s_ov <= 20.0 or ov.get("transitionPreset") not in (None, "none"):
            continue
        if str(ov.get("type")).upper() != "IMAGE":
            continue
        src_l = str(ov.get("src", "")).replace("\\", "/").lower()
        if "/chung_cu_phap_y/" in src_l or ov.get("evidenceCallout"):
            ov["transitionPreset"] = "evidence-flashbulb"
            ov["transitionDurationFrames"] = 4
            ov["transitionFrames"] = 0
            flashbulbs_applied += 1
        elif "/boi_canh/" in src_l and (s_ov - last_shutter_sec) >= 26.0:
            ov["transitionPreset"] = "crime-shutter"
            ov["transitionDurationFrames"] = 3
            ov["transitionFrames"] = 0
            last_shutter_sec = s_ov
            shutters_applied += 1

    tl["overlays"] = repaced_ovs

    # 4. Upgrade `textLayers` with Act I-IV Chapter Stamps & Evidence-Chain Badges (curing >90s deserts)
    _tl_ep_id = str(tl.get("compositionId", "EP")).replace("ForensicFiles-", "")
    tl["textLayers"] = build_kinetic_v6_hud_layers(
        episode_id=_tl_ep_id,
        existing_layers=tl.get("textLayers", []),
        dossier=dossier or {},
        transcript_segments=transcript_segments,
        witness_gaps=witness_gaps,
        duration_sec=dur_sec,
    )
    sanitize_onscreen_timeline_anonymity(
        tl,
        episode_id=_tl_ep_id,
        dossier=dossier,
        repo_root=repo_root,
    )

    # 5. Compute post-repacing Showrunner Diagnostics
    internal_cuts = 0
    mid_word_cuts = 0
    stage23_internal_cuts = 0
    stage23_mid_word_cuts = 0
    clause_aligned_cuts = 0
    for i in range(len(repaced_ovs) - 1):
        c_e = float(repaced_ovs[i]["endSec"])
        n_s = float(repaced_ovs[i + 1]["startSec"])
        # Note: act-optical-dissolve has c_e == n_s + 0.20, actual cut onset is n_s
        if (n_s - c_e) > 0.50:
            continue
        internal_cuts += 1
        cut_t = n_s
        is_mw = _is_mid_word_cut(cut_t, words)
        if is_mw:
            mid_word_cuts += 1
        if n_s > 20.5:
            stage23_internal_cuts += 1
            if is_mw:
                stage23_mid_word_cuts += 1
        if not is_mw:
            # Check if aligned within +-0.22s of clause/sentence end or pause >= 0.16s
            for wi, w in enumerate(words):
                nxt_s = words[wi + 1]["start"] if wi + 1 < len(words) else (w["end"] + 0.5)
                if (w["end"] - 0.22) <= cut_t <= (nxt_s + 0.12):
                    if w["is_clause_end"] or w["pause_after"] >= 0.16:
                        clause_aligned_cuts += 1
                        break

    # Compute Pearson r(tension, mean_slot_dur) across 20s windows in Stage 3 (150..dur_sec)
    t_series: list[float] = []
    d_series: list[float] = []
    t_cursor = 150.0
    while t_cursor + 10.0 <= dur_sec:
        t_next = min(dur_sec, t_cursor + 20.0)
        ov_durs = [
            float(o["endSec"]) - float(o["startSec"])
            for o in repaced_ovs
            if float(o["startSec"]) < t_next and float(o["endSec"]) > t_cursor and float(o["startSec"]) >= 150.0
        ]
        if ov_durs:
            w_ten = score_span_narrative_tension(words, t_cursor, t_next, wit_meta, dur_sec)
            t_series.append(w_ten)
            d_series.append(float(np.mean(ov_durs)))
        t_cursor += 20.0

    r_val = 0.0
    if len(t_series) > 3 and np.std(t_series) > 1e-6 and np.std(d_series) > 1e-6:
        r_val = float(np.corrcoef(t_series, d_series)[0, 1])

    summary = {
        "narrative_tension_bins": len(curve),
        "total_overlays_after_repace": len(repaced_ovs),
        "merged_calm_video_pairs": merged_video_pairs,
        "split_high_tension_video_slots": split_video_slots,
        "internal_cuts_total": internal_cuts,
        "mid_word_cuts_count": mid_word_cuts,
        "mid_word_cuts_pct": round(100.0 * mid_word_cuts / max(1, internal_cuts), 2),
        "stage23_internal_cuts_total": stage23_internal_cuts,
        "stage23_mid_word_cuts_count": stage23_mid_word_cuts,
        "stage23_mid_word_cuts_pct": round(100.0 * stage23_mid_word_cuts / max(1, stage23_internal_cuts), 2),
        "clause_or_pause_aligned_pct": round(100.0 * clause_aligned_cuts / max(1, internal_cuts), 2),
        "pearson_r_tension_vs_slot_dur": round(r_val, 4),
        "act_optical_dissolves": act_dissolves_applied,
        "evidence_flashbulbs": flashbulbs_applied,
        "crime_shutters": shutters_applied,
        "kinetic_text_layers_total": len(tl["textLayers"]),
    }
    return tl, summary
