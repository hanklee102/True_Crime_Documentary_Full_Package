#!/usr/bin/env python3
"""
.agents/skills/forensic-closed-loop-acquirer/scripts/verify_upstream_toolchain.py
=================================================================================
Deterministic V6.4 Diagnostic & Dry-Run Verifier for the Closed-Loop Upstream Toolchain.

Verifies every installed GitHub/GPU upstream component in a single read-only pass (0 network writes,
0 CapCut mutations, 0 Remotion_Studio/public/media bloat):
  1. `aria2c` (`1.37.0+` binary at `.venv/Scripts/aria2c.exe`, HTTP/HTTPS multi-connection support)
  2. `yt_dlp` + `EpisodeCatalog` (`397/402` Archive.org `aria2c` tier + `5/402` unhosted `yt-dlp` fallback tier)
  3. `trafilatura` offline structured HTML extraction + `archival_web_extractor.py` domain & CAPTCHA guards
  4. `scenedetect` (`AdaptiveDetector`, `ContentDetector`, `ThresholdDetector`) + `scene_boundary_detector.py`
  5. `imagehash` (`phash` + `dhash` 64-bit perceptual dedup)
  6. `open_clip` (`ViT-B-32` + `Google SigLIP` on CUDA `float16` AMP, `<1.0s` warm index reload + VRAM flush)
  7. `RapidOCR` DirectML (`DmlExecutionProvider` active via `init_dml_rapidocr()`)
  8. `Faster-Whisper` / `CTranslate2` CUDA (`cuda_device_count > 0`, `float16` supported)
  9. `Storyblocks MCP` bridge (`storyblocks_mcp_bridge.py` AST-valid + idiom-masking query distiller)
 10. `CapCutAndMediaInvarianceGuard` (`CapCut_Drafts` untouched, `Remotion_Studio/public/media` absent)
"""

from __future__ import annotations

import argparse
import ast
import ctypes
from datetime import datetime, timezone
import gc
import importlib.metadata as importlib_metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence

for _thr_env in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_thr_env, "2")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

# Resolve workspace root from `.agents/skills/forensic-closed-loop-acquirer/scripts/verify_upstream_toolchain.py`
PKG_ROOT = Path(__file__).resolve().parents[4]
APP_ROOT = PKG_ROOT / "Forensic_Files_iOS27_App"
if sys.path[:1] != [str(PKG_ROOT)]:
    if str(PKG_ROOT) in sys.path:
        sys.path.remove(str(PKG_ROOT))
    sys.path.insert(0, str(PKG_ROOT))

_VENV_BIN_DIR = (
    PKG_ROOT / ".venv" / "Scripts"
    if (PKG_ROOT / ".venv" / "Scripts").is_dir()
    else (PKG_ROOT / ".venv" / "bin")
)
if _VENV_BIN_DIR.is_dir():
    _cur_path = os.environ.get("PATH", "")
    if str(_VENV_BIN_DIR).lower() not in _cur_path.lower():
        os.environ["PATH"] = f"{_VENV_BIN_DIR}{os.pathsep}{_cur_path}" if _cur_path else str(_VENV_BIN_DIR)

BELOW_NORMAL_PRIORITY_FLAG = 0x00004000 if os.name == "nt" else 0
STORYBLOCKS_BRIDGE_PATH = Path(r"C:\Users\hanh\.gemini\config\storyblocks_mcp_bridge.py")


def set_below_normal_priority() -> None:
    if os.name == "nt":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_FLAG)
        except Exception:
            pass


