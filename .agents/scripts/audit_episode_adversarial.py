#!/usr/bin/env python3
"""
CLI Tool for `scripts/audit_episode_adversarial.py` & `.agents/skills/forensic-adversarial-auditor`:
Executes the 8-Gate Adversarial Quality Audit (Subagent 5 — Supreme Gatekeeper)
with Strict Binary Veto Authority, writes `quality_audit_report.json` + `.sha256`,
`extended_8gate_audit_report.json`, and `remediation_tickets.json`.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import importlib.util
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Tuple


def _discover_workspace_root() -> str:
    here = os.path.abspath(os.path.dirname(__file__))
    cur = here
    for _ in range(8):
        if os.path.isdir(os.path.join(cur, "Remotion_Studio")) and os.path.isdir(
            os.path.join(cur, "Forensic_Files_iOS27_App")
        ):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.abspath(os.path.join(here, ".."))


WORKSPACE_ROOT = _discover_workspace_root()
APP_ROOT = os.path.join(WORKSPACE_ROOT, "Forensic_Files_iOS27_App")
if APP_ROOT in sys.path:
    sys.path.remove(APP_ROOT)
sys.path.insert(0, APP_ROOT)
_existing_core = sys.modules.get("core")
if _existing_core is not None and hasattr(_existing_core, "__path__"):
    _app_core = os.path.join(APP_ROOT, "core")
    if _app_core not in _existing_core.__path__:
        _existing_core.__path__.insert(0, _app_core)

from pathlib import Path  # noqa: E402
from core.adapters.episode_path_resolver import EpisodePathResolver  # noqa: E402
from core.adapters.portrait_identity_verifier import PortraitIdentityVerifier  # noqa: E402
from core.services.adversarial_audit_service import AdversarialAuditService  # noqa: E402
from core.services.capcut_composition_service import resolve_episode_draft_names  # noqa: E402
from core.services.schemas import normalize_episode_id, utc_now_iso  # noqa: E402

FOLDER_QUOTAS: Dict[str, Tuple[str, int]] = {
    "nan_nhan": ("*.jpg", 2),
    "hung_thu": ("*.jpg", 2),
    "boi_canh": ("*.jpg", 6),
    "chung_cu_phap_y": ("*.jpg", 8),
    "nhan_chung_dieu_tra": ("*.jpg", 6),
    "cold_open": ("*.mp4", 18),
    "ho_so_tai_lieu": ("*.json", 2),
    "thanh_pham_kiem_dinh": ("*.*", 1),
}

_ROOT_RENDER_MOD: Optional[Any] = None
_ROOT_V62_MOD: Optional[Any] = None


def _load_root_render_remotion_module() -> Any:
    """Loads `<WORKSPACE_ROOT>/scripts/render_remotion_episode.py` safely across Dual-core/scripts namespaces."""
    global _ROOT_RENDER_MOD
    if _ROOT_RENDER_MOD is not None:
        return _ROOT_RENDER_MOD
    mod_path = os.path.join(WORKSPACE_ROOT, "scripts", "render_remotion_episode.py")
    spec = importlib.util.spec_from_file_location("_root_render_remotion_episode", mod_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load {mod_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["_root_render_remotion_episode"] = mod
    spec.loader.exec_module(mod)
    _ROOT_RENDER_MOD = mod
    return mod


def _load_root_v62_module() -> Optional[Any]:
    """Loads `<WORKSPACE_ROOT>/core/services/forensic_visual_highlights_v62.py` safely across Dual-core namespaces."""
    global _ROOT_V62_MOD
    if _ROOT_V62_MOD is not None:
        return _ROOT_V62_MOD
    mod_path = os.path.join(WORKSPACE_ROOT, "core", "services", "forensic_visual_highlights_v62.py")
    if not os.path.isfile(mod_path):
        return None
    try:
        spec = importlib.util.spec_from_file_location("_root_forensic_visual_highlights_v62_adv", mod_path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        sys.modules["_root_forensic_visual_highlights_v62_adv"] = mod
        spec.loader.exec_module(mod)
        _ROOT_V62_MOD = mod
        return mod
    except Exception:
        return None


def audit_remotion_v62_highlights(
    episode_id: str,
    audit_dir: str,
    active_engine: str,
    remotion_timeline: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Audits V6.2 visual highlight invariants on Remotion timelines while keeping frozen V5 `S14E05` 100% compatible:
      - `documentHighlights`: `[0..1]` finite bounds, `0` portrait/VIDEO hits, `parallaxIntensity <= 0.14`
      - `textLayers` (`v62-*` & HUDs): `0` `#W` witness-gap overlaps on non-`witness-chyron`, `0` same-corner collisions
      - `forensic-waveform`: `len >= 16`, finite `[0..1]`, non-synthetic when `audio_mastered_isolated_vocals.wav` exists
    """
    norm_up = normalize_episode_id(episode_id).upper()
    if active_engine != "remotion" or not isinstance(remotion_timeline, dict):
        return {"status": "NOT_APPLICABLE", "passed": True, "violations": []}

    _ntc_v6 = remotion_timeline.get("narrativeTensionCurve")
    is_legacy_s14e05 = (norm_up == "S14E05") and not (isinstance(_ntc_v6, list) and len(_ntc_v6) >= 8)
    violations: List[str] = []
    overlays = remotion_timeline.get("overlays") or []

    for ov in overlays:
        if not isinstance(ov, dict) or ov.get("enabled", True) is False:
            continue
        dh = ov.get("documentHighlights")
        if not dh:
            continue
        s_lbl = f"slot#{ov.get('slot', '?')}"
        ov_type = str(ov.get("type") or "").upper()
        src_low = str(ov.get("src") or "").replace("\\", "/").lower()
        if ov_type != "IMAGE":
            violations.append(f"{s_lbl}:documentHighlights_on_{ov_type}")
        if any(tok in src_low for tok in ("/nan_nhan/", "/hung_thu/", "portrait", "mugshot", "headshot", "victim_", "suspect_")):
            violations.append(f"{s_lbl}:portrait_documentHighlights_forbidden")
        p_int = float(ov.get("parallaxIntensity") if ov.get("parallaxIntensity") is not None else 0.32)
        if p_int > 0.14:
            violations.append(f"{s_lbl}:parallaxIntensity={p_int:.2f}>0.14_with_documentHighlights")
        if not isinstance(dh, list):
            violations.append(f"{s_lbl}:documentHighlights_not_list")
            continue
        for bi, box in enumerate(dh):
            if not isinstance(box, dict):
                violations.append(f"{s_lbl}[{bi}]:box_not_dict")
                continue
            try:
                bx, by = float(box.get("x", -1.0)), float(box.get("y", -1.0))
                bw, bh = float(box.get("w", -1.0)), float(box.get("h", -1.0))
                if (
                    not (0.0 <= bx <= 1.0 and 0.0 <= by <= 1.0 and 0.0 < bw <= 1.0 and 0.0 < bh <= 1.0)
                    or (bx + bw) > 1.001
                    or (by + bh) > 1.001
                ):
                    violations.append(f"{s_lbl}[{bi}]:bounds_out_of_0_1")
            except Exception:
                violations.append(f"{s_lbl}[{bi}]:non_numeric_box")

    if not is_legacy_s14e05:
        v62_mod = _load_root_v62_module()
        if v62_mod is not None and hasattr(v62_mod, "compute_merged_witness_gaps"):
            wit_gaps = v62_mod.compute_merged_witness_gaps(
                overlays,
                witness_windows=remotion_timeline.get("witnessWindows"),
                duration_sec=float(remotion_timeline.get("durationSec") or 0.0),
                min_gap_sec=0.50,
            )
        else:
            wit_gaps = []

        disabled_ids = {
            str(o.get("targetId") or "")
            for o in (remotion_timeline.get("overrides") or [])
            if isinstance(o, dict) and str(o.get("targetType") or "") == "text" and o.get("enabled") is False
        }
        active_tls = [
            t
            for t in (remotion_timeline.get("textLayers") or [])
            if isinstance(t, dict)
            and t.get("enabled", True) is not False
            and str(t.get("id") or "") not in disabled_ids
            and float(t.get("endSec", 0.0)) > float(t.get("startSec", 0.0))
        ]
        wav_fp = os.path.join(audit_dir, "audio_mastered_isolated_vocals.wav")
        has_wav = os.path.isfile(wav_fp)

        for idx_t, lyr in enumerate(active_tls):
            lid = str(lyr.get("id") or f"txt#{idx_t}")
            sp = str(lyr.get("stylePreset") or "")
            pos = str(lyr.get("position") or "bottom-left")
            ts, te = float(lyr.get("startSec", 0.0)), float(lyr.get("endSec", 0.0))
            if sp != "witness-chyron":
                for gs, ge in wit_gaps:
                    if ts < ge - 0.02 and te > gs + 0.02:
                        violations.append(f"{lid}:overlaps_witness_gap({gs:.2f}-{ge:.2f}s)")
                        break
            for other in active_tls[idx_t + 1 :]:
                if str(other.get("position") or "bottom-left") != pos:
                    continue
                os_t, oe_t = float(other.get("startSec", 0.0)), float(other.get("endSec", 0.0))
                if min(te, oe_t) - max(ts, os_t) > 0.05:
                    violations.append(f"{lid}<->{other.get('id')}:same_corner_collision({pos})")
            if sp == "forensic-waveform":
                wb = lyr.get("waveformBins")
                if not isinstance(wb, list) or len(wb) < 16:
                    violations.append(f"{lid}:waveformBins_len<16")
                else:
                    try:
                        wb_f = [float(x) for x in wb]
                        if any((not math.isfinite(x)) or x < 0.0 or x > 1.001 for x in wb_f):
                            violations.append(f"{lid}:waveformBins_out_of_range")
                        elif (
                            has_wav
                            and v62_mod is not None
                            and hasattr(v62_mod, "is_synthetic_sine_waveform_bins")
                            and v62_mod.is_synthetic_sine_waveform_bins(wb_f, start_sec=ts)
                        ):
                            violations.append(f"{lid}:synthetic_sine_waveformBins_despite_master_wav")
                    except Exception:
                        violations.append(f"{lid}:waveformBins_invalid")

    passed = len(violations) == 0
    return {
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "violations": violations,
    }


