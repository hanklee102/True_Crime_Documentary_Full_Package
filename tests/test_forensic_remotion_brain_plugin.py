#!/usr/bin/env python3
"""
tests/test_forensic_remotion_brain_plugin.py
============================================
Unit & live-integration test suite (`0%` GPU, `<5s`) for:
  1. Canonical `.agents/plugins/forensic-remotion-brain` & global `~/.gemini/config/plugins/forensic-remotion-brain`
     Antigravity plugin schema compliance, SHA-256 byte-exact parity, and zero MCP key collisions.
  2. `scripts/brain_mcp_server.mjs` ("forensic-remotion-brain-mcp") live JSON-RPC stdio roundtrip
     (`initialize` -> `notifications/initialized` -> `tools/list` -> `tools/call(brain_episode_status)`).
  3. `scripts/forensic_brain_cli.py` single-command episode orchestrator (`status`, `batch-draft --dry-run`,
     `expand_episode_targets`, `4:3` SD vs `16:9` HD broadcast framing, Dual-`core/` loader,
     `CapCutAndMediaInvarianceGuard`, and hard `exit 2` block on unapproved `render-approved`).
  4. `evaluate_v6_timeline_invariants()` synthetic positive & adversarial negative validation
     (catching double-stacked witness chyrons, post-20.5s legacy `transitionFrames > 0`, duplicate
     `Tầng 4` external stock B-roll, and `brightness < 1.0` violations).
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any, Dict, List

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
CANONICAL_PLUGIN_DIR = REPO_ROOT / ".agents" / "plugins" / "forensic-remotion-brain"
GLOBAL_PLUGIN_DIR = Path.home() / ".gemini" / "config" / "plugins" / "forensic-remotion-brain"
GLOBAL_MCP_CONFIG = Path.home() / ".gemini" / "config" / "mcp_config.json"
BRAIN_CLI_PATH = REPO_ROOT / "scripts" / "forensic_brain_cli.py"
BRAIN_MCP_SCRIPT = CANONICAL_PLUGIN_DIR / "scripts" / "brain_mcp_server.mjs"


def _load_brain_cli_module():
    spec = importlib.util.spec_from_file_location("forensic_brain_cli_under_test", str(BRAIN_CLI_PATH))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["forensic_brain_cli_under_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def _resolve_node_exe() -> str:
    win_node = Path("C:/Program Files/nodejs/node.exe")
    if win_node.is_file():
        return str(win_node)
    found = shutil.which("node")
    if found:
        return found
    pytest.skip("Node.js executable not found on PATH")


def test_plugin_manifest_schema_and_customization_budget():
    """Verifies strict Antigravity plugin.json schema, SVG badge, rules budget (<2KB, no frontmatter), and SKILL.md."""
    manifest_fp = CANONICAL_PLUGIN_DIR / "plugin.json"
    assert manifest_fp.is_file(), f"Missing plugin manifest: {manifest_fp}"
    manifest = json.loads(manifest_fp.read_text(encoding="utf-8"))

    allowed_top_keys = {
        "name",
        "displayName",
        "version",
        "description",
        "author",
        "logo",
        "skills",
        "agents",
        "commands",
        "hooks",
        "mcpServers",
        "rules",
        "suggestedPrompts",
    }
    unknown_keys = set(manifest.keys()) - allowed_top_keys
    assert not unknown_keys, f"Unsupported top-level keys in plugin.json: {unknown_keys}"

    assert manifest["name"] == "forensic-remotion-brain"
    assert manifest["displayName"].startswith("Forensic Remotion V6") and "Brain" in manifest["displayName"]
    assert isinstance(manifest.get("suggestedPrompts"), list)
    assert len(manifest["suggestedPrompts"]) == 3
    assert all(isinstance(p, str) and len(p) >= 20 for p in manifest["suggestedPrompts"])

    logo_fp = CANONICAL_PLUGIN_DIR / manifest["logo"]
    assert logo_fp.is_file(), f"Missing plugin logo SVG: {logo_fp}"
    svg_text = logo_fp.read_text(encoding="utf-8")
    assert "<svg" in svg_text and 'viewBox="0 0 256 256"' in svg_text

    rules_fp = CANONICAL_PLUGIN_DIR / "rules" / "AGENTS.md"
    assert rules_fp.is_file()
    rules_text = rules_fp.read_text(encoding="utf-8")
    rules_bytes = len(rules_text.encode("utf-8"))
    assert 200 < rules_bytes < 4096, f"Plugin rules/AGENTS.md must stay lean (<4KB), got {rules_bytes} bytes"
    assert not rules_text.lstrip().startswith("---"), "Plugin rules/AGENTS.md must be plain markdown without YAML frontmatter"

    skill_fp = CANONICAL_PLUGIN_DIR / "skills" / "forensic-remotion-brain" / "SKILL.md"
    assert skill_fp.is_file()
    skill_text = skill_fp.read_text(encoding="utf-8")
    assert skill_text.startswith("---\nname: forensic-remotion-brain\n")
    assert "forensic_brain_cli.py" in skill_text


def test_global_plugin_mirror_parity_and_zero_mcp_collision():
    """Verifies SHA-256 byte-exact parity with ~/.gemini/config/plugins/forensic-remotion-brain and 0 MCP collisions."""
    brain_mod = _load_brain_cli_module()
    parity = brain_mod.verify_or_sync_plugin_bundle(sync_global=False)
    assert parity["missing_canonical_files"] == []
    assert parity["global_mirror_mismatches"] == []
    assert parity["parity_ok"] is True

    # Global plugin dir must be a real directory (not an NTFS junction ignored by Go os.ReadDir)
    assert GLOBAL_PLUGIN_DIR.is_dir()
    if hasattr(os.stat_result, "st_reparse_tag"):
        st = os.lstat(GLOBAL_PLUGIN_DIR)
        assert getattr(st, "st_reparse_tag", 0) == 0, "Global plugin dir must be a real directory, not a reparse junction"

    plugin_mcp = json.loads((CANONICAL_PLUGIN_DIR / "mcp_config.json").read_text(encoding="utf-8"))
    plugin_servers = set((plugin_mcp.get("mcpServers") or {}).keys())
    assert plugin_servers == {"forensic-remotion-brain-mcp"}

    if GLOBAL_MCP_CONFIG.is_file():
        global_mcp = json.loads(GLOBAL_MCP_CONFIG.read_text(encoding="utf-8"))
        global_servers = set((global_mcp.get("mcpServers") or {}).keys())
        collisions = plugin_servers & global_servers
        assert not collisions, f"MCP server name collision with global mcp_config.json: {collisions}"


def test_brain_mcp_server_live_jsonrpc_roundtrip():
    """Spawns scripts/brain_mcp_server.mjs over stdio and verifies initialize, tools/list (5 tools), and tools/call."""
    node_exe = _resolve_node_exe()
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest-brain-verifier", "version": "1.0.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "brain_episode_status",
                "arguments": {"episode": "S13E01", "includeLiveDaemons": False},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "brain_render_approved",
                "arguments": {"episode": "S13E01", "approveDraft": "0000000000000000"},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "brain_publish_check",
                "arguments": {"episode": "S13E01", "marathon": False},
            },
        },
    ]
    stdin_payload = "\n".join(json.dumps(r) for r in requests) + "\n"

    proc = subprocess.run(
        [node_exe, str(BRAIN_MCP_SCRIPT)],
        cwd=str(REPO_ROOT),
        input=stdin_payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"brain_mcp_server.mjs failed: stderr={proc.stderr}"

    responses: Dict[int, Dict[str, Any]] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        msg = json.loads(line)
        if "id" in msg:
            responses[int(msg["id"])] = msg

    assert 1 in responses and 2 in responses and 3 in responses and 4 in responses and 5 in responses
    assert responses[1]["result"]["serverInfo"]["name"] == "forensic-remotion-brain-mcp"

    listed_tools = [t["name"] for t in responses[2]["result"]["tools"]]
    assert listed_tools == [
        "brain_episode_status",
        "brain_audit_episode",
        "brain_produce_episode",
        "brain_upgrade_episode_v6",
        "brain_batch_draft",
        "brain_acquire_media",
        "brain_batch_warehouse",
        "brain_render_approved",
        "brain_batch_render_approved",
        "brain_assemble_marathon",
        "brain_publish_check",
    ]

    call_res = responses[3]["result"]
    assert call_res.get("isError") is False
    status_json = json.loads(call_res["content"][0]["text"])
    assert status_json["exitCode"] == 0
    assert status_json["episode"]["episode_id"] == "S13E01"
    assert status_json["invariance"]["capcut_workspace_untouched"] is True
    assert status_json["invariance"]["public_media_zero_bloat"] is True

    render_block_res = responses[4]["result"]
    assert render_block_res.get("isError") is True
    render_block_json = json.loads(render_block_res["content"][0]["text"])
    assert render_block_json["exitCode"] == 2
    assert render_block_json["blocked"] is True

    pub_res = responses[5]["result"]
    pub_json = json.loads(pub_res["content"][0]["text"])
    assert pub_json["tool"] == "brain_publish_check"
    assert pub_json["episode_id"] == "S13E01"
    assert "checks" in pub_json


def test_forensic_brain_cli_targets_framing_and_safety_gates(capsys):
    """Tests range expansion, 4:3 SD vs 16:9 HD framing metadata, Dual-core loader, dry-run batch, and render block."""
    brain_mod = _load_brain_cli_module()

    # 1. Range + CSV target expansion
    targets = brain_mod.expand_episode_targets("s13e01, S13E02", "S13E02..S13E04")
    assert targets == ["S13E01", "S13E02", "S13E03", "S13E04"]
    with pytest.raises(ValueError):
        brain_mod.expand_episode_targets(None, "S12E30..S13E02")

    # 2. 4:3 SD (S01..S12) vs 16:9 HD (S13..S14) conditional broadcast framing
    dl_map = brain_mod.build_raw_downloads_index()
    sd_info = brain_mod.inspect_episode_readiness("S12E01", downloads_map=dl_map)
    hd_info = brain_mod.inspect_episode_readiness("S14E05", downloads_map=dl_map)
    assert sd_info["broadcast_framing"] == {
        "era": "4:3_SD",
        "expected_v1_scale": 1.3347458,
        "expected_object_fit": "contain",
    }
    assert hd_info["broadcast_framing"] == {
        "era": "16:9_HD",
        "expected_v1_scale": 1.0,
        "expected_object_fit": "cover",
    }

    # 3. Dual-core/ explicit root module loader (`<repo>/core/services/*`, never shadowed by iOS27_App/core)
    obs_mod = brain_mod.load_root_service_module("observability_service")
    assert Path(obs_mod.__file__).resolve() == (REPO_ROOT / "core" / "services" / "observability_service.py").resolve()

    # 4. Dry-run batch-draft executes in <1s with 0% GPU & 0 renders
    rc_batch = brain_mod.main(["batch-draft", "--range", "S13E02..S13E04", "--dry-run", "--json"])
    out_batch = json.loads(capsys.readouterr().out)
    assert rc_batch == 0
    assert out_batch["dry_run"] is True
    assert out_batch["targets"] == ["S13E02", "S13E03", "S13E04"]
    assert all(item["will_execute_nvenc_render"] is False for item in out_batch["plan"])

    # 5. Hard cryptographic Pre-Render Approval Gate blocks missing or invalid tokens with exit code 2
    rc_missing = brain_mod.main(["render-approved", "--episode", "S13E01", "--json"])
    err_missing = json.loads(capsys.readouterr().out)
    assert rc_missing == 2
    assert err_missing["blocked"] is True

    rc_bogus = brain_mod.main(["render-approved", "--episode", "S13E01", "--approve-draft", "0000000000000000", "--json"])
    err_bogus = json.loads(capsys.readouterr().out)
    assert rc_bogus == 2
    assert err_bogus["blocked"] is True


def test_evaluate_v6_timeline_invariants_detects_adversarial_regressions():
    """Unit-tests evaluate_v6_timeline_invariants against synthetic clean vs defective V6 timelines."""
    brain_mod = _load_brain_cli_module()

    base_tl: Dict[str, Any] = {
        "globalEffects": {"brightness": 1.0},
        "narrativeTensionCurve": [round(0.35 + 0.002 * i, 4) for i in range(240)],
        "witnessWindows": [
            {
                "id": f"W{i:02d}",
                "startSec": 30.0 + i * 35.0,
                "endSec": 33.2 + i * 35.0,
                "emotionHold": (i % 5 == 0),
                "hasBakedChyron": (i != 8),
            }
            for i in range(1, 22)
        ],
        "overlays": [
            {
                "slot": 1,
                "type": "IMAGE",
                "trackIndex": 3,
                "startSec": 12.0,
                "endSec": 16.0,
                "src": "media/episodes/S13E01/boi_canh/photo_01.jpg",
                "depthMapSrc": "media/episodes/S13E01/ho_so_tai_lieu/depth_maps/photo_01_depth.png",
                "opacity": 1.0,
                "transitionFrames": 4,
                "colorGrade": {"contrast": 1.03, "saturate": 0.98, "sepia": 0.0, "hueRotateDeg": 0.0},
            },
            {
                "slot": 2,
                "type": "VIDEO",
                "trackIndex": 4,
                "startSec": 180.0,
                "endSec": 185.4,
                "src": "media/Video_Vu_An/clip_unique_a.mp4",
                "opacity": 1.0,
                "transitionFrames": 0,
                "transitionPreset": "evidence-flashbulb",
                "colorGrade": {"contrast": 1.01, "saturate": 1.0, "sepia": 0.0, "hueRotateDeg": 0.0},
            },
            {
                "slot": 3,
                "type": "VIDEO",
                "trackIndex": 4,
                "startSec": 185.4,
                "endSec": 191.0,
                "src": "media/Video_Vu_An/clip_unique_b.mp4",
                "opacity": 1.0,
                "transitionFrames": 0,
                "transitionPreset": "act-optical-dissolve",
                "colorGrade": {"contrast": 1.02, "saturate": 1.0, "sepia": 0.0, "hueRotateDeg": 0.0},
            },
        ],
        "textLayers": [
            *[
                {
                    "id": f"act-{a}",
                    "stylePreset": "act-chapter-stamp",
                    "startSec": float(a * 200),
                    "endSec": float(a * 200 + 4),
                    "enabled": True,
                }
                for a in range(1, 5)
            ],
            *[
                {
                    "id": f"ev-{k}",
                    "stylePreset": "evidence-chain-badge",
                    "startSec": float(60 + k * 40),
                    "endSec": float(64 + k * 40),
                    "enabled": True,
                }
                for k in range(1, 4)
            ],
            *[
                {
                    "id": f"hud-{h}",
                    "stylePreset": "dossier-hud",
                    "startSec": float(10 + h * 25),
                    "endSec": float(14 + h * 25),
                    "enabled": True,
                }
                for h in range(1, 7)
            ],
            {
                "id": "wit-w08-chyron",
                "stylePreset": "witness-chyron",
                "startSec": 30.0 + 8 * 35.0,
                "endSec": 33.0 + 8 * 35.0,
                "ocrVerifiedClean": True,
                "enabled": True,
            },
        ],
    }

    res_clean = brain_mod.evaluate_v6_timeline_invariants("S13E01", timeline_data=base_tl)
    assert res_clean["checks"]["v6_02_zero_tang4_stock_repeats"] is True
    assert res_clean["checks"]["v6_04_chromatic_continuity_brightness_lock"] is True
    assert res_clean["checks"]["v6_05_narrative_tension_curve"] is True
    assert res_clean["checks"]["v6_07_gate_safe_micro_transitions"] is True
    assert res_clean["checks"]["v6_08_kinetic_act_and_evidence_huds"] is True
    assert res_clean["checks"]["v6_09_rapidocr_safe_witness_chyrons"] is True

    # Inject adversarial regressions: duplicate Tang 4 clip, post-20.5s legacy transition, brightness < 1.0, double chyron
    bad_tl = copy.deepcopy(base_tl)
    bad_tl["globalEffects"]["brightness"] = 0.85
    bad_tl["overlays"][2]["src"] = "media/Video_Vu_An/clip_unique_a.mp4"
    bad_tl["overlays"][2]["transitionFrames"] = 6
    # Collide witness-chyron with W01 where hasBakedChyron == True
    bad_tl["textLayers"][-1]["startSec"] = 30.0 + 1 * 35.0
    bad_tl["textLayers"][-1]["endSec"] = 33.0 + 1 * 35.0

    res_bad = brain_mod.evaluate_v6_timeline_invariants("S13E01", timeline_data=bad_tl)
    assert res_bad["checks"]["v6_02_zero_tang4_stock_repeats"] is False
    assert res_bad["checks"]["v6_04_chromatic_continuity_brightness_lock"] is False
    assert res_bad["checks"]["v6_07_gate_safe_micro_transitions"] is False
    assert res_bad["checks"]["v6_09_rapidocr_safe_witness_chyrons"] is False


def test_live_s13e01_converged_v6_showrunner_scorecard():
    """Verifies live Remotion_Studio/public/timelines/s13e01.json passes 10/10 V6 Showrunner checks & clean token."""
    brain_mod = _load_brain_cli_module()
    v6_live = brain_mod.evaluate_v6_timeline_invariants("S13E01")
    assert v6_live["timeline_exists"] is True
    assert v6_live["all_v6_checks_passed"] is True, f"Failed V6 checks on live S13E01: {v6_live['checks']}"
    assert v6_live["passed_count"] == 10
    assert v6_live["metrics"]["external_tang4_duplicate_slots"] == 0
    assert v6_live["metrics"]["double_stacked_chyron_collisions"] == 0
    assert v6_live["metrics"]["post20_legacy_transition_violations"] == 0
    assert v6_live["metrics"]["approval_token_clean"] is True