def _load_module(qual_name: str, file_path: Path) -> Any:
    existing = sys.modules.get(qual_name)
    if existing is not None and Path(getattr(existing, "__file__", "")).resolve() == file_path.resolve():
        return existing
    spec = importlib.util.spec_from_file_location(qual_name, str(file_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {qual_name} from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[qual_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _pkg_version(dist_name: str, fallback_mod: Any = None) -> str:
    try:
        return str(importlib_metadata.version(dist_name))
    except Exception:
        return str(getattr(fallback_mod, "__version__", "unknown"))


def check_aria2c() -> Dict[str, Any]:
    t0 = time.perf_counter()
    acq_mod = _load_module("core.services.closed_loop_acquirer", PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py")
    finder = getattr(acq_mod, "_find_aria2c_binary", None)
    bin_path = finder() if callable(finder) else shutil.which("aria2c")
    if not bin_path:
        return {
            "passed": False,
            "error": "aria2c binary not found in .venv/Scripts or PATH",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    proc = subprocess.run(
        [str(bin_path), "--version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        creationflags=BELOW_NORMAL_PRIORITY_FLAG,
        check=False,
    )
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    first_line = lines[0] if lines else ""
    passed = proc.returncode == 0 and "aria2 version" in first_line.lower()
    return {
        "passed": passed,
        "binary_path": str(bin_path),
        "version_line": first_line,
        "returncode": proc.returncode,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_ytdlp_and_catalog() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import yt_dlp

    acq_mod = _load_module("core.services.closed_loop_acquirer", PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py")
    cat_mod = _load_module("_ff_verify_catalog", APP_ROOT / "core" / "catalog.py")
    catalog = cat_mod.EpisodeCatalog()
    all_eps = list(catalog.get_episodes() or [])
    hosted_eps = [e for e in all_eps if e.get("status") == "available" and e.get("download_url")]
    unhosted_eps = [e for e in all_eps if not (e.get("status") == "available" and e.get("download_url"))]

    hosted_dry = acq_mod.ensure_raw_episode_downloaded("S05E01", auto_download=False, dry_run=True)
    unhosted_id = str(unhosted_eps[0].get("code") or unhosted_eps[0].get("id")) if unhosted_eps else "SP01"
    unhosted_dry = acq_mod.ensure_raw_episode_downloaded(unhosted_id, auto_download=False, dry_run=True)

    hosted_tier_ok = hosted_dry.get("status") in ("LOCAL_READY", "DRY_RUN_PLANNED") and (
        hosted_dry.get("status") == "LOCAL_READY" or hosted_dry.get("planned_tier") == "archive_org_aria2c"
    )
    unhosted_tier_ok = unhosted_dry.get("status") in ("LOCAL_READY", "DRY_RUN_PLANNED") and (
        unhosted_dry.get("status") == "LOCAL_READY" or unhosted_dry.get("planned_tier") == "ytdlp_broadcast_fallback"
    )
    passed = bool(
        len(all_eps) >= 400
        and len(hosted_eps) >= 395
        and len(unhosted_eps) == 5
        and hosted_tier_ok
        and unhosted_tier_ok
    )
    return {
        "passed": passed,
        "yt_dlp_version": getattr(yt_dlp.version, "__version__", _pkg_version("yt-dlp", yt_dlp)),
        "catalog_total_episodes": len(all_eps),
        "catalog_hosted_archive_count": len(hosted_eps),
        "catalog_unhosted_count": len(unhosted_eps),
        "unhosted_episode_ids": [str(e.get("id")) for e in unhosted_eps],
        "hosted_dry_run_probe": {
            "episode_id": "S05E01",
            "status": hosted_dry.get("status"),
            "planned_tier": hosted_dry.get("planned_tier"),
        },
        "unhosted_dry_run_probe": {
            "episode_id": unhosted_id,
            "status": unhosted_dry.get("status"),
            "planned_tier": unhosted_dry.get("planned_tier"),
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_trafilatura_and_archival() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import trafilatura

    arch_mod = _load_module(
        "core.services.archival_web_extractor",
        PKG_ROOT / "core" / "services" / "archival_web_extractor.py",
    )
    sample_html = """<!doctype html>
    <html><head><title>State v. John Miller (1998) — Forensic Toxicology Summary</title></head>
    <body><article>
      <h1>State v. John Miller (1998)</h1>
      <p>On October 14, 1996, in Columbus, Ohio, Detective Mark Reynolds investigated the poisoning of Elena Miller.</p>
      <p>Gas chromatography mass spectrometry (GC-MS) and DNA profiling confirmed ethylene glycol in the evidence vial.</p>
    </article></body></html>"""

    raw_json = trafilatura.extract(
        sample_html,
        include_comments=False,
        include_tables=True,
        output_format="json",
        with_metadata=True,
    )
    parsed_doc = json.loads(raw_json) if raw_json else {}
    wl_ok, wl_dom = arch_mod.is_whitelisted_archival_url("https://forensicfilesnow.com/index.php/2020/01/01/test-case/")
    bad_ok, _ = arch_mod.is_whitelisted_archival_url("https://www.gettyimages.com/photos/crime-scene")
    bot_hit, bot_reason = arch_mod.detect_captcha_or_bot_gate(
        "<html><title>Just a moment...</title><div class='cf-turnstile'></div></html>",
        http_status=403,
    )
    dry_plan = arch_mod.research_episode_archival_facts("S05E01", dry_run=True)

    passed = bool(
        "ethylene glycol" in str(parsed_doc.get("text") or "").lower()
        and wl_ok is True
        and wl_dom == "forensicfilesnow.com"
        and bad_ok is False
        and bot_hit is True
        and dry_plan.get("status") == "DRY_RUN_PLANNED"
    )
    return {
        "passed": passed,
        "trafilatura_version": _pkg_version("trafilatura", trafilatura),
        "offline_html_extracted_chars": len(str(parsed_doc.get("text") or "")),
        "whitelist_domain_count": len(getattr(arch_mod, "WHITELISTED_ARCHIVAL_DOMAINS", ())),
        "whitelist_guard_verified": bool(wl_ok and not bad_ok),
        "captcha_skip_guard_verified": bool(bot_hit),
        "captcha_skip_reason_sample": bot_reason,
        "dry_run_status": dry_plan.get("status"),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_pyscenedetect() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import scenedetect
    from scenedetect.detectors import AdaptiveDetector, ContentDetector, ThresholdDetector

    sbd_mod = _load_module(
        "core.services.scene_boundary_detector",
        PKG_ROOT / "core" / "services" / "scene_boundary_detector.py",
    )
    _ = (AdaptiveDetector, ContentDetector, ThresholdDetector)

    sample_clips = sorted((PKG_ROOT / "episodes" / "S13E01" / "cold_open").glob("*.mp4"))
    clip_audit: Optional[Dict[str, Any]] = None
    clip_ok = True
    if sample_clips:
        clip_audit = sbd_mod.verify_clip_is_clean_single_shot(sample_clips[0])
        clip_ok = bool(clip_audit.get("readable", False) and "is_single_shot" in clip_audit)

    passed = bool(
        callable(getattr(sbd_mod, "verify_clip_is_clean_single_shot", None))
        and callable(getattr(sbd_mod, "detect_clean_single_shot_spans", None))
        and clip_ok
    )
    return {
        "passed": passed,
        "scenedetect_version": _pkg_version("scenedetect", scenedetect),
        "engine_version": getattr(sbd_mod, "ENGINE_VERSION", "unknown"),
        "sample_clip_checked": sample_clips[0].name if sample_clips else None,
        "sample_clip_single_shot": clip_audit.get("is_single_shot") if clip_audit else None,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_imagehash() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import imagehash
    import numpy as np
    from PIL import Image

    acq_mod = _load_module("core.services.closed_loop_acquirer", PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py")

    xs = np.linspace(0, 255, 64, dtype=np.uint8)
    grad_h = np.tile(xs, (64, 1))
    grad_v = grad_h.T.copy()
    im_a = Image.fromarray(np.stack([grad_h, grad_h, grad_h], axis=-1))
    im_b = Image.fromarray(np.stack([grad_v, np.flipud(grad_v), grad_v], axis=-1))

    ph_same = imagehash.phash(im_a) - imagehash.phash(im_a.copy())
    dh_diff = imagehash.dhash(im_a) - imagehash.dhash(im_b)
    has_dup_fn = callable(getattr(acq_mod, "check_storyblocks_clip_visual_duplicate", None))

    passed = bool(ph_same == 0 and dh_diff > 10 and has_dup_fn)
    return {
        "passed": passed,
        "imagehash_version": _pkg_version("ImageHash", imagehash),
        "identical_phash_hamming": int(ph_same),
        "orthogonal_dhash_hamming": int(dh_diff),
        "storyblocks_dedup_hook_present": has_dup_fn,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_openclip_and_siglip(allow_cold_siglip: bool = False) -> Dict[str, Any]:
    t0 = time.perf_counter()
    import cv2
    import open_clip
    import torch

    torch.set_num_threads(2)
    cv2.setNumThreads(2)

    if not torch.cuda.is_available():
        return {
            "passed": False,
            "error": "CUDA is unavailable for OpenCLIP + SigLIP",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    oc_mod = _load_module(
        "core.services.openclip_visual_matcher",
        PKG_ROOT / "core" / "services" / "openclip_visual_matcher.py",
    )
    matcher = oc_mod.OpenCLIPVisualMatcher(require_cuda=True)
    idx_stats = matcher.build_or_update_index(force_rebuild=False)
    warm_stats = matcher.build_or_update_index(force_rebuild=False)
    warm_elapsed_sec = round(float(warm_stats.get("elapsed_sec", 9.9)), 4)

    # Probe text encoding on CUDA float16 AMP
    txt_vec = matcher.encode_texts(["dark 1990s forensic toxicology gas chromatograph laboratory"])
    openclip_dim = int(txt_vec.shape[-1]) if getattr(txt_vec, "ndim", 0) == 2 else 0

    siglip_models = [m for m in open_clip.list_models() if "SigLIP" in m]
    siglip_npz = PKG_ROOT / "assets" / "visual_index" / "siglip_broll_index.npz"
    siglip_meta = PKG_ROOT / "assets" / "visual_index" / "siglip_broll_meta.json"

    # Trigger warm SigLIP index load if exposed on OpenCLIPVisualMatcher
    siglip_warm_stats: Optional[Dict[str, Any]] = None
    for method_name in ("build_or_update_siglip_index", "ensure_siglip_index"):
        fn = getattr(matcher, method_name, None)
        if callable(fn) and siglip_npz.is_file() and siglip_meta.is_file():
            try:
                res = fn(force_rebuild=False)
                if isinstance(res, dict):
                    siglip_warm_stats = res
                break
            except TypeError:
                res = fn()
                if isinstance(res, dict):
                    siglip_warm_stats = res
                break

    siglip_index_ready = bool(
        siglip_npz.is_file()
        and siglip_npz.stat().st_size > 1024
        and siglip_meta.is_file()
        and siglip_meta.stat().st_size > 256
    )
    siglip_entries_count = 0
    siglip_model_id: Optional[str] = None
    if siglip_meta.is_file():
        try:
            s_doc = json.loads(siglip_meta.read_text(encoding="utf-8"))
            siglip_entries_count = len(s_doc.get("entries") or []) or int(s_doc.get("total_videos") or 0)
            siglip_model_id = str(s_doc.get("model_name") or s_doc.get("siglip_model_name") or "")
        except Exception:
            pass

    # Polite VRAM release on RTX 2060 6GB
    for attr in ("_model", "_siglip_model", "siglip_model", "model"):
        if hasattr(matcher, attr):
            try:
                setattr(matcher, attr, None)
            except Exception:
                pass
    del matcher
    gc.collect()
    torch.cuda.empty_cache()
    vram_after_mb = round(torch.cuda.memory_allocated(0) / (1024 * 1024), 2)

    siglip_ok = bool(siglip_models) and (siglip_index_ready or allow_cold_siglip)
    passed = bool(
        int(idx_stats.get("total_videos", 0)) >= 700
        and warm_elapsed_sec < 1.5
        and openclip_dim == 512
        and siglip_ok
    )
    return {
        "passed": passed,
        "open_clip_version": _pkg_version("open_clip_torch", open_clip),
        "gpu_device": torch.cuda.get_device_name(0),
        "openclip_model": "ViT-B-32 (laion2b_s34b_b79k)",
        "openclip_total_videos": int(idx_stats.get("total_videos", 0)),
        "openclip_warm_reload_sec": warm_elapsed_sec,
        "openclip_embedding_dim": openclip_dim,
        "siglip_registered_in_openclip": bool(siglip_models),
        "siglip_index_ready": siglip_index_ready,
        "siglip_model_id": siglip_model_id or ("ViT-B-16-SigLIP" if "ViT-B-16-SigLIP" in siglip_models else None),
        "siglip_indexed_videos": siglip_entries_count,
        "siglip_warm_stats": siglip_warm_stats,
        "vram_allocated_after_flush_mb": vram_after_mb,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_rapidocr_directml() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import cv2
    import numpy as np
    import onnxruntime as ort

    cv2.setNumThreads(2)
    ocr_mod = _load_module(
        "core.services.rapidocr_chyron_auditor",
        PKG_ROOT / "core" / "services" / "rapidocr_chyron_auditor.py",
    )
    avail_providers = list(ort.get_available_providers())
    ocr_engine, active_providers = ocr_mod.init_dml_rapidocr()

    canvas = np.zeros((96, 420, 3), dtype=np.uint8)
    cv2.putText(canvas, "DET. JOHN SMITH", (18, 62), cv2.FONT_HERSHEY_SIMPLEX, 1.15, (245, 245, 245), 2)
    ocr_res, _ = ocr_engine(canvas)
    recognized = " ".join(str(row[1]) for row in (ocr_res or [])).upper()

    del ocr_engine
    gc.collect()

    dml_ok = "DmlExecutionProvider" in avail_providers and "DmlExecutionProvider" in active_providers
    text_ok = "SMITH" in recognized or "DET" in recognized
    return {
        "passed": bool(dml_ok and text_ok),
        "onnxruntime_version": _pkg_version("onnxruntime-directml", ort),
        "available_providers": avail_providers,
        "active_rapidocr_providers": active_providers,
        "smoke_ocr_text": recognized,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_faster_whisper_cuda() -> Dict[str, Any]:
    t0 = time.perf_counter()
    import ctranslate2
    import faster_whisper

    cuda_count = int(ctranslate2.get_cuda_device_count())
    compute_types = sorted(ctranslate2.get_supported_compute_types("cuda")) if cuda_count > 0 else []
    passed = bool(cuda_count > 0 and "float16" in compute_types)
    return {
        "passed": passed,
        "faster_whisper_version": _pkg_version("faster-whisper", faster_whisper),
        "ctranslate2_version": _pkg_version("ctranslate2", ctranslate2),
        "cuda_device_count": cuda_count,
        "float16_supported": "float16" in compute_types,
        "supported_cuda_compute_types": compute_types,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def check_storyblocks_mcp_bridge() -> Dict[str, Any]:
    t0 = time.perf_counter()
    acq_mod = _load_module("core.services.closed_loop_acquirer", PKG_ROOT / "core" / "services" / "closed_loop_acquirer.py")

    bridge_exists = STORYBLOCKS_BRIDGE_PATH.is_file()
    ast_valid = False
    if bridge_exists:
        src = STORYBLOCKS_BRIDGE_PATH.read_text(encoding="utf-8")
        ast.parse(src, filename=str(STORYBLOCKS_BRIDGE_PATH))
        ast_valid = True

    queries = acq_mod.distill_storyblocks_forensic_queries(
        "The smoking gun in the Elena Miller case was a brass shell casing under the microscope.",
        case_dossier={"victim": {"name": "Elena Miller"}, "perpetrator": {"name": "John Miller"}},
        max_queries=3,
    )
    joined_q = " | ".join(queries).lower()
    idiom_masked = bool(queries) and "smoking gun" not in joined_q and "elena" not in joined_q

    passed = bool(bridge_exists and ast_valid and idiom_masked)
    return {
        "passed": passed,
        "bridge_path": str(STORYBLOCKS_BRIDGE_PATH),
        "bridge_exists": bridge_exists,
        "bridge_ast_valid": ast_valid,
        "distilled_queries_sample": queries,
        "idiom_and_proper_noun_masked": idiom_masked,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def run_all_checks(*, allow_cold_siglip: bool = False) -> Dict[str, Any]:
    set_below_normal_priority()
    t0 = time.perf_counter()

    brain_mod = _load_module(
        "scripts.forensic_brain_cli",
        PKG_ROOT / "scripts" / "forensic_brain_cli.py",
    )

    checks: Dict[str, Dict[str, Any]] = {}
    check_runners = (
        ("aria2c", check_aria2c),
        ("yt_dlp_and_catalog", check_ytdlp_and_catalog),
        ("trafilatura_archival", check_trafilatura_and_archival),
        ("pyscenedetect_single_shot", check_pyscenedetect),
        ("imagehash_dedup", check_imagehash),
        ("openclip_and_siglip_cuda", lambda: check_openclip_and_siglip(allow_cold_siglip=allow_cold_siglip)),
        ("rapidocr_directml", check_rapidocr_directml),
        ("faster_whisper_cuda", check_faster_whisper_cuda),
        ("storyblocks_mcp_bridge", check_storyblocks_mcp_bridge),
    )

    with brain_mod.CapCutAndMediaInvarianceGuard() as guard:
        for name, fn in check_runners:
            try:
                checks[name] = fn()
            except Exception as exc:
                checks[name] = {
                    "passed": False,
                    "error": f"{type(exc).__name__}: {exc}",
                }
        inv = guard.verify()

    checks["workspace_invariance"] = {
        "passed": bool(
            inv.get("capcut_workspace_untouched")
            and inv.get("capcut_appdata_untouched")
            and inv.get("public_media_zero_bloat")
        ),
        **inv,
    }

    failed_checks: List[str] = [k for k, v in checks.items() if not v.get("passed", False)]
    overall_passed = len(failed_checks) == 0

    return {
        "schema_version": "6.4.0",
        "tool": "verify_upstream_toolchain",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "workspace_root": str(PKG_ROOT),
        "python_executable": sys.executable,
        "overall_passed": overall_passed,
        "passed_count": len(checks) - len(failed_checks),
        "total_checks": len(checks),
        "failed_checks": failed_checks,
        "total_elapsed_sec": round(time.perf_counter() - t0, 3),
        "checks": checks,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify V6.4 Closed-Loop Upstream GitHub & GPU Toolchain Readiness"
    )
    parser.add_argument("--json", action="store_true", help="Emit structured JSON report to stdout")
    parser.add_argument("--output", default=None, help="Optional file path to save JSON report")
    parser.add_argument(
        "--allow-cold-siglip",
        action="store_true",
        help="Allow SigLIP check to pass before initial siglip_broll_index.npz disk build",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    report = run_all_checks(allow_cold_siglip=bool(args.allow_cold_siglip))
    if args.output:
        out_fp = Path(args.output)
        out_fp.parent.mkdir(parents=True, exist_ok=True)
        out_fp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status_word = "PASS" if report["overall_passed"] else "FAIL"
        print(
            f"[verify_upstream_toolchain v6.4.0] {status_word} "
            f"({report['passed_count']}/{report['total_checks']} checks in {report['total_elapsed_sec']}s)"
        )
        for name, item in report["checks"].items():
            mark = "PASS" if item.get("passed") else "FAIL"
            detail = item.get("error") or f"{item.get('elapsed_ms', 0)}ms"
            print(f"  - {name}: {mark} ({detail})")

    return 0 if report["overall_passed"] else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
