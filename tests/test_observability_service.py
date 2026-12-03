#!/usr/bin/env python3
"""
tests/test_observability_service.py

Unit and integration test suite for Milestone 2:
True Crime Production Observability Service & Sidecar Server Daemon.
Verifies REST APIs, HTTP 206 Range media streaming, thumbnail disk caching,
zero-CDN compliance, and chat-inline Generative UI embeds.
"""

import hashlib
import json
import os
import re
import socket
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# Ensure workspace root is in sys.path
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

import pytest

from core.services.observability_service import ObservabilityService
from core.services.sidecar_observability_server import SidecarObservabilityServer, parse_range_header



@pytest.fixture(scope="module")
def workspace_root():
    return Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def obs_service(workspace_root):
    return ObservabilityService(workspace_root=workspace_root)


@pytest.fixture(scope="module")
def sidecar_server(workspace_root):
    server = SidecarObservabilityServer(host="127.0.0.1", port=0, workspace_root=workspace_root, auto_port=True)
    server.start_background()
    yield server
    server.stop()


# -----------------------------------------------------------------------------
# 1. Episode List Aggregation
# -----------------------------------------------------------------------------
def test_episode_list_aggregation(obs_service):
    episodes = obs_service.get_episode_list()
    assert isinstance(episodes, list)
    assert len(episodes) >= 2, f"Expected at least 2 episodes, got {len(episodes)}"

    ep_ids = [ep["episode_id"] for ep in episodes]
    assert "S14E01" in ep_ids
    assert "S11E27" in ep_ids

    # Check schema of S14E01
    s14e01 = next(ep for ep in episodes if ep["episode_id"] == "S14E01")
    assert s14e01["final_verdict"] == "PASS"
    assert s14e01["binary_veto_exercised"] is False
    assert s14e01["total_photos"] >= 20
    assert s14e01["cold_open_clips_count"] >= 18


# -----------------------------------------------------------------------------
# 2. 8-Gate Audit Deep Dive
# -----------------------------------------------------------------------------
def test_8gate_audit_s14e01(obs_service):
    audit = obs_service.get_8gate_audit("S14E01")
    assert audit["episode_id"] == "S14E01"
    assert audit["final_verdict"] == "PASS"
    assert audit["binary_veto_exercised"] is False
    assert len(audit["gates"]) == 8

    # Verify each gate from Gate 1 to Gate 8
    for idx, gate in enumerate(audit["gates"], start=1):
        assert gate["gate_id"] == idx
        assert gate["status"] == "PASS"
        assert "name" in gate
        assert "description" in gate
        assert "metrics" in gate


def test_8gate_audit_invalid_episode(obs_service):
    audit = obs_service.get_8gate_audit("NON_EXISTENT_EP_99")
    assert audit["episode_id"] == "NON_EXISTENT_EP_99"
    assert audit["final_verdict"] == "ERROR"
    assert "error" in audit


# -----------------------------------------------------------------------------
# 3. 9-Folder Canonical Case Asset Inventory
# -----------------------------------------------------------------------------
def test_case_asset_inventory_s14e01(obs_service):
    inv = obs_service.get_case_asset_inventory("S14E01")
    assert inv["episode_id"] == "S14E01"
    assert inv["total_assets_count"] >= 100

    # Verify canonical folders
    quotas = inv["folder_quotas"]
    assert "nan_nhan" in quotas
    assert "hung_thu" in quotas
    assert "boi_canh" in quotas
    assert "chung_cu_phap_y" in quotas
    assert "nhan_chung_dieu_tra" in quotas
    assert "cold_open" in quotas
    assert "ho_so_tai_lieu" in quotas
    assert "thanh_pham_kiem_dinh" in quotas

    # All quotas passed for S14E01
    assert quotas["nan_nhan"]["passed"] is True
    assert quotas["hung_thu"]["passed"] is True
    assert quotas["cold_open"]["passed"] is True

    # 3-Badge Thumbnail Inspector
    thumb_info = inv["thumbnail_inspection"]
    assert thumb_info is not None
    assert thumb_info["present"] is True
    assert len(thumb_info["layers"]) == 5
    layer_names = [l["name"] for l in thumb_info["layers"]]
    assert any("Layer 0" in n for n in layer_names)
    assert any("Layer 2" in n for n in layer_names)

    # Forensic Disciplines classification
    disciplines = inv["forensic_disciplines"]
    assert len(disciplines) == 6
    assert any(len(items) > 0 for items in disciplines.values())


