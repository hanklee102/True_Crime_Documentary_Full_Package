#!/usr/bin/env python3
"""
tests/test_remotion_nvenc_wiring_invariants.py
==============================================
Permanent anti-regression wiring suite (`0%` GPU, `<5s`) guarding every critical seam
on the `Forensic_Files_<EP>_Remotion_NVENC.mp4` production pipeline so no knowledge or
safety gate is ever silently dropped or bypassed:

  1. Fail-fast post-render verification gate in `render_remotion_episode.py` & `forensic_brain_cli.py render-approved`
     (FAIL `render_verification_report.json` MUST raise / exit non-zero, never report PASS).
  2. Scoped audio bypass preserves active `vocalIsolationSegments` instead of overwriting with raw WAV.
  3. Polysemy disambiguation (`core/adapters/forensic_noun_disambiguator.py`) actively wired into
     `core/services/openclip_visual_matcher.py` prompts & negative veto.
  4. 8-role `speaker_classifier_adapter.py` (zero `idx_w % 3` stub) and Stage-1 HPSS
     `librosa_beat_adapter.py` actively wired into `core/services/episode_v6_bootstrap.py` (with zero `cv2.flip`).
  5. First-pass gavel foley detection (`scripts/master_episode_audio.py:detect_gavel_strike_times`)
     reads the source B-roll clip directly BEFORE Stage 9 renders `Remotion_NVENC.mp4`.
  6. Fail-fast Stage 2 & Stage 3 exit-code checks in `forensic_brain_cli.py` (no silent swallowing).
  7. Unified full-episode render gate in `Remotion_Studio/core_editor.mjs:renderVideoSegment`
     blocking unapproved full-episode `ForensicFiles-SxxExx` renders while allowing short preview slices.
  8. Step 4.97b post-swap 2.5D depth-map backfill wiring + explicit `suno_music.source_mode` visibility
     + `forensic-remotion-brain` plugin bundle SHA-256 parity (`parity_ok: true`).
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from unittest import mock

import cv2
import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_mod(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_module(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _resolve_node_exe() -> str:
    win_node = Path("C:/Program Files/nodejs/node.exe")
    if win_node.is_file():
        return str(win_node)
    found = shutil.which("node")
    if found:
        return found
    pytest.skip("Node.js not found")


def test_post_render_verification_fail_blocks_render_and_cli_render_approved(tmp_path: Path):
    """FAIL status in render_verification_report.json MUST raise RuntimeError & fail render-approved."""
    from scripts import forensic_brain_cli, render_remotion_episode as rre

    fake_remotion = tmp_path / "Remotion_Studio"
    fake_tl = fake_remotion / "public" / "timelines" / "s99e77.json"
    fake_tl.parent.mkdir(parents=True, exist_ok=True)
    fake_tl.write_text(json.dumps({"compositionId": "ForensicFiles-S99E77", "overlays": []}), encoding="utf-8")
    fake_wav = tmp_path / "audio.wav"
    fake_wav.write_bytes(b"RIFF0000WAVE")
    out_mp4 = tmp_path / "Forensic_Files_S99E77_Remotion_NVENC.mp4"
    out_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"0" * 512)
    staged_raw = tmp_path / "forensic_render_staging" / "raw.mp4"
    staged_raw.parent.mkdir(parents=True, exist_ok=True)
    staged_raw.write_bytes(b"raw")
    shared_bundle = tmp_path / "shared_bundle"
    shared_bundle.mkdir(parents=True, exist_ok=True)
    (shared_bundle / "index.html").write_text("<html></html>", encoding="utf-8")

    # Bad probe: duration delta 0.25s > 0.033s -> report status == FAIL
    bad_probe = {
        "file_size_bytes": out_mp4.stat().st_size,
        "format_duration": 10.0,
        "video": {
            "codec_name": "h264",
            "profile": "High",
            "level": 40,
            "pix_fmt": "yuv420p",
            "width": 1920,
            "height": 1080,
            "r_frame_rate": "30/1",
            "fps": 30.0,
            "timescale": 15360,
            "start_time": 0.0,
            "duration": 10.0,
        },
        "audio": {
            "codec_name": "aac",
            "sample_rate": 48000,
            "channels": 2,
            "start_time": 0.0,
            "duration": 10.25,
        },
        "duration_delta_sec": 0.25,
        "duration_aligned": False,
        "start_time_zero_ok": True,
    }

    class _FakeProc:
        returncode = 0
        stdout = io.StringIO("Rendered 30/30\n")

        def wait(self):
            return 0

    with (
        mock.patch.object(rre, "REMOTION_ROOT", fake_remotion),
        mock.patch.object(rre, "detect_gpu_vram_gb", return_value=6.0),
        mock.patch.object(
            rre,
            "check_render_disk_space_and_select_staging",
            return_value=(staged_raw, {"staging_mode": "nvme_temp", "staging_dir": str(staged_raw.parent), "output_drive_free_gb": 50.0, "temp_drive_free_gb": 50.0}),
        ),
        mock.patch.object(rre, "ensure_conformed_30fps_v1_track", return_value=None),
        mock.patch.object(rre, "ensure_timeline_overlays_browser_h264", return_value={"failed": 0}),
        mock.patch.object(rre, "ensure_remotion_api_server", return_value=None),
        mock.patch.object(rre.subprocess, "Popen", return_value=_FakeProc()),
        mock.patch.object(rre, "remux_to_canonical_timescale", return_value=out_mp4),
        mock.patch.object(rre, "probe_media_file", return_value=bad_probe),
        mock.patch.object(rre, "scan_rendered_mp4_content_sanity", return_value={"passed": True}),
    ):
        with pytest.raises(RuntimeError, match=r"POST-RENDER VERIFICATION FAILED"):
            rre.render_remotion_episode(
                episode_id="S99E77",
                output_path=str(out_mp4),
                audio_wav=str(fake_wav),
                frames="0-29",
                entry_point=str(shared_bundle),
            )

    # Also verify `forensic_brain_cli.py render-approved` returns rc=1 if verification report is FAIL even if child exited 0
    s13_manifest = REPO_ROOT / "episodes" / "S13E01" / "thanh_pham_kiem_dinh" / "prerender_draft_manifest.json"
    if s13_manifest.is_file():
        tok = json.loads(s13_manifest.read_text(encoding="utf-8"))["approval_token"]
        out_buf = io.StringIO()
        real_safe_load = forensic_brain_cli._safe_load_json

        def _fake_load(fp: Path):
            if Path(fp).name == "render_verification_report.json":
                return {"status": "FAIL", "invariants": {"content_sanity_ok": False}}
            return real_safe_load(fp)

        with (
            mock.patch.object(forensic_brain_cli, "_run_python_step", return_value={"step": "stage9_render_approved_nvenc", "exit_code": 0, "elapsed_sec": 1.0}),
            mock.patch.object(forensic_brain_cli, "_safe_load_json", side_effect=_fake_load),
            mock.patch("sys.stdout", out_buf),
        ):
            rc = forensic_brain_cli.main(["render-approved", "--episode", "S13E01", "--approve-draft", tok, "--json"])
        assert rc == 1
        data = json.loads(out_buf.getvalue())
        assert data["verification_status"] == "FAIL"
        assert "content_sanity_ok" in data["failed_invariants"]


def test_scoped_audio_bypass_preserves_active_vocal_isolation_segments(tmp_path: Path):
    """Active `vocalIsolationSegments` MUST disable `--muted`/`skipInternalAudio` so Studio edits survive full renders."""
    from scripts.render_remotion_episode import resolve_scoped_audio_bypass

    wav = tmp_path / "audio_mastered_isolated_vocals.wav"
    wav.write_bytes(b"RIFF")

    tl_empty = tmp_path / "empty.json"
    tl_empty.write_text(json.dumps({"vocalIsolationSegments": []}), encoding="utf-8")
    muted_e, props_e = resolve_scoped_audio_bypass(frames=None, mastered_audio=wav, timeline_file=tl_empty)
    assert muted_e is True
    assert json.loads(props_e or "{}") == {"skipInternalAudio": True}

    tl_disabled = tmp_path / "disabled.json"
    tl_disabled.write_text(
        json.dumps(
            {
                "vocalIsolationSegments": [
                    {"id": "v1", "startSec": 10.0, "endSec": 25.0, "vocalAudioSrc": "media/x.wav", "enabled": False}
                ]
            }
        ),
        encoding="utf-8",
    )
    muted_d, _ = resolve_scoped_audio_bypass(frames=None, mastered_audio=wav, timeline_file=tl_disabled)
    assert muted_d is True

    tl_active = tmp_path / "active.json"
    tl_active.write_text(
        json.dumps(
            {
                "vocalIsolationSegments": [
                    {"id": "v1", "startSec": 10.0, "endSec": 25.0, "vocalAudioSrc": "media/x.wav", "enabled": True}
                ]
            }
        ),
        encoding="utf-8",
    )
    muted_a, props_a = resolve_scoped_audio_bypass(frames=None, mastered_audio=wav, timeline_file=tl_active)
    assert muted_a is False
    assert props_a is None


def test_openclip_polysemy_disambiguator_actively_wired():
    """Verifies `core/adapters/forensic_noun_disambiguator.py` is wired into `openclip_visual_matcher.py`."""
    oc_mod = _load_module("openclip_matcher_wiring_test", REPO_ROOT / "core" / "services" / "openclip_visual_matcher.py")

    # 1. Autopsy tissue -> biological histology (veto facial tissue / kleenex)
    prof_tissue = oc_mod.compute_polysemy_disambiguation_profile(
        "The forensic pathologist examined soft tissue samples recovered during the autopsy."
    )
    assert any(s["sense"] == "TISSUE_BIOLOGICAL_HISTOLOGY" for s in prof_tissue["matched_senses"])
    assert "kleenex" in prof_tissue["negative_veto_keywords"]
    prompts_tissue = oc_mod.OpenCLIPVisualMatcher._build_positive_prompts(
        "The forensic pathologist examined soft tissue samples recovered during the autopsy."
    )
    assert any("autopsy biological tissue" in p.lower() for p in prompts_tissue)

    # 2. DNA microscope cell -> cytology (veto prison / jail / phone)
    prof_cell = oc_mod.compute_polysemy_disambiguation_profile(
        "Under the microscope, epithelial cell DNA was extracted from the swab slide."
    )
    assert any(s["sense"] == "CELL_BIOLOGICAL_CYTOLOGY" for s in prof_cell["matched_senses"])
    assert "prison" in prof_cell["negative_veto_keywords"]
    assert "phone" in prof_cell["negative_veto_keywords"]

    # 3. River bank -> water embankment (veto atm / vault / teller)
    prof_bank = oc_mod.compute_polysemy_disambiguation_profile(
        "Divers searched along the muddy river bank near the drainage bridge."
    )
    assert any(s["sense"] == "BANK_RIVER_EMBANKMENT" for s in prof_bank["matched_senses"])
    assert "atm" in prof_bank["negative_veto_keywords"]
    assert "vault" in prof_bank["negative_veto_keywords"]


def test_bootstrap_wires_speaker_classifier_and_librosa_beats_without_cv2_flip():
    """Verifies `episode_v6_bootstrap.py` replaced `idx_w % 3` with `speaker_classifier_adapter.py`, wired `librosa_beat_adapter.py`, and keeps 0 `cv2.flip`."""
    boot_src = (REPO_ROOT / "core" / "services" / "episode_v6_bootstrap.py").read_text(encoding="utf-8")
    assert "cv2.flip" not in boot_src, "Forbidden literal token `cv2.flip` detected in episode_v6_bootstrap.py"
    assert "idx_w % 3" not in boot_src, "Modulo stub `idx_w % 3` must not return to witness speaker_role assignment!"
    assert "speaker_classifier_adapter.py" in boot_src
    assert "librosa_beat_adapter.py" in boot_src
    assert "LibrosaHPSSBeatAdapter" in boot_src

    spk_mod = _load_module("speaker_clf_wiring_test", REPO_ROOT / "core" / "adapters" / "speaker_classifier_adapter.py")
    clf = spk_mod.SpeakerClassifierAdapter(offline_only=True)
    assert clf.classify_speaker(dialogue_text="We executed a search warrant and processed the crime scene.")["role"] == "investigator"
    assert clf.classify_speaker(dialogue_text="The autopsy toxicology and DNA blood spatter confirmed cause of death.")["role"] == "forensic_expert"
    assert clf.classify_speaker(dialogue_text="She was my sister and our family still misses her every day.")["role"] == "victim_family"


def test_gavel_strike_detector_reads_source_broll_before_nvenc_mp4_exists(tmp_path: Path):
    """Stage 6 `detect_gavel_strike_times` MUST detect exact strike frame directly from source B-roll clip before Stage 9 renders NVENC MP4."""
    from scripts.master_episode_audio import detect_gavel_strike_times

    clip_mp4 = tmp_path / "courtroom_gavel_strike.mp4"
    fps = 30.0
    w, h = 320, 180
    writer = cv2.VideoWriter(str(clip_mp4), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    for f_i in range(45):  # 1.5s clip; sharp visual strike at frame 24 (t = 0.80s)
        val = 220 if f_i == 24 else 25
        frame = np.full((h, w, 3), val, dtype=np.uint8)
        writer.write(frame)
    writer.release()

    ep_dir = tmp_path / "episodes" / "S99E88"
    ep_dir.mkdir(parents=True, exist_ok=True)
    # Note: Remotion_NVENC.mp4 intentionally does NOT exist (first-pass Stage 6 condition!)
    ov_item = {
        "startSec": 800.0,
        "endSec": 801.5,
        "trimBeforeSec": 0.0,
        "src": str(clip_mp4),
        "label": "Courtroom gavel strike",
    }
    hits = detect_gavel_strike_times(ov_item, ep_dir=ep_dir, ep_upper="S99E88", workspace_root=tmp_path)
    assert len(hits) >= 1
    # Must detect frame ~24 (800.80s), NOT fall back to hardcoded 800.40s!
    assert abs(hits[0] - 800.80) <= 0.12, f"Expected gavel hit near 800.80s from source clip, got {hits}"


def test_forensic_brain_cli_stage2_and_stage3_fail_fast():
    """Verifies `forensic_brain_cli.py` no longer swallows non-zero exit codes in Stage 2 or Stage 3."""
    src = (REPO_ROOT / "scripts" / "forensic_brain_cli.py").read_text(encoding="utf-8")
    assert '"failed_stage": st2_name' in src
    assert '"failed_stage": "stage2_youtube_packaging"' in src
    assert '"failed_stage": "stage3_single_shot_scan"' in src

    from scripts import forensic_brain_cli

    info = forensic_brain_cli.inspect_episode_readiness("S13E01")
    assert "suno_music" in info
    assert info["suno_music"]["source_mode"] in ("episode_bespoke", "canonical_slow_noir_fallback", "not_mastered")


def test_remotion_core_editor_blocks_unapproved_full_episode_render():
    """Calling `Remotion_Studio/core_editor.mjs:renderVideoSegment` for a full episode without `approveDraft` MUST fail immediately."""
    node_exe = _resolve_node_exe()
    js_check = (
        "import('./Remotion_Studio/core_editor.mjs').then(async (m) => {"
        "  try {"
        "    await m.renderVideoSegment({ compositionId: 'ForensicFiles-S13E01', startSec: 0, endSec: null });"
        "    console.error('UNEXPECTED_ALLOW');"
        "    process.exit(1);"
        "  } catch (err) {"
        "    console.log(String(err.message || err));"
        "    process.exit(String(err.message || err).includes('PRE-RENDER GATE BLOCKED') ? 0 : 2);"
        "  }"
        "});"
    )
    proc = subprocess.run(
        [node_exe, "--input-type=module", "-e", js_check],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"Full-episode render gate check failed: stdout={proc.stdout} stderr={proc.stderr}"
    assert "PRE-RENDER GATE BLOCKED" in proc.stdout


def test_step497b_depth_backfill_and_plugin_parity_wired():
    """Verifies Step 4.97b post-swap depth backfill exists and plugin mirror SHA-256 parity is PASS."""
    v5_src = (
        REPO_ROOT / ".agents" / "skills" / "forensic-remotion-v5-winning-formula" / "scripts" / "remotion_v5_winning_formula_cli.py"
    ).read_text(encoding="utf-8")
    assert "Step 4.97b: Post-Swap 2.5D Depth Map Backfill" in v5_src
    assert "v6_post_swap_depth_backfill_summary" in v5_src

    from scripts.forensic_brain_cli import verify_or_sync_plugin_bundle

    parity = verify_or_sync_plugin_bundle(sync_global=False)
    assert parity["missing_canonical_files"] == []
    assert parity["global_mirror_mismatches"] == []
    assert 0 < parity["rules_agents_md_bytes"] < 2400
    assert parity["parity_ok"] is True


def test_marathon_rejects_trackv1_unverified_and_enforces_virgin_pool_ledger_sha256(tmp_path: Path):
    """Verifies hardened 2H marathon: SHA-256 ledger check, TrackV1 ban, render PASS check, Virgin Pool anti-repeat & atomic new-episode persistence."""
    from scripts import generate_2hour_marathon as gm

    # 1. Tampered ledger SHA-256 fails fast
    ledger_fp = tmp_path / "paula_zahn_usage_ledger.json"
    ledger_data = {
        "schema_version": "2.0.0",
        "episode_usage_counts": {"S29E01": 2, "S29E02": 2, "S29E03": 0, "S29E04": 0},
        "locked_unordered_pairs": ["S29E01__S29E02"],
        "allocations": {},
    }
    ledger_fp.write_text(json.dumps(ledger_data, indent=2), encoding="utf-8")
    sha_fp = tmp_path / "paula_zahn_usage_ledger.json.sha256"
    sha_fp.write_text("0" * 64 + "  paula_zahn_usage_ledger.json\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="LEDGER INTEGRITY VIOLATION"):
        gm.verify_ledger_integrity(ledger_fp)

    # Write valid SHA-256 seal
    sha_fp.write_text(f"{gm.calculate_sha256(ledger_fp)}  {ledger_fp.name}\n", encoding="utf-8")
    loaded = gm.verify_ledger_integrity(ledger_fp)
    assert loaded["schema_version"] == "2.0.0"

    # 2. TrackV1_Synced.mp4 is strictly rejected as a master candidate
    v1_file = tmp_path / "episodes" / "S05E01" / "video_xuat" / "Forensic_Files_S05E01_TrackV1_Synced.mp4"
    v1_file.parent.mkdir(parents=True, exist_ok=True)
    v1_file.write_bytes(b"fake")
    assert gm._is_valid_rendered_master_candidate(v1_file) is False
    with pytest.raises(ValueError, match="MARATHON GATE BLOCKED"):
        gm.verify_episode_render_report("S05E01", v1_file, workspace_root=tmp_path)

    # 3. Unverified / FAIL Remotion_NVENC.mp4 is rejected
    nv_file = tmp_path / "episodes" / "S05E01" / "video_xuat" / "Forensic_Files_S05E01_Remotion_NVENC.mp4"
    nv_file.write_bytes(b"fake_nvenc")
    with pytest.raises(RuntimeError, match="Missing render_verification_report.json"):
        gm.verify_episode_render_report("S05E01", nv_file, workspace_root=tmp_path)

    rep_fp = tmp_path / "episodes" / "S05E01" / "thanh_pham_kiem_dinh" / "render_verification_report.json"
    rep_fp.parent.mkdir(parents=True, exist_ok=True)
    rep_fp.write_text(json.dumps({"status": "FAIL", "invariants": {"timescale_15360": False}}), encoding="utf-8")
    with pytest.raises(RuntimeError, match="status='FAIL'"):
        gm.verify_episode_render_report("S05E01", nv_file, workspace_root=tmp_path)

    # 4. Locked unordered pair is blocked; Virgin Pool Tier-1 auto-selects unused (S29E03, S29E04)
    with pytest.raises(ValueError, match="VIRGIN POOL / ANTI-REPEAT VIOLATION"):
        gm.validate_paula_zahn_allocation(loaded, "S05E01", "S05E02", "S29E02", "S29E01")

    pz_dir = tmp_path / "pz"
    pz_dir.mkdir(parents=True, exist_ok=True)
    for code in ("S29E01", "S29E02", "S29E03", "S29E04"):
        (pz_dir / f"Paula_Zahn_Tail_{code}.mp4").write_bytes(b"pz")
    pz1, pz2, tier = gm.select_virgin_paula_zahn_pair(loaded, pz_dir)
    assert (pz1, pz2) == ("S29E03", "S29E04")
    assert tier == "TIER1_VIRGIN_ZERO_REPEAT"

    # 5. Atomic ledger persistence records brand-new non-S13/S14 allocation + updates .sha256
    alloc_meta = gm.validate_paula_zahn_allocation(loaded, "S05E01", "S05E02", pz1, pz2)
    out_2h = tmp_path / "Forensic_Files_S05E01_Remotion_NVENC_2H.mp4"
    out_2h.write_bytes(b"mp4")
    new_sha = gm.record_marathon_allocation_atomic(
        ledger_fp,
        ff1_id="S05E01",
        ff2_id="S05E02",
        pz1_id=pz1,
        pz2_id=pz2,
        final_mp4=out_2h,
        allocation_meta=alloc_meta,
    )
    updated = gm.verify_ledger_integrity(ledger_fp)
    assert "S05E01" in updated["allocations"]
    assert updated["episode_usage_counts"]["S29E03"] == 1
    assert updated["episode_usage_counts"]["S29E04"] == 1
    assert "S29E03__S29E04" in updated["locked_unordered_pairs"]
    assert new_sha == gm.calculate_sha256(ledger_fp)


def test_runtime_guards_mutex_lock_stale_recovery_atomic_write_and_timeout(tmp_path: Path):
    """Verifies FileMutexLock live contention + dead-PID recovery, atomic JSON writes, and _run_python_step timeout."""
    guards = _load_mod("_test_workflow_runtime_guards", REPO_ROOT / "core" / "services" / "workflow_runtime_guards.py")
    from scripts import forensic_brain_cli

    # 1. Live lock blocks second acquirer
    lock_fp = tmp_path / "gpu_nvenc_render.lock"
    with guards.FileMutexLock(lock_fp, owner_label="holder_1"):
        assert lock_fp.is_file()
        with pytest.raises(guards.ResourceLockBusyError):
            with guards.FileMutexLock(lock_fp, owner_label="holder_2", wait_timeout_sec=0.0):
                pass
    assert not lock_fp.exists()

    # 2. Stale lock owned by dead PID auto-recovers cleanly
    lock_fp.write_text(json.dumps({"pid": 999999, "owner": "dead_worker", "acquired_at": "2020-01-01T00:00:00Z"}), encoding="utf-8")
    with guards.FileMutexLock(lock_fp, owner_label="recovered_worker"):
        info = json.loads(lock_fp.read_text(encoding="utf-8"))
        assert info["owner"] == "recovered_worker"
    assert not lock_fp.exists()

    # 3. Atomic JSON write creates clean file + .sha256 with 0 .tmp residue
    out_json = tmp_path / "atomic_test.json"
    digest = guards.atomic_write_json(out_json, {"ok": True, "version": "6.5.0"}, write_sha256=True)
    assert out_json.is_file()
    assert digest == guards.sha256_file(out_json)
    assert not list(tmp_path.glob(".tmp_*"))

    # 4. _run_python_step enforces timeout and returns exit_code=124, timed_out=True
    sleeper = tmp_path / "sleeper.py"
    sleeper.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    res = forensic_brain_cli._run_python_step("timeout_probe", sleeper, [], quiet=True, timeout_sec=0.6)
    assert res["exit_code"] == 124
    assert res["timed_out"] is True


def test_warm_audio_invalidates_on_new_custom_suno_and_remux_blocks_vocal_iso(tmp_path: Path, monkeypatch):
    """Verifies newly added bespoke Suno WAVs invalidate fallback warm audio, and --remux-audio-only refuses overwriting vocalIsolationSegments."""
    import wave
    from scripts import forensic_brain_cli, render_remotion_episode as rre

    # 1. Build synthetic episode where warm audio was mastered from fallback, then 4 custom Suno WAVs arrive
    fake_root = tmp_path / "repo"
    ep_dir = fake_root / "episodes" / "S05E99"
    (ep_dir / "video_xuat").mkdir(parents=True)
    (ep_dir / "thanh_pham_kiem_dinh").mkdir(parents=True)
    (ep_dir / "ho_so_tai_lieu").mkdir(parents=True)
    (ep_dir / "suno_music").mkdir(parents=True)

    v1_fp = ep_dir / "video_xuat" / "Forensic_Files_S05E99_TrackV1_Synced.mp4"
    v1_fp.write_bytes(b"\x00" * 5_500_000)

    wav_fp = ep_dir / "thanh_pham_kiem_dinh" / "audio_mastered_isolated_vocals.wav"
    with wave.open(str(wav_fp), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(48000)
        # 610s header? Faster: patch stat/wave or write small real 1s wav? Wait: 600s stereo 16-bit is 115MB; instead write valid 48kHz WAV header + check with monkeypatch? Better: write real minimal 1s + test only the Suno check cleanly by testing actual 601s silent frames? No, 115MB takes 0.1s; or better: create sparse/small wav and mock wave.open duration!
        wf.writeframes(b"\x00" * 48000 * 4)

    class _FakeWave:
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def getframerate(self):
            return 48000
        def getnframes(self):
            return 48000 * 700

    # Pad file size > 10MB quickly using truncate
    with open(wav_fp, "r+b") as fh:
        fh.truncate(10_500_000)

    tr_fp = ep_dir / "ho_so_tai_lieu" / "s05e99_whisper_transcript.json"
    tr_fp.write_text(
        json.dumps({"segments": [{"start": i, "end": i + 1, "text": "test", "words": [{"word": "test"}]} for i in range(45)]}),
        encoding="utf-8",
    )
    rep_fp = ep_dir / "thanh_pham_kiem_dinh" / "audio_mastering_report.json"
    rep_fp.write_text(
        json.dumps(
            {
                "loudnorm_normalization_type": "linear",
                "true_peak_compliant": True,
                "measured_lra": 5.5,
                "constant_broadcast_bed_std_db": 0.4,
                "max_sample_delta": 0.05,
                "suno_source_mode": "canonical_slow_noir_fallback",
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(forensic_brain_cli, "PKG_ROOT", fake_root)
    monkeypatch.setattr(wave, "open", lambda *a, **kw: _FakeWave())

    # Without custom Suno WAVs -> warm audio is reusable
    ok_before, _ = forensic_brain_cli.can_reuse_warm_v6_audio("S05E99")
    assert ok_before is True

    # Drop 4 bespoke Suno WAVs -> MUST invalidate warm audio automatically!
    for act in range(1, 5):
        (ep_dir / "suno_music" / f"S05E99_Act{act}_Theme.wav").write_bytes(b"RIFF")
    ok_after, meta_after = forensic_brain_cli.can_reuse_warm_v6_audio("S05E99")
    assert ok_after is False
    assert meta_after["reason"] == "new_custom_suno_music_detected"

    # 2. --remux-audio-only MUST block when timeline has active vocalIsolationSegments
    remotion_dir = fake_root / "Remotion_Studio"
    (remotion_dir / "public" / "timelines").mkdir(parents=True)
    tl_fp = remotion_dir / "public" / "timelines" / "s05e99.json"
    tl_fp.write_text(
        json.dumps(
            {
                "compositionId": "ForensicFiles-S05E99",
                "vocalIsolationSegments": [
                    {"id": "v1", "startSec": 10.0, "endSec": 18.0, "enabled": True, "vocalAudioSrc": "media/episodes/S05E99/audio/v1.wav"}
                ],
            }
        ),
        encoding="utf-8",
    )
    nvenc_fp = ep_dir / "video_xuat" / "Forensic_Files_S05E99_Remotion_NVENC.mp4"
    nvenc_fp.write_bytes(b"fake_mp4")
    monkeypatch.setattr(rre, "WORKSPACE_ROOT", fake_root)
    monkeypatch.setattr(rre, "REMOTION_ROOT", remotion_dir)

    with pytest.raises(RuntimeError, match="AUDIO GUARD BLOCKED"):
        rre.render_remotion_episode(episode_id="S05E99", remux_audio_only=True)


def test_legacy_mcp_block_timeline_reset_safety_and_youtube_2h_packaging(tmp_path: Path):
    """Verifies legacy single-pass 2H MCP block, safe sync_timelines default, 2H chapters YouTube packaging & publish-check CLI."""
    # 1. Legacy Forensic_Files_iOS27_App/mcp_server.py blocks single-pass 2H renders by default
    legacy_mcp = _load_mod("_test_legacy_mcp_server", REPO_ROOT / "Forensic_Files_iOS27_App" / "mcp_server.py")
    with pytest.raises(RuntimeError, match="LEGACY SINGLE-PASS 2H BLOCKED"):
        legacy_mcp.mcp_generate_2hour_compilation(target_duration_sec=7200.0)

    # 2. sync_timelines.mjs default buildAllTimelines() does NOT recreate legacy templates
    node_exe = _resolve_node_exe()
    js_sync = (
        "import('./Remotion_Studio/scripts/sync_timelines.mjs').then((m) => {"
        "  const res = m.buildAllTimelines();"
        "  console.log(JSON.stringify(res));"
        "});"
    )
    proc = subprocess.run(
        [node_exe, "--input-type=module", "-e", js_sync],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=False,
    )
    assert proc.returncode == 0, f"sync_timelines check failed: {proc.stderr}"
    assert json.loads(proc.stdout.strip()) == []

    # 3. package_youtube_release.py emits 0% "FULL EPISODE" and syncs exact 2H marathon chapters
    from scripts import package_youtube_release as pyr

    ch_fp = tmp_path / "sample_2h_chapters.json"
    ch_fp.write_text(
        json.dumps(
            {
                "chapters": [
                    {"index": 1, "start_sec": 0.0, "timestamp": "00:00:00", "title": "Case 1: The Alpha Investigation"},
                    {"index": 2, "start_sec": 1220.0, "timestamp": "00:20:20", "title": "Case 2: The Beta Investigation"},
                    {"index": 3, "start_sec": 2440.0, "timestamp": "00:40:40", "title": "Case 3: Cold Case Archive"},
                    {"index": 4, "start_sec": 4890.0, "timestamp": "01:21:30", "title": "Case 4: Major Crimes Archive"},
                ]
            }
        ),
        encoding="utf-8",
    )
    out_pkg = tmp_path / "youtube_packaging.json"
    orig_root = pyr.WORKSPACE_ROOT
    try:
        # Write only into tmp_path by using a synthetic episode root
        fake_ws = tmp_path / "ws"
        (fake_ws / "episodes" / "S05E01" / "ho_so_tai_lieu").mkdir(parents=True)
        (fake_ws / "episodes" / "S05E01" / "thanh_pham_kiem_dinh").mkdir(parents=True)
        (fake_ws / "episodes" / "S05E01" / "ho_so_tai_lieu" / "case_dossier.json").write_text(
            json.dumps(
                {
                    "case_name": "Badge of Deceit — Long Archival Title Example That Exceeds Ninety Characters Easily",
                    "victim": {"name": "Confidential Case Subjects"},
                    "suspect": {"name": "Jeffrey Pelley"},
                    "jurisdiction": "Indiana",
                    "date_of_incident": "1989",
                    "key_evidence": ["microscopic fiber analysis"],
                }
            ),
            encoding="utf-8",
        )
        pyr.WORKSPACE_ROOT = fake_ws
        pkg = pyr.generate_youtube_packaging(
            episode_id="S05E01",
            output_path=str(out_pkg),
            marathon_chapters_path=str(ch_fp),
        )
    finally:
        pyr.WORKSPACE_ROOT = orig_root

    assert "full episode" not in pkg["title"].lower()
    assert len(pkg["title"]) <= 96
    assert pkg["title_utf16_units"] <= 98
    assert "💀" in pkg["title"] and "🆘" in pkg["title"]
    assert pkg["tags_count"] == 22
    assert pkg["marathon_chapters_synced"] is True
    assert "01:21:30 - Case 4: Major Crimes Archive" in pkg["description"]

    # 4. forensic_brain_cli.py version is 6.5.0 and publish-check PASSES on S13E01 & S14E05
    st_proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(REPO_ROOT / "scripts" / "forensic_brain_cli.py"), "status", "--episode", "S13E01", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )
    assert st_proc.returncode == 0
    st_json = json.loads(st_proc.stdout)
    assert st_json["version"] == "6.5.0"
    assert "render_verified_pass" in st_json["episode"]

    for gold_ep in ("S13E01", "S14E05"):
        pc_proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(REPO_ROOT / "scripts" / "forensic_brain_cli.py"), "publish-check", "--episode", gold_ep, "--json"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=False,
        )
        pc_json = json.loads(pc_proc.stdout)
        assert pc_proc.returncode == 0, f"Gold episode {gold_ep} failed publish-check: {pc_json}"
        assert pc_json["status"] == "PASS"
        assert pc_json["checks"]["description_matches_formula"] is True


def test_second_pass_conflict_fixes_marathon_auto_node_lock_warm_audio_and_bootstrap(tmp_path: Path):
    """
    Guards all 5 cross-workflow conflict fixes:
      1. `assemble-marathon --episodes S13E01,S13E02 --tails AUTO --dry-run` selects fresh Virgin Pool pair without colliding with S13E01's old S13E08 allocation.
      2. `remotion_v5_winning_formula_cli.py:_can_reuse_warm_v6_audio_local` matches `forensic_brain_cli.py` Suno invalidation & atomic timeline writes.
      3. `episode_v6_bootstrap.py` runs dossier B2 before visual harvest and never hardcodes `"Full Episode"` titles.
      4. `Remotion_Studio/core_editor.mjs:assertRuntimeLockFree` blocks live PID locks and auto-reclaims stale dead-PID locks.
    """
    # 1. Live dry-run marathon pairing S13E01 with a NEW FF2 (S13E02) under --tails AUTO MUST PASS!
    am_proc = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(REPO_ROOT / "scripts" / "forensic_brain_cli.py"),
            "assemble-marathon",
            "--episodes",
            "S13E01,S13E02",
            "--tails",
            "AUTO",
            "--dry-run",
            "--json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert am_proc.returncode == 0, f"assemble-marathon AUTO dry-run failed: stdout={am_proc.stdout} stderr={am_proc.stderr}"
    am_json = json.loads(am_proc.stdout)
    assert am_json["status"] == "PASS"
    assert am_json["dry_run"] is True

    # 2. remotion_v5_winning_formula_cli.py warm-audio Suno parity + atomic timeline writes
    v5_src = (
        REPO_ROOT / ".agents" / "skills" / "forensic-remotion-v5-winning-formula" / "scripts" / "remotion_v5_winning_formula_cli.py"
    ).read_text(encoding="utf-8")
    assert "new_custom_suno_music_detected" in v5_src
    assert 'atomic_write_json(paths["timeline_json"]' in v5_src

    # 3. episode_v6_bootstrap.py dossier-before-harvest order & 0 hardcoded "Full Episode" title injection
    boot_src = (REPO_ROOT / "core" / "services" / "episode_v6_bootstrap.py").read_text(encoding="utf-8")
    assert "Forensic Files Full Episode (2026)" not in boot_src
    assert "hygiene_res=None," in boot_src

    # 4. Node core_editor.mjs assertRuntimeLockFree blocks live PID & auto-recovers stale dead PID
    node_exe = _resolve_node_exe()
    locks_dir = REPO_ROOT / ".runtime_locks"
    locks_dir.mkdir(parents=True, exist_ok=True)
    test_lock = locks_dir / "_pytest_node_lock_probe.lock"
    try:
        # Live PID (current Python process) MUST block Node
        test_lock.write_text(json.dumps({"pid": os.getpid(), "owner": "pytest_live_holder", "acquired_at": "2026-11-28T00:00:00Z"}), encoding="utf-8")
        js_busy = (
            "import('./Remotion_Studio/core_editor.mjs').then((m) => {"
            "  try { m.assertRuntimeLockFree('_pytest_node_lock_probe.lock', 'unit_test'); process.exit(1); }"
            "  catch (e) { console.log(String(e.message)); process.exit(String(e.message).includes('LOCK BUSY') ? 0 : 2); }"
            "});"
        )
        p_busy = subprocess.run([node_exe, "--input-type=module", "-e", js_busy], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15, check=False)
        assert p_busy.returncode == 0, f"Node lock busy check failed: {p_busy.stdout} {p_busy.stderr}"

        # Dead PID MUST be auto-reclaimed by Node
        test_lock.write_text(json.dumps({"pid": 999999, "owner": "dead_worker", "acquired_at": "2020-01-01T00:00:00Z"}), encoding="utf-8")
        js_stale = (
            "import('./Remotion_Studio/core_editor.mjs').then((m) => {"
            "  m.assertRuntimeLockFree('_pytest_node_lock_probe.lock', 'unit_test');"
            "  console.log('RECLAIMED');"
            "});"
        )
        p_stale = subprocess.run([node_exe, "--input-type=module", "-e", js_stale], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15, check=False)
        assert p_stale.returncode == 0 and "RECLAIMED" in p_stale.stdout
        assert not test_lock.exists()
    finally:
        test_lock.unlink(missing_ok=True)

    # 5. audit_episode_adversarial.py mirror byte-parity, compile_remotion_timeline vocalIsolation preservation, & S14E05 --marathon PASS
    a_aud = REPO_ROOT / "scripts" / "audit_episode_adversarial.py"
    b_aud = REPO_ROOT / ".agents" / "skills" / "forensic-adversarial-auditor" / "scripts" / "audit_episode_adversarial.py"
    assert a_aud.read_bytes() == b_aud.read_bytes(), "audit_episode_adversarial.py drifted between scripts/ and skill!"

    crt_src = (REPO_ROOT / "scripts" / "compile_remotion_timeline.py").read_text(encoding="utf-8")
    assert '"vocalIsolationSegments"' in crt_src
    assert "atomic_write_json" in crt_src

    pc_m = subprocess.run(
        [sys.executable, "-X", "utf8", str(REPO_ROOT / "scripts" / "forensic_brain_cli.py"), "publish-check", "--episode", "S14E05", "--marathon", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=25,
        check=False,
    )
    pc_m_json = json.loads(pc_m.stdout)
    assert pc_m.returncode == 0, f"S14E05 --marathon publish-check failed: {pc_m_json}"
    assert pc_m_json["status"] == "PASS"
    assert pc_m_json["checks"]["marathon_2h_verification_pass"] is True