def audit_ffmpeg_contract_v2(
    ep_root_dir: str,
    audit_dir: str,
    episode_id: str,
    active_engine: str = "remotion",
    remotion_timeline_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    FFmpeg Contract v2.0 Post-Render Verification:
      - Stage 7 Pre-Render Safe: When `Forensic_Files_<EP>_Remotion_NVENC.mp4` does NOT yet exist on disk
        (`SKIPPED_PRE_RENDER`), OR when an older historical MP4 predates the upgraded Remotion timeline JSON
        during `upgrade-existing` (`SKIPPED_PRE_RENDER_UPGRADE`, `mp4_mtime_ns < timeline_mtime_ns`),
        returns `passed=True` so Stage 7 pre-render audits pass cleanly prior to Stage 9 `render-approved`!
      - Post-Render Enforcement (`mp4_is_current == True`): Verifies `SIZE:MTIME_NS` `output_identity_seal`
        freshness against `render_verification_report.json` (catching stale reports after re-renders),
        enforces live `ffprobe` (`1920x1080`, `30fps`, `timescale=15360`, `48kHz` stereo, `|t_a - t_v| <= 0.033s`,
        `start_time_zero_ok`), and runs `scan_rendered_mp4_content_sanity` (dropouts/freeze/silent audio).
    """
    norm_up = normalize_episode_id(episode_id).upper()
    mp4_path = Path(ep_root_dir) / "video_xuat" / f"Forensic_Files_{norm_up}_Remotion_NVENC.mp4"

    if active_engine != "remotion":
        return {
            "contract_version": "2.0.0",
            "status": "NOT_APPLICABLE_CAPCUT",
            "passed": True,
            "rendered_mp4_exists": mp4_path.is_file(),
            "mp4_path": str(mp4_path),
        }

    if not mp4_path.is_file():
        return {
            "contract_version": "2.0.0",
            "status": "SKIPPED_PRE_RENDER",
            "passed": True,
            "rendered_mp4_exists": False,
            "mp4_is_current": False,
            "mp4_path": str(mp4_path),
            "reason": "Stage 7 pre-render audit (standalone Remotion NVENC MP4 not yet rendered prior to Stage 8 approval)",
        }

    st = mp4_path.stat()
    mp4_is_current = not (
        remotion_timeline_path
        and os.path.isfile(remotion_timeline_path)
        and st.st_mtime_ns < Path(remotion_timeline_path).stat().st_mtime_ns
    )
    if not mp4_is_current:
        return {
            "contract_version": "2.0.0",
            "status": "SKIPPED_PRE_RENDER_UPGRADE",
            "passed": True,
            "rendered_mp4_exists": True,
            "mp4_is_current": False,
            "mp4_path": str(mp4_path),
            "reason": "Historical MP4 predates upgraded Remotion timeline JSON; Stage 9 render-approved pending draft approval",
        }

    actual_seal = f"{st.st_size}:{st.st_mtime_ns}"
    rv_path = Path(audit_dir) / "render_verification_report.json"
    recorded_seal: Optional[str] = None
    seal_status = "MISSING_REPORT"
    if rv_path.is_file():
        try:
            rv_data = json.loads(rv_path.read_text(encoding="utf-8"))
            recorded_seal = rv_data.get("output_identity_seal") or (
                (rv_data.get("output_file") or {}).get("output_identity_seal")
            )
            if recorded_seal:
                seal_status = "MATCH" if str(recorded_seal) == actual_seal else "STALE_MISMATCH"
            else:
                seal_status = "LEGACY_UNSEALED"
        except Exception as exc:
            seal_status = f"CORRUPT_REPORT:{exc}"

    violations: List[str] = []
    if seal_status == "STALE_MISMATCH":
        violations.append(
            f"Stale render_verification_report.json output_identity_seal ({recorded_seal} != live {actual_seal})"
        )
    elif seal_status.startswith("CORRUPT_REPORT"):
        violations.append(seal_status)

    render_mod = _load_root_render_remotion_module()
    probe = render_mod.probe_media_file(mp4_path)
    sanity = render_mod.scan_rendered_mp4_content_sanity(mp4_path, probe)

    v = probe.get("video", {})
    a = probe.get("audio", {})
    if v.get("width") != 1920 or v.get("height") != 1080:
        violations.append(f"Resolution {v.get('width')}x{v.get('height')} != 1920x1080")
    if not (v.get("r_frame_rate") == "30/1" or abs(float(v.get("fps") or 0.0) - 30.0) <= 0.02):
        violations.append(f"Frame rate {v.get('r_frame_rate')} ({v.get('fps')}) != 30/1 CFR")
    if v.get("timescale") != 15360:
        violations.append(f"Timescale {v.get('timescale')} != 15360")
    if a.get("sample_rate") != 48000 or a.get("channels") != 2:
        violations.append(f"Audio {a.get('sample_rate')}Hz/{a.get('channels')}ch != 48000Hz/2ch")
    if float(probe.get("duration_delta_sec", 999.0)) > 0.033:
        violations.append(f"A/V duration delta {probe.get('duration_delta_sec')}s > 0.033s")
    if not bool(probe.get("start_time_zero_ok", True)):
        violations.append(
            f"Non-zero stream start_time (video={v.get('start_time')}, audio={a.get('start_time')})"
        )
    if not bool(sanity.get("passed", False)):
        violations.append(
            f"Post-render content sanity failed: dropouts={sanity.get('sustained_black_dropouts')}, "
            f"frozen={sanity.get('frozen_video_detected')}, audio_ok={sanity.get('audio_non_silent_ok')}"
        )

    passed = len(violations) == 0
    return {
        "contract_version": "2.0.0",
        "status": "PASS" if passed else "FAIL",
        "passed": passed,
        "rendered_mp4_exists": True,
        "mp4_is_current": True,
        "mp4_path": str(mp4_path),
        "output_identity_seal": actual_seal,
        "recorded_identity_seal": recorded_seal,
        "seal_status": seal_status,
        "timescale": v.get("timescale"),
        "duration_delta_sec": probe.get("duration_delta_sec"),
        "start_time_zero_ok": probe.get("start_time_zero_ok", True),
        "content_sanity": sanity,
        "violations": violations,
    }


def run_8gate_adversarial_audit(episode_id: str, engine: str = "auto") -> Dict[str, Any]:
    norm_id = normalize_episode_id(episode_id)
    resolver = EpisodePathResolver(prefer_canonical=True)
    resolver.ensure_episode_structure(norm_id)

    ho_so_dir = resolver.get_subfolder_str(norm_id, "ho_so_tai_lieu")
    audit_dir = resolver.get_subfolder_str(norm_id, "thanh_pham_kiem_dinh")
    os.makedirs(ho_so_dir, exist_ok=True)
    os.makedirs(audit_dir, exist_ok=True)

    active_engine = str(engine or "auto").lower()
    remotion_candidates = [
        os.path.join(WORKSPACE_ROOT, "Remotion_Studio", "public", "timelines", f"{norm_id.lower()}.json"),
        os.path.join(WORKSPACE_ROOT, "Remotion_Studio", "public", "timelines", f"{norm_id.upper()}.json"),
        os.path.join(WORKSPACE_ROOT, "Remotion_Studio", "public", "timelines", norm_id.lower()[:3], f"{norm_id.lower()}.json"),
    ]
    remotion_timeline_path = next((p for p in remotion_candidates if os.path.isfile(p)), None)

    if active_engine == "auto":
        if remotion_timeline_path:
            active_engine = "remotion"
        else:
            active_engine = "capcut"

    remotion_timeline_data = None
    if active_engine == "remotion":
        if not remotion_timeline_path:
            raise FileNotFoundError(
                f"Remotion timeline for episode '{norm_id}' not found in Remotion_Studio/public/timelines/. "
                f"Searched: {remotion_candidates}"
            )
        with open(remotion_timeline_path, "r", encoding="utf-8") as f:
            remotion_timeline_data = json.load(f)

    # Resolve active V4 draft name so Gate 1..6 audit the V4 4-layer draft when engine is capcut
    canon_draft, v4_draft = resolve_episode_draft_names(norm_id)
    active_draft = v4_draft if (v4_draft and os.path.isdir(os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", v4_draft))) else canon_draft
    ws_folder = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts", active_draft)
    lc_folder = os.path.expandvars(rf"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\{active_draft}")

    # Discover visual script and overlay manifest if available
    v_script = None
    vs_candidates = [
        os.path.join(ho_so_dir, "visual_script.json"),
        os.path.join(audit_dir, "visual_script.json"),
        os.path.join(APP_ROOT, "assets", "broll_cache", norm_id, "visual_script.json"),
    ]
    for vs_path in vs_candidates:
        if os.path.isfile(vs_path):
            try:
                with open(vs_path, "r", encoding="utf-8") as vsf:
                    v_script = json.load(vsf)
                break
            except Exception:
                pass

    o_manifest = None
    om_candidates = [
        os.path.join(ho_so_dir, "overlay_manifest.json"),
        os.path.join(ho_so_dir, "case_assets_manifest.json"),
        os.path.join(APP_ROOT, "assets", "broll_cache", norm_id, f"{norm_id}_v2_overlay_manifest.json"),
    ]
    for om_path in om_candidates:
        if os.path.isfile(om_path):
            try:
                with open(om_path, "r", encoding="utf-8") as omf:
                    om_data = json.load(omf)
                    if isinstance(om_data, list):
                        o_manifest = om_data
                    elif isinstance(om_data, dict) and "slots" in om_data:
                        o_manifest = om_data["slots"]
                    elif isinstance(om_data, dict) and "assets" in om_data:
                        o_manifest = om_data["assets"]
                break
            except Exception:
                pass

    audit_service = AdversarialAuditService()
    base_report = audit_service.audit_draft(
        episode_id=norm_id,
        draft_bundle={
            "draft_name": active_draft,
            "workspace_draft_folder": ws_folder,
            "local_capcut_draft_folder": lc_folder,
        },
        overlay_manifest=o_manifest,
        visual_script=v_script,
        output_dir=audit_dir,
        engine=active_engine,
        remotion_timeline=remotion_timeline_data,
        remotion_timeline_path=remotion_timeline_path,
    )

    tickets: List[Dict[str, Any]] = list(base_report.get("remediation_tickets", []))

    # ------------------------------------------------------------------
    # Gate 7: Canonical 8-Folder Episode Tree, Quotas & Portrait Identity/Anti-Statue
    # ------------------------------------------------------------------
    folder_counts: Dict[str, int] = {}
    gate7_violations: List[str] = []
    ep_root_dir = os.path.dirname(resolver.get_subfolder_str(norm_id, "cold_open"))
    cm_dir = os.path.join(ep_root_dir, "case_motion_broll")
    cm_files = (
        [
            f
            for f in glob.glob(os.path.join(cm_dir, "*.mp4"))
            if not os.path.basename(f).startswith("_") and os.path.getsize(f) >= 256
        ]
        if os.path.isdir(cm_dir)
        else []
    )
    folder_counts["case_motion_broll"] = len(cm_files)

    for sub_name, (pattern, min_cnt) in FOLDER_QUOTAS.items():
        sub_dir = resolver.get_subfolder_str(norm_id, sub_name)
        files = [
            f
            for f in glob.glob(os.path.join(sub_dir, pattern))
            if not os.path.basename(f).startswith("_") and os.path.getsize(f) > 0
        ]
        folder_counts[sub_name] = len(files)
        if sub_name == "cold_open":
            # 2-Tier Case Motion Quota: cold_open/ prologue clips (>= 3) + case_motion_broll/ archival clips >= 18 total
            combined_motion = len(files) + len(cm_files)
            if len(files) < 3 or combined_motion < min_cnt:
                gate7_violations.append(
                    f"cold_open+case_motion_broll: {combined_motion} < {min_cnt} (cold_open={len(files)}, case_motion_broll={len(cm_files)})"
                )
        elif len(files) < min_cnt:
            verified_single = False
            if sub_name in ("nan_nhan", "hung_thu") and len(files) == 1:
                raw_meta_fp = (
                    Path(APP_ROOT)
                    / "assets"
                    / "broll_cache"
                    / f"public_case_photos_{norm_id}"
                    / "_raw_sources"
                    / f"{Path(files[0]).stem}.meta.json"
                )
                if raw_meta_fp.is_file():
                    try:
                        with open(raw_meta_fp, "r", encoding="utf-8") as mf:
                            verified_single = bool(json.load(mf).get("single_extant_archival_portrait", False))
                    except Exception:
                        verified_single = False
            if not verified_single:
                gate7_violations.append(f"{sub_name}: {len(files)} < {min_cnt}")

    portrait_verifier = PortraitIdentityVerifier.instance()
    portrait_identity_audit: Dict[str, Any] = {}
    for p_sub in ("nan_nhan", "hung_thu"):
        p_dir = Path(resolver.get_subfolder_str(norm_id, p_sub))
        sub_res = portrait_verifier.audit_portrait_subfolder(p_dir)
        portrait_identity_audit[p_sub] = sub_res
        for v in sub_res.get("violations", []):
            gate7_violations.append(v)

    # Mandatory Gate 7 Cross-Folder Non-Identity Audit (nan_nhan vs hung_thu)
    nan_dir = Path(resolver.get_subfolder_str(norm_id, "nan_nhan"))
    hung_dir = Path(resolver.get_subfolder_str(norm_id, "hung_thu"))
    cross_res = portrait_verifier.verify_cross_folder_non_identity(
        nan_dir,
        hung_dir,
        max_allowed_cosine=0.28,
        valid_items_a=portrait_identity_audit.get("nan_nhan", {}).get("_valid_face_items"),
        valid_items_b=portrait_identity_audit.get("hung_thu", {}).get("_valid_face_items"),
    )
    portrait_identity_audit["cross_folder_collision"] = cross_res
    for cv in cross_res.get("violations", []):
        gate7_violations.append(cv)

    gate7_status = "PASS" if not gate7_violations else "FAIL"
    if gate7_status == "FAIL":
        collision_violations = [v for v in gate7_violations if "gate_7_victim_suspect_identity_collision" in v]
        quota_or_intra_violations = [v for v in gate7_violations if "gate_7_victim_suspect_identity_collision" not in v]

        if collision_violations:
            tickets.append(
                {
                    "target_subagent": "Subagent_1",
                    "recommended_skill": "forensic-portrait-hunter / forensic-case-photo-harvester",
                    "gate_failed": "gate_7_victim_suspect_identity_collision",
                    "violation_details": f"Victim-suspect cross-folder identity collision (cosine >= 0.28): {collision_violations}",
                    "offending_slots": collision_violations,
                }
            )
        if quota_or_intra_violations:
            tickets.append(
                {
                    "target_subagent": "Subagent_1",
                    "recommended_skill": "forensic-portrait-hunter / forensic-case-photo-harvester",
                    "gate_failed": "gate_7_canonical_8_folder_tree",
                    "violation_details": f"Canonical 8-folder quota or intra-folder identity violation: {quota_or_intra_violations}",
                    "offending_slots": quota_or_intra_violations,
                }
            )

    # ------------------------------------------------------------------
    # Gate 8: YouTube Competitor Packaging & Cryptographic SHA-256 Seal
    # ------------------------------------------------------------------
    pkg_path = os.path.join(ho_so_dir, "youtube_packaging.json")
    thumb_path = os.path.join(audit_dir, f"{norm_id}_youtube_thumbnail_1280x720.jpg")
    qa_path = os.path.join(audit_dir, "quality_audit_report.json")
    qa_sha_path = f"{qa_path}.sha256"

    pkg_ok = os.path.isfile(pkg_path) and os.path.isfile(thumb_path)
    sha_ok = False
    if os.path.isfile(qa_path) and os.path.isfile(qa_sha_path):
        with open(qa_sha_path, "r", encoding="utf-8") as sf:
            rec_sha = sf.read().strip().split()[0]
        with open(qa_path, "rb") as bf:
            act_sha = hashlib.sha256(bf.read()).hexdigest()
        sha_ok = rec_sha == act_sha

    gate8_status = "PASS" if (pkg_ok and sha_ok) else "FAIL"
    if gate8_status == "FAIL":
        tickets.append(
            {
                "target_subagent": "Subagent_4",
                "recommended_skill": "forensic-capcut-draft-builder",
                "gate_failed": "gate_8_youtube_packaging_and_seal",
                "violation_details": f"YouTube packaging or cryptographic seal failed (pkg_ok={pkg_ok}, sha_ok={sha_ok}).",
                "offending_slots": [],
            }
        )

    ffmpeg_v2_res = audit_ffmpeg_contract_v2(
        ep_root_dir=ep_root_dir,
        audit_dir=audit_dir,
        episode_id=norm_id,
        active_engine=active_engine,
        remotion_timeline_path=remotion_timeline_path,
    )
    if not ffmpeg_v2_res.get("passed", True):
        tickets.append(
            {
                "target_subagent": "Subagent_4",
                "recommended_skill": "forensic-remotion-v5-winning-formula",
                "gate_failed": "ffmpeg_contract_v2_post_render",
                "violation_details": f"FFmpeg Contract v2.0 post-render check failed: {ffmpeg_v2_res.get('violations')}",
                "offending_slots": ffmpeg_v2_res.get("violations", []),
            }
        )

    v62_res = audit_remotion_v62_highlights(
        episode_id=norm_id,
        audit_dir=audit_dir,
        active_engine=active_engine,
        remotion_timeline=remotion_timeline_data,
    )
    if not v62_res.get("passed", True):
        tickets.append(
            {
                "target_subagent": "Subagent_4",
                "recommended_skill": "forensic-remotion-v5-winning-formula",
                "gate_failed": "gate_6_v62_visual_highlights_integrity",
                "violation_details": f"Remotion V6.2 visual highlights check failed: {v62_res.get('violations')}",
                "offending_slots": v62_res.get("violations", []),
            }
        )

    all_8_pass = (
        base_report.get("final_verdict") == "PASS"
        and gate7_status == "PASS"
        and gate8_status == "PASS"
        and bool(ffmpeg_v2_res.get("passed", True))
        and bool(v62_res.get("passed", True))
    )

    gate_verdicts = dict(base_report.get("gate_verdicts", {}))
    gate_verdicts["gate_7_canonical_8_folder_tree"] = {
        "status": gate7_status,
        "folder_counts": folder_counts,
        "violations": gate7_violations,
        "cross_folder_collisions": cross_res.get("collisions", []),
    }
    gate_verdicts["gate_8_youtube_packaging_and_seal"] = {
        "status": gate8_status,
        "youtube_packaging_present": os.path.isfile(pkg_path),
        "youtube_thumbnail_present": os.path.isfile(thumb_path),
        "sha256_seal_verified": sha_ok,
    }

    extended_report = {
        "schema_version": "1.0.0",
        "episode_id": norm_id.upper(),
        "engine": active_engine,
        "draft_name": (remotion_timeline_data.get("compositionId") if (active_engine == "remotion" and remotion_timeline_data) else active_draft),
        "timeline_file": remotion_timeline_path if active_engine == "remotion" else None,
        "audit_timestamp": utc_now_iso(),
        "final_verdict": "PASS" if all_8_pass else "FAIL",
        "binary_veto_exercised": not all_8_pass,
        "gate_verdicts": gate_verdicts,
        "ffmpeg_contract_v2": ffmpeg_v2_res,
        "v62_visual_highlights": v62_res,
        "remediation_tickets": tickets,
    }

    ext_path = os.path.join(audit_dir, "extended_8gate_audit_report.json")
    with open(ext_path, "w", encoding="utf-8") as f:
        json.dump(extended_report, f, indent=2, ensure_ascii=False)

    tickets_path = os.path.join(audit_dir, "remediation_tickets.json")
    with open(tickets_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "episode_id": norm_id.upper(),
                "generated_at": utc_now_iso(),
                "tickets_count": len(tickets),
                "remediation_tickets": tickets,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    return extended_report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 8-Gate Adversarial Quality Audit (Subagent 5)")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument(
        "--engine",
        choices=["auto", "capcut", "remotion"],
        default="auto",
        help="Composition engine to audit: 'auto', 'capcut', or 'remotion' (default: auto)",
    )
    args = parser.parse_args()

    res = run_8gate_adversarial_audit(args.episode, engine=args.engine)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["final_verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