# -----------------------------------------------------------------------------
# 4. Paula Zahn Virgin Pool & Cooldown Ledger
# -----------------------------------------------------------------------------
def test_paula_zahn_ledger(obs_service):
    ledger = obs_service.get_paula_zahn_ledger()
    assert ledger["total_pool_size"] == 40
    assert ledger["virgin_pool_count"] >= 1
    assert ledger["locked_unordered_pairs_count"] >= 20
    assert len(ledger["banned_permutations"]) >= 20

    # Check catalog items
    catalog = ledger["catalog"]
    assert len(catalog) == 40
    sample = catalog[0]
    assert "episode_code" in sample
    assert "usage_count" in sample
    assert "cooldown_status" in sample
    assert "is_virgin" in sample


# -----------------------------------------------------------------------------
# 5. Remediation Command Routing & Subagent Overrides
# -----------------------------------------------------------------------------
def test_remediation_command_mapping_all_8_gates(obs_service):
    """
    Rigorously tests semantic skill and script routing for all 8 quantitative gates.
    Verifies that no gates are routed to invalid subagents or placeholder scripts.
    """
    expected_mappings = {
        "gate_1_provenance": {
            "subagent": "Subagent_1",
            "skill": "forensic-case-photo-harvester",
            "script": "audit_and_harvest_case_photos.py",
        },
        "gate_2_framing_and_audio": {
            "subagent": "Subagent_4",
            "skill": "forensic-capcut-draft-builder",
            "script": "build_and_export_capcut_draft.py",
        },
        "gate_3_pacing_and_timeline": {
            "subagent": "Subagent_3",
            "skill": "forensic-broll-footage-matcher",
            "script": "audit_and_match_broll_slots.py",
        },
        "gate_4_semantic_alignment": {
            "subagent": "Subagent_3",
            "skill": "forensic-broll-footage-matcher",
            "script": "audit_and_match_broll_slots.py",
        },
        "gate_5_motion_dynamics": {
            "subagent": "Subagent_3",
            "skill": "forensic-cold-open-extractor",
            "script": "extract_and_audit_cold_open.py",
        },
        "gate_6_draft_integrity": {
            "subagent": "Subagent_4",
            "skill": "forensic-capcut-draft-builder",
            "script": "build_and_export_capcut_draft.py",
        },
        "gate_7_canonical_8_folder_tree": {
            "subagent": "Subagent_1",
            "skill": "forensic-case-photo-harvester",
            "script": "audit_and_harvest_case_photos.py",
        },
        "gate_8_youtube_packaging_and_seal": {
            "subagent": "Subagent_4",
            "skill": "forensic-capcut-draft-builder",
            "script": "build_and_export_capcut_draft.py",
        },
    }

    for gate_key, expected in expected_mappings.items():
        cmd_info = obs_service.get_remediation_command(gate_key, "S14E01")
        assert cmd_info["subagent"] == expected["subagent"], f"Failed subagent for {gate_key}"
        assert cmd_info["skill"] == expected["skill"], f"Failed skill for {gate_key}"
        assert expected["script"] in cmd_info["command"], f"Failed script for {gate_key}"
        assert "--episode S14E01" in cmd_info["command"]

    # Specific flag validations
    g5 = obs_service.get_remediation_command("gate_5_motion_dynamics", "S14E01")
    assert "--veto-active-speakers" in g5["command"]

    g8 = obs_service.get_remediation_command("gate_8_youtube_packaging_and_seal", "S14E01")
    assert "--pkg" in g8["command"]


def test_remediation_command_subagent_overrides(obs_service):
    """
    Verifies that explicitly passed subagent parameters or specialized ticket keys
    override default routing without regressions.
    """
    # Gate 1 with portrait keyword -> Subagent 1 forensic-portrait-hunter
    g1_p = obs_service.get_remediation_command("gate_1_provenance_portrait", "S14E01")
    assert g1_p["subagent"] == "Subagent_1"
    assert g1_p["skill"] == "forensic-portrait-hunter"
    assert "hunt_and_verify_portraits.py" in g1_p["command"]

    # Gate 1 with Subagent 3 (cannibalized slots in overlay manifest)
    g1_s3 = obs_service.get_remediation_command("gate_1_provenance", "S14E01", subagent="Subagent_3")
    assert g1_s3["subagent"] == "Subagent_3"
    assert "audit_and_match_broll_slots.py" in g1_s3["command"]

    # Gate 2 with Subagent 2 (Music / Content ID copyright)
    g2_sub2 = obs_service.get_remediation_command("gate_2_framing_and_audio", "S14E01", subagent="Subagent_2")
    assert g2_sub2["subagent"] == "Subagent_2"
    assert g2_sub2["skill"] == "forensic-uvr5-music-copyright-cleaner"
    assert "clean_youtube_content_id_music.py" in g2_sub2["command"]

    # Gate 3 with Subagent 2 (Witness bounds & speech pacing)
    g3_sub2 = obs_service.get_remediation_command("gate_3_pacing_and_timeline", "S14E01", subagent="Subagent_2")
    assert g3_sub2["subagent"] == "Subagent_2"
    assert g3_sub2["skill"] == "forensic-audio-script-harmonizer"
    assert "harmonize_audio_and_script.py" in g3_sub2["command"]

    # Gate 4 with Subagent 2 (Speech-pause bounds)
    g4_sub2 = obs_service.get_remediation_command("gate_4_semantic_alignment", "S14E01", subagent="Subagent_2")
    assert g4_sub2["subagent"] == "Subagent_2"
    assert g4_sub2["skill"] == "forensic-audio-script-harmonizer"
    assert "harmonize_audio_and_script.py" in g4_sub2["command"]

    # Gate 5 with Subagent 4 (CapCut photo zoom keyframe builder)
    g5_sub4 = obs_service.get_remediation_command("gate_5_motion_dynamics", "S14E01", subagent="Subagent_4")
    assert g5_sub4["subagent"] == "Subagent_4"
    assert "build_and_export_capcut_draft.py" in g5_sub4["command"]

    # Gate 5 with Subagent 1 (Photo scarcity < 14 unique photos)
    g5_sub1 = obs_service.get_remediation_command("gate_5_motion_dynamics", "S14E01", subagent="Subagent_1")
    assert g5_sub1["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in g5_sub1["command"]

    # Gate 7 Portrait Collision -> Subagent 1 forensic-portrait-hunter
    g7_col = obs_service.get_remediation_command("gate_7_victim_suspect_identity_collision", "S14E01")
    assert g7_col["subagent"] == "Subagent_1"
    assert g7_col["skill"] == "forensic-portrait-hunter"
    assert "hunt_and_verify_portraits.py" in g7_col["command"]


def test_remediation_pacing_no_collision_with_gate_1(obs_service):
    """
    Guarantees 'pacing' string does NOT collide into Gate 1.
    """
    g_pacing = obs_service.get_remediation_command("pacing", "S14E01")
    assert g_pacing["subagent"] == "Subagent_3"
    assert "audit_and_match_broll_slots.py" in g_pacing["command"]
    assert "harmonize_audio_and_script.py" not in g_pacing["command"]

    g1 = obs_service.get_remediation_command("gate_1_provenance", "S14E01")
    assert g1["subagent"] == "Subagent_1"
    assert "harmonize_audio_and_script.py" not in g1["command"]

    # Critical anti-collision check: gate_1_pacing_check must route to Subagent_1, not Gate 3
    g1_pacing = obs_service.get_remediation_command("gate_1_pacing_check", "S14E01")
    assert g1_pacing["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in g1_pacing["command"]
    assert "audit_and_match_broll_slots.py" not in g1_pacing["command"]


def test_remediation_gate_number_regex_with_underscores(obs_service):
    r"""
    Validates that underscore-separated gate ticket names correctly extract the gate
    number via regex negative lookahead (?!\d) instead of failing on \b word boundary,
    preventing keyword collisions and unintended fallthroughs to Subagent_5.
    """
    # Gate 1 variations
    g1_prov = obs_service.get_remediation_command("gate_1_provenance", "S14E01")
    assert g1_prov["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in g1_prov["command"]

    g1_scarcity = obs_service.get_remediation_command("gate_1_photo_scarcity", "S14E01")
    assert g1_scarcity["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in g1_scarcity["command"]

    g1_pacing = obs_service.get_remediation_command("gate_1_pacing_check", "S14E01")
    assert g1_pacing["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in g1_pacing["command"]

    # Gate 2 variations
    g2_audio = obs_service.get_remediation_command("gate_2_audio_drift", "S14E01")
    assert g2_audio["subagent"] == "Subagent_4"

    # Gate 3 variations
    g3_pacing = obs_service.get_remediation_command("gate_3_pacing_and_timeline", "S14E01")
    assert g3_pacing["subagent"] in ("Subagent_2", "Subagent_3")

    # Gate 7 variations
    g7_scarcity = obs_service.get_remediation_command("gate_7_nan_nhan_scarcity", "S14E01")
    assert g7_scarcity["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in g7_scarcity["command"]




def test_remediation_execution_dispatch(obs_service):
    """
    Tests execute_remediation wrapper dispatch envelope.
    """
    exec_result = obs_service.execute_remediation("S14E01", "gate_7_canonical_8_folder_tree")
    assert exec_result["status"] == "DISPATCHED"
    assert exec_result["episode_id"] == "S14E01"
    assert exec_result["subagent"] == "Subagent_1"
    assert "audit_and_harvest_case_photos.py" in exec_result["command"]


# -----------------------------------------------------------------------------
# 6. Chat-Inline <agent-embed> Generation & Constraints
# -----------------------------------------------------------------------------
def test_inline_embed_rendering(obs_service, workspace_root):
    output_path = workspace_root / ".agents" / "artifacts" / "test_gate_audit_s14e01.html"
    html = obs_service.render_inline_gate_embed("S14E01", output_path=output_path)

    assert output_path.exists()
    assert "S14E01" in html
    assert "PASS" in html
    assert "sidecar://true-crime-observability/?episode=S14E01" in html

    # Strict Antigravity Inline Embed Constraints:
    # 1. Height constraint < 500px
    assert "max-height: 480px" in html or "max-height: 4" in html

    # 2. Transparent body
    assert "background: transparent" in html

    # 3. 0 External CDN script/style links
    assert "http://" not in html
    assert "https://" not in html
    assert "cdnjs" not in html
    assert "unpkg" not in html
    assert "fonts.googleapis" not in html


# -----------------------------------------------------------------------------
# 7. Sidecar Server REST API Endpoints
# -----------------------------------------------------------------------------
def test_sidecar_server_rest_api(sidecar_server):
    url = sidecar_server.get_url()

    # /api/health
    res = urllib.request.urlopen(f"{url}/api/health")
    assert res.status == 200
    health = json.loads(res.read().decode("utf-8"))
    assert health["status"] == "ok"
    assert health["service"] == "true-crime-observability"

    # /api/episodes
    res = urllib.request.urlopen(f"{url}/api/episodes")
    assert res.status == 200
    eps = json.loads(res.read().decode("utf-8"))
    assert eps["count"] >= 2

    # /api/audit/S14E01
    res = urllib.request.urlopen(f"{url}/api/audit/S14E01")
    assert res.status == 200
    audit = json.loads(res.read().decode("utf-8"))
    assert audit["episode_id"] == "S14E01"
    assert audit["final_verdict"] == "PASS"

    # /api/assets/S14E01
    res = urllib.request.urlopen(f"{url}/api/assets/S14E01")
    assert res.status == 200
    assets = json.loads(res.read().decode("utf-8"))
    assert assets["total_assets_count"] >= 100

    # /api/paula_zahn/ledger
    res = urllib.request.urlopen(f"{url}/api/paula_zahn/ledger")
    assert res.status == 200
    pz = json.loads(res.read().decode("utf-8"))
    assert pz["total_pool_size"] == 40

    # POST /api/remediate
    post_payload = json.dumps({"episode_id": "S14E01", "gate": "gate_1_provenance"}).encode("utf-8")
    req = urllib.request.Request(f"{url}/api/remediate", data=post_payload, headers={"Content-Type": "application/json"})
    res = urllib.request.urlopen(req)
    assert res.status == 200
    remed = json.loads(res.read().decode("utf-8"))
    assert remed["status"] == "DISPATCHED"
    assert "command" in remed


# -----------------------------------------------------------------------------
# 8. High-Performance HTTP 206 Partial Content (Range Requests)
# -----------------------------------------------------------------------------
def test_range_header_parser():
    file_size = 1000
    # bytes=0-99
    r1 = parse_range_header("bytes=0-99", file_size)
    assert r1 is not None and r1.start == 0 and r1.end == 99 and r1.length == 100

    # bytes=100-
    r2 = parse_range_header("bytes=100-", file_size)
    assert r2 is not None and r2.start == 100 and r2.end == 999 and r2.length == 900

    # bytes=-50 (last 50 bytes)
    r3 = parse_range_header("bytes=-50", file_size)
    assert r3 is not None and r3.start == 950 and r3.end == 999 and r3.length == 50

    # invalid range
    r4 = parse_range_header("bytes=2000-3000", file_size)
    assert r4 is None


def test_sidecar_server_range_requests_206(sidecar_server, workspace_root):
    url = sidecar_server.get_url()
    sample_video = "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_06120_06156_1080p.mp4"
    abs_path = workspace_root / sample_video
    assert abs_path.exists()
    total_size = abs_path.stat().st_size

    with open(abs_path, "rb") as f:
        full_content = f.read()

    # Request 1: bytes=0-99 (First 100 bytes)
    req = urllib.request.Request(f"{url}/media/stream?path={urllib.parse.quote(sample_video)}")
    req.add_header("Range", "bytes=0-99")
    res = urllib.request.urlopen(req)

    assert res.status == 206
    assert res.headers.get("Content-Range") == f"bytes 0-99/{total_size}"
    assert res.headers.get("Accept-Ranges") == "bytes"
    data = res.read()
    assert len(data) == 100
    assert data == full_content[0:100]

    # Request 2: bytes=500-799 (Middle 300 bytes)
    req2 = urllib.request.Request(f"{url}/media/stream?path={urllib.parse.quote(sample_video)}")
    req2.add_header("Range", "bytes=500-799")
    res2 = urllib.request.urlopen(req2)

    assert res2.status == 206
    assert res2.headers.get("Content-Range") == f"bytes 500-799/{total_size}"
    data2 = res2.read()
    assert len(data2) == 300
    assert data2 == full_content[500:800]

    # Request 3: Invalid Range -> 416
    req3 = urllib.request.Request(f"{url}/media/stream?path={urllib.parse.quote(sample_video)}")
    req3.add_header("Range", f"bytes={total_size + 1000}-{total_size + 2000}")
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(req3)
    assert exc_info.value.code == 416


# -----------------------------------------------------------------------------
# 9. Dynamic Thumbnail Generation & Disk Caching
# -----------------------------------------------------------------------------
def test_thumbnail_generation_and_caching(sidecar_server, workspace_root):
    url = sidecar_server.get_url()
    sample_img = "episodes/S14E01/nan_nhan/s14e01_case_31_christina_sanoubane_victim_smiling_portrait.jpg"

    thumb_url = f"{url}/media/thumb?path={urllib.parse.quote(sample_img)}&w=160&h=90"

    # Request 1: Fresh generation
    res1 = urllib.request.urlopen(thumb_url)
    assert res1.status == 200
    assert res1.headers.get("Content-Type") == "image/jpeg"
    data1 = res1.read()
    assert len(data1) > 500

    # Verify cache file exists on disk
    cache_dir = workspace_root / ".agents" / "artifacts" / "thumb_cache"
    cached_files = list(cache_dir.glob("*_160x90.jpg"))
    assert len(cached_files) >= 1

    # Request 2: Cached hit
    res2 = urllib.request.urlopen(thumb_url)
    assert res2.status == 200
    data2 = res2.read()
    assert data1 == data2

    # Video clip thumbnail extraction
    sample_video = "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_06120_06156_1080p.mp4"
    vid_thumb_url = f"{url}/media/thumb?path={urllib.parse.quote(sample_video)}&w=160&h=90"
    res_vid = urllib.request.urlopen(vid_thumb_url)
    assert res_vid.status == 200
    assert res_vid.headers.get("Content-Type") == "image/jpeg"
    vid_data = res_vid.read()
    assert len(vid_data) > 500


# -----------------------------------------------------------------------------
# 10. Offline Zero-CDN Compliance
# -----------------------------------------------------------------------------
def test_offline_zero_cdn_compliance(workspace_root):
    ui_dir = workspace_root / ".agents" / "sidecars" / "true-crime-observability" / "ui"
    html_file = ui_dir / "index.html"
    css_file = ui_dir / "style.css"
    js_file = ui_dir / "app.js"

    assert html_file.exists()
    assert css_file.exists()
    assert js_file.exists()

    html_content = html_file.read_text(encoding="utf-8")
    css_content = css_file.read_text(encoding="utf-8")

    # Assert no external scripts, styles or fonts
    for forbidden in ("fonts.googleapis.com", "cdnjs.cloudflare.com", "unpkg.com", "cdn.jsdelivr.net", "fontawesome"):
        assert forbidden not in html_content, f"Found forbidden CDN '{forbidden}' in index.html"
        assert forbidden not in css_content, f"Found forbidden CDN '{forbidden}' in style.css"

    # Assert system font stack used
    assert "-apple-system" in css_content or "BlinkMacSystemFont" in css_content


# -----------------------------------------------------------------------------
# 11. Sidecar Registration Manifest Schema
# -----------------------------------------------------------------------------
def test_sidecar_json_manifest(workspace_root):
    manifest_path = workspace_root / ".agents" / "sidecars" / "true-crime-observability" / "sidecar.json"
    assert manifest_path.exists()

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["id"] == "true-crime-observability"
    assert manifest["has_web_ui"] is True
    assert manifest["entrypoint"] == "ui/index.html"
    assert manifest["daemon_entrypoint"] == "core/services/sidecar_observability_server.py"
    assert "views" in manifest.get("ui_config", {})


# -----------------------------------------------------------------------------
# 12. Security: Path Traversal Protection
# -----------------------------------------------------------------------------
def test_media_stream_security_traversal_blocked(sidecar_server):
    url = sidecar_server.get_url()
    # Try traversing outside workspace
    malicious_paths = [
        "../../Windows/System32/drivers/etc/hosts",
        "..\\..\\Windows\\win.ini",
        "/etc/passwd",
    ]
    for p in malicious_paths:
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(f"{url}/media/stream?path={urllib.parse.quote(p)}")
        assert exc_info.value.code in (403, 404)


# -----------------------------------------------------------------------------
# 13. Static UI Assets Serving via HTTP Daemon
# -----------------------------------------------------------------------------
def test_static_ui_serving_via_server(sidecar_server):
    url = sidecar_server.get_url()

    # / -> index.html
    res_root = urllib.request.urlopen(f"{url}/")
    assert res_root.status == 200
    assert "text/html" in res_root.headers.get("Content-Type", "")
    html_body = res_root.read().decode("utf-8")
    assert "True Crime Production Observability" in html_body

    # /app.js
    res_js = urllib.request.urlopen(f"{url}/app.js")
    assert res_js.status == 200
    assert "javascript" in res_js.headers.get("Content-Type", "")

    # /style.css
    res_css = urllib.request.urlopen(f"{url}/style.css")
    assert res_css.status == 200
    assert "text/css" in res_css.headers.get("Content-Type", "")


def test_static_ui_security_traversal_blocked(sidecar_server):
    """Verify that path traversal and drive hopping attempts via static UI routes return 403 Forbidden."""
    traversal_vectors = [
        "/ui/../../../../AGENTS.md",
        "/ui/..\\..\\..\\..\\AGENTS.md",
        "/..\\..\\..\\..\\AGENTS.md",
        "/../../../../AGENTS.md",
        "/ui/C:/Windows/win.ini",
        "/ui/C:\\Windows\\win.ini",
        "/ui/%2e%2e/%2e%2e/AGENTS.md",
        "/ui/..%2f..%2fAGENTS.md",
    ]
    host, port = sidecar_server.host, sidecar_server.port
    for vec in traversal_vectors:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.connect((host, port))
            raw_req = f"GET {vec} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n"
            s.sendall(raw_req.encode("utf-8"))
            resp = s.recv(4096).decode("utf-8", errors="replace")
            status_line = resp.split("\r\n")[0]
            assert "403" in status_line or "404" in status_line, f"Traversal '{vec}' was not blocked: {status_line}"
            assert "True Crime Documentary CapCut V4 Production Rules" not in resp


def test_rfc7233_zero_byte_file_unsatisfiable_unit():
    """Verify RFC 7233 Section 4.4 compliance on 0-byte representations."""
    assert parse_range_header("bytes=0-10", 0) is None
    assert parse_range_header("bytes=0-", 0) is None
    assert parse_range_header("bytes=-50", 0) is None
    assert parse_range_header("bytes=0-0", 0) is None

