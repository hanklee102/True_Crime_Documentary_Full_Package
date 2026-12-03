#!/usr/bin/env python3
"""
tests/test_challenger_m2_ui_and_ledger.py

Adversarial Stress Test Suite for Milestone 2:
True Crime Observability UI, Air-Gap CDN Leak Defense, Generative UI Embed Cards,
Paula Zahn Virgin Pool & Cooldown Ledger Boundaries, and Thumbnail Concurrency.

Challenger: Empirical Challenger (critic, specialist)
Workspace: d:\\True_Crime_Documentary_Full_Package
"""

import concurrent.futures
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List

# Ensure workspace root is in sys.path
WORKSPACE_DIR = Path(__file__).resolve().parent.parent
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))

import pytest
from PIL import Image

from core.services.observability_service import ObservabilityService
from core.services.sidecar_observability_server import SidecarObservabilityServer


@pytest.fixture(scope="module")
def workspace_root() -> Path:
    return WORKSPACE_DIR


@pytest.fixture(scope="module")
def obs_service(workspace_root: Path) -> ObservabilityService:
    return ObservabilityService(workspace_root=workspace_root)


@pytest.fixture(scope="module")
def sidecar_server(workspace_root: Path):
    server = SidecarObservabilityServer(
        host="127.0.0.1", port=0, workspace_root=workspace_root, auto_port=True
    )
    server.start_background()
    yield server
    server.stop()


# =============================================================================
# OBJECTIVE 1: Air-Gap & Zero CDN Leak Verification
# =============================================================================
class TestAirGapAndZeroCDNLeak:
    """
    Adversarially validates that the entire UI bundle and generated embeds are
    strictly air-gapped with zero remote dependencies, CDNs, or external URLs.
    """

    BANNED_CDN_KEYWORDS = [
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "cdnjs.cloudflare.com",
        "cdnjs",
        "unpkg.com",
        "unpkg",
        "jsdelivr.net",
        "jsdelivr",
        "ajax.googleapis.com",
        "stackpath.bootstrapcdn.com",
        "bootstrap",
        "fontawesome",
        "use.fontawesome.com",
        "cdn.tailwindcss.com",
        "code.jquery.com",
    ]

    ALLOWED_SCHEMAS_AND_HOSTS = (
        "http://www.w3.org/2000/svg",
        "http://127.0.0.1",
        "http://localhost",
        "sidecar://",
    )

    def _extract_all_external_urls(self, text: str) -> List[str]:
        raw_urls = re.findall(r"https?://[^\s\"'<>]+", text)
        leaks = []
        for url in raw_urls:
            # Allow only strict namespace schemas or local loopback
            if any(url.startswith(allowed) for allowed in self.ALLOWED_SCHEMAS_AND_HOSTS):
                continue
            leaks.append(url)
        return leaks

    def test_airgap_index_html(self, workspace_root: Path):
        html_path = workspace_root / ".agents" / "sidecars" / "true-crime-observability" / "ui" / "index.html"
        assert html_path.exists(), f"Missing index.html at {html_path}"
        content = html_path.read_text(encoding="utf-8")

        # 1. Assert zero external URLs
        leaks = self._extract_all_external_urls(content)
        assert len(leaks) == 0, f"Found external URL leaks in index.html: {leaks}"

        # 2. Assert zero banned CDN keywords
        lower = content.lower()
        for cdn in self.BANNED_CDN_KEYWORDS:
            assert cdn not in lower, f"Banned CDN keyword '{cdn}' detected in index.html"

        # 3. Assert all script and link tags are strictly local/relative
        script_srcs = re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', content)
        for src in script_srcs:
            assert not src.startswith(("http://", "https://", "//")), f"Non-local script src: {src}"

        link_hrefs = re.findall(r'<link[^>]+href=["\']([^"\']+)["\']', content)
        for href in link_hrefs:
            assert not href.startswith(("http://", "https://", "//")), f"Non-local link href: {href}"

    def test_airgap_style_css(self, workspace_root: Path):
        css_path = workspace_root / ".agents" / "sidecars" / "true-crime-observability" / "ui" / "style.css"
        assert css_path.exists(), f"Missing style.css at {css_path}"
        content = css_path.read_text(encoding="utf-8")

        # 1. Zero external URLs
        leaks = self._extract_all_external_urls(content)
        assert len(leaks) == 0, f"Found external URL leaks in style.css: {leaks}"

        # 2. Zero @import or remote url() calls
        imports = re.findall(r"@import\s+[^;]+;", content, flags=re.IGNORECASE)
        assert len(imports) == 0, f"External @import detected in style.css: {imports}"

        urls = re.findall(r"url\s*\(([^)]+)\)", content, flags=re.IGNORECASE)
        for u in urls:
            cleaned = u.strip("\"' ")
            if cleaned.startswith("data:"):
                continue
            assert not cleaned.startswith(("http://", "https://", "//")), f"Remote url() found in CSS: {cleaned}"

        # 3. Zero CDN references
        lower = content.lower()
        for cdn in self.BANNED_CDN_KEYWORDS:
            assert cdn not in lower, f"Banned CDN keyword '{cdn}' in style.css"

    def test_airgap_app_js(self, workspace_root: Path):
        js_path = workspace_root / ".agents" / "sidecars" / "true-crime-observability" / "ui" / "app.js"
        assert js_path.exists(), f"Missing app.js at {js_path}"
        content = js_path.read_text(encoding="utf-8")

        # 1. Zero external URLs
        leaks = self._extract_all_external_urls(content)
        assert len(leaks) == 0, f"Found external URL leaks in app.js: {leaks}"

        # 2. Zero CDN references
        lower = content.lower()
        for cdn in self.BANNED_CDN_KEYWORDS:
            assert cdn not in lower, f"Banned CDN keyword '{cdn}' in app.js"

    def test_airgap_generated_embed_cards(self, obs_service: ObservabilityService, workspace_root: Path):
        # 1. Inspect existing artifact S14E01
        artifact_path = workspace_root / ".agents" / "artifacts" / "gate_audit_S14E01.html"
        if artifact_path.exists():
            content = artifact_path.read_text(encoding="utf-8")
            leaks = self._extract_all_external_urls(content)
            assert len(leaks) == 0, f"External URL leak in gate_audit_S14E01.html: {leaks}"
            for cdn in self.BANNED_CDN_KEYWORDS:
                assert cdn not in content.lower(), f"Banned CDN '{cdn}' in gate_audit_S14E01.html"

        # 2. Dynamically render S11E27 embed and assert zero leaks
        embed_s11 = obs_service.render_inline_gate_embed("S11E27")
        leaks_s11 = self._extract_all_external_urls(embed_s11)
        assert len(leaks_s11) == 0, f"External URL leak in S11E27 embed: {leaks_s11}"
        for cdn in self.BANNED_CDN_KEYWORDS:
            assert cdn not in embed_s11.lower(), f"Banned CDN '{cdn}' in S11E27 embed"


# =============================================================================
# OBJECTIVE 2: Generative UI Embed Card Constraints
# =============================================================================
class TestGenerativeUIEmbedCardConstraints:
    """
    Adversarially tests inline <agent-embed> card layout invariants:
    - Bounding height / max-height <= 500px (strict Antigravity 2.0 chat requirement)
    - Body background is transparent
    - System font stack usage without external fonts
    - Correct rendering under 0 failing gates vs all 8 failing gates
    """

    def test_embed_card_height_and_transparency_invariants(self, obs_service: ObservabilityService):
        for ep in ("S14E01", "S11E27"):
            html = obs_service.render_inline_gate_embed(ep)

            # Max-height verification
            max_height_match = re.search(r"max-height\s*:\s*(\d+)px", html)
            assert max_height_match is not None, f"max-height not found in embed for {ep}"
            max_height_val = int(max_height_match.group(1))
            assert max_height_val <= 500, (
                f"Embed card max-height {max_height_val}px exceeds 500px ceiling for {ep}!"
            )

            # Body background transparency
            assert re.search(r"body\s*\{[^}]*background\s*:\s*transparent", html) is not None, (
                f"Embed card body must have 'background: transparent' for host blending in {ep}"
            )

            # System font stack
            font_family_match = re.search(r"font-family\s*:\s*([^;]+);", html)
            assert font_family_match is not None, "font-family not specified in embed card"
            font_family = font_family_match.group(1)
            assert "-apple-system" in font_family or "system-ui" in font_family or "Segoe UI" in font_family, (
                f"Non-system font stack detected: {font_family}"
            )

            # Sidecar deep link presence
            assert f"sidecar://true-crime-observability/?episode={ep}" in html

    def test_embed_card_rendering_zero_failing_gates(self, obs_service: ObservabilityService):
        html = obs_service.render_inline_gate_embed("S14E01")

        # 1. Verdict is PASS
        assert "<span>PASS</span>" in html
        assert "(VETO)" not in html

        # 2. All 8 LED indicators are led-pass
        led_passes = re.findall(r'class="gate-pill\s+led-pass"', html)
        assert len(led_passes) == 8, f"Expected 8 led-pass pills for S14E01, got {len(led_passes)}"
        led_fails = re.findall(r'class="gate-pill\s+led-fail"', html)
        assert len(led_fails) == 0, f"Expected 0 led-fail pills for S14E01, got {len(led_fails)}"
        led_warns = re.findall(r'class="gate-pill\s+led-warn"', html)
        assert len(led_warns) == 0, f"Expected 0 led-warn pills for S14E01, got {len(led_warns)}"

        # 3. 100% verified seal notice is rendered
        assert "pass-box" in html
        assert "100% of 8 Quantitative Production Gates verified with SHA-256 seal" in html

        # 4. No action required tickets
        assert "ACTION REQUIRED" not in html

    def test_embed_card_rendering_all_eight_failing_gates(self, workspace_root: Path):
        """
        Adversarially synthesizes an episode with all 8 gates FAILING and verifies
        that the embed card reflects all 8 failures, exercises binary veto, displays
        the remediation ticket with copyable CLI command, and strictly maintains <= 500px height.
        """
        synth_ep_id = "SYNTH_FAIL_ALL_GATES"
        ep_dir = workspace_root / "episodes" / synth_ep_id
        audit_dir = ep_dir / "thanh_pham_kiem_dinh"
        audit_dir.mkdir(parents=True, exist_ok=True)

        synthetic_report = {
            "schema_version": "1.0.0",
            "episode_id": synth_ep_id,
            "draft_name": f"Forensic_Files_{synth_ep_id}_V4_Adversarial_Stress",
            "audit_timestamp": "2026-11-04T12:00:00Z",
            "final_verdict": "FAIL",
            "binary_veto_exercised": True,
            "gate_verdicts": {
                "gate_1_provenance": {"status": "FAIL", "violation": "Catastrophic pHash failure"},
                "gate_2_framing_and_audio": {"status": "FAIL", "violation": "Separate audio tracks"},
                "gate_3_pacing_and_timeline": {"status": "FAIL", "violation": "Stock video leak"},
                "gate_4_semantic_alignment": {"status": "FAIL", "violation": "Contradiction detected"},
                "gate_5_motion_dynamics": {"status": "FAIL", "violation": "Invalid zoom speed"},
                "gate_6_draft_integrity": {"status": "FAIL", "violation": "Corrupt draft"},
                "gate_7_canonical_8_folder_tree": {"status": "FAIL", "violation": "Missing photos"},
                "gate_8_youtube_packaging_and_seal": {"status": "FAIL", "violation": "Bad seal"},
            },
            "remediation_tickets": [
                {
                    "ticket_id": f"TICKET-{synth_ep_id}-G1",
                    "gate_failed": "gate_1_provenance",
                    "severity": "CRITICAL",
                    "violation_details": "pHash collision detected across 12 archival slots.",
                    "command": f"python scripts/harmonize_audio_and_script.py --episode {synth_ep_id}",
                }
            ],
        }

        report_file = audit_dir / "extended_8gate_audit_report.json"
        try:
            with open(report_file, "w", encoding="utf-8") as f:
                json.dump(synthetic_report, f, indent=2)

            obs = ObservabilityService(workspace_root=workspace_root)
            html = obs.render_inline_gate_embed(synth_ep_id)

            # 1. Verdict is FAIL with VETO
            assert "<span>FAIL</span>" in html
            assert "(VETO)" in html

            # 2. All 8 LED indicators are led-fail
            led_fails = re.findall(r'class="gate-pill\s+led-fail"', html)
            assert len(led_fails) == 8, f"Expected 8 led-fail pills, found {len(led_fails)}"
            led_passes = re.findall(r'class="gate-pill\s+led-pass"', html)
            assert len(led_passes) == 0, f"Expected 0 led-pass pills, found {len(led_passes)}"
            led_warns = re.findall(r'class="gate-pill\s+led-warn"', html)
            assert len(led_warns) == 0, f"Expected 0 led-warn pills, found {len(led_warns)}"

            # 3. Action Required ticket rendered
            assert "ticket-box" in html
            assert "ACTION REQUIRED" in html
            assert "gate_1_provenance" in html
            assert "pHash collision detected" in html

            # 4. Copy button present with CLI command
            assert "copy-btn" in html
            assert f"python scripts/harmonize_audio_and_script.py --episode {synth_ep_id}" in html

            # 5. Height ceiling <= 500px still maintained
            max_h = int(re.search(r"max-height\s*:\s*(\d+)px", html).group(1))
            assert max_h <= 500
        finally:
            # Clean up synthetic episode
            if report_file.exists():
                report_file.unlink()
            if audit_dir.exists():
                try:
                    audit_dir.rmdir()
                    ep_dir.rmdir()
                except OSError:
                    pass


# =============================================================================
# OBJECTIVE 3: Paula Zahn Virgin Pool & Cooldown Ledger Boundary Stress
# =============================================================================
class TestPaulaZahnLedgerBoundaries:
    """
    Stress-tests the Paula Zahn ledger aggregator across hostile edge cases:
    - Empty or missing ledger / source reports
    - 0 Virgin Pool availability (all episodes have usage_count >= 1)
    - All episodes in active cooldown (< 3 remaining marathon rounds)
    - Blocked unordered pairs {A, B} == {B, A} symmetry and anti-repeat enforcement
    - Malformed ledger entries and corrupt pair strings
    """

    def test_pz_ledger_empty_or_missing_files(self):
        with tempfile.TemporaryDirectory() as empty_dir:
            obs = ObservabilityService(workspace_root=Path(empty_dir))
            ledger = obs.get_paula_zahn_ledger()

            # Must return valid schema without crashing
            assert isinstance(ledger, dict)
            assert ledger["schema_version"] == "2.0.0"
            assert ledger["total_pool_size"] == 0
            assert ledger["virgin_pool_count"] == 0
            assert ledger["active_cooldown_count"] == 0
            assert ledger["locked_unordered_pairs_count"] == 0
            assert ledger["catalog"] == []

    def test_pz_ledger_zero_virgin_pool(self):
        """When all available episodes have usage_count >= 1, virgin_pool_count must be 0."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            pz_out = tmp_root / "output_paula_zahn_tail"
            pz_out.mkdir(parents=True, exist_ok=True)

            mock_episodes = [f"PZ_EP_{i:02d}" for i in range(1, 11)]
            usage_counts = {ep: i for i, ep in enumerate(mock_episodes, start=1)}

            ledger_data = {
                "episode_usage_counts": usage_counts,
                "locked_unordered_pairs": [],
                "allocations": {},
            }
            with open(pz_out / "paula_zahn_usage_ledger.json", "w", encoding="utf-8") as f:
                json.dump(ledger_data, f)

            obs = ObservabilityService(workspace_root=tmp_root)
            ledger = obs.get_paula_zahn_ledger()

            assert ledger["total_pool_size"] == 10
            assert ledger["virgin_pool_count"] == 0, "Virgin pool must be 0 when all episodes have usage > 0"
            for ep in ledger["catalog"]:
                assert ep["is_virgin"] is False
                assert ep["usage_count"] >= 1

    def test_pz_ledger_all_episodes_in_cooldown(self):
        """
        When all allocated episodes are within distance < 3 from the latest build,
        active_cooldown_count must match and cooldown_status must reflect remaining rounds.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            pz_out = tmp_root / "output_paula_zahn_tail"
            pz_out.mkdir(parents=True, exist_ok=True)

            # Two marathons allocating 4 distinct episodes
            # Marathon 0: PZ_01 + PZ_02 (allocated_at: 2026-11-01)
            # Marathon 1: PZ_03 + PZ_04 (allocated_at: 2026-11-02)
            # Total marathons: 2.
            # PZ_01, PZ_02: distance = (2-1) - 0 = 1 < 3 -> cooldown = 3 - 1 = 2 left
            # PZ_03, PZ_04: distance = (2-1) - 1 = 0 < 3 -> cooldown = 3 - 0 = 3 left
            allocations = {
                "MARATHON_01": {
                    "allocated_at": "2026-11-01T10:00:00Z",
                    "part_2_paula_zahn": "PZ_01",
                    "part_3_paula_zahn": "PZ_02",
                },
                "MARATHON_02": {
                    "allocated_at": "2026-11-02T10:00:00Z",
                    "part_2_paula_zahn": "PZ_03",
                    "part_3_paula_zahn": "PZ_04",
                },
            }
            usage_counts = {"PZ_01": 1, "PZ_02": 1, "PZ_03": 1, "PZ_04": 1}

            ledger_data = {
                "episode_usage_counts": usage_counts,
                "locked_unordered_pairs": ["PZ_01__PZ_02", "PZ_03__PZ_04"],
                "allocations": allocations,
            }
            with open(pz_out / "paula_zahn_usage_ledger.json", "w", encoding="utf-8") as f:
                json.dump(ledger_data, f)

            obs = ObservabilityService(workspace_root=tmp_root)
            ledger = obs.get_paula_zahn_ledger()

            assert ledger["total_pool_size"] == 4
            assert ledger["active_cooldown_count"] == 4, "All 4 episodes should be in cooldown"

            cat_map = {item["episode_code"]: item for item in ledger["catalog"]}
            assert cat_map["PZ_01"]["remaining_cooldown_rounds"] == 2
            assert cat_map["PZ_01"]["cooldown_status"] == "COOLDOWN (2 left)"
            assert cat_map["PZ_02"]["remaining_cooldown_rounds"] == 2

            assert cat_map["PZ_03"]["remaining_cooldown_rounds"] == 3
            assert cat_map["PZ_03"]["cooldown_status"] == "COOLDOWN (3 left)"
            assert cat_map["PZ_04"]["remaining_cooldown_rounds"] == 3

    def test_pz_ledger_cooldown_expiration_and_recovery(self):
        """
        When distance >= 3 builds have occurred since an episode's last allocation,
        it transitions to READY with remaining_cooldown_rounds == 0.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            pz_out = tmp_root / "output_paula_zahn_tail"
            pz_out.mkdir(parents=True, exist_ok=True)

            # Marathon 0 uses PZ_01, then Marathons 1, 2, 3 do NOT use PZ_01
            # Total marathons: 4. PZ_01 distance = (4-1) - 0 = 3 >= 3 -> READY!
            allocations = {
                "M_00": {"allocated_at": "2026-11-01T00:00:00Z", "part_2_paula_zahn": "PZ_01", "part_3_paula_zahn": "PZ_02"},
                "M_01": {"allocated_at": "2026-11-02T00:00:00Z", "part_2_paula_zahn": "PZ_03", "part_3_paula_zahn": "PZ_04"},
                "M_02": {"allocated_at": "2026-11-03T00:00:00Z", "part_2_paula_zahn": "PZ_05", "part_3_paula_zahn": "PZ_06"},
                "M_03": {"allocated_at": "2026-11-04T00:00:00Z", "part_2_paula_zahn": "PZ_07", "part_3_paula_zahn": "PZ_08"},
            }
            usage_counts = {f"PZ_{i:02d}": 1 for i in range(1, 9)}

            ledger_data = {
                "episode_usage_counts": usage_counts,
                "locked_unordered_pairs": [],
                "allocations": allocations,
            }
            with open(pz_out / "paula_zahn_usage_ledger.json", "w", encoding="utf-8") as f:
                json.dump(ledger_data, f)

            obs = ObservabilityService(workspace_root=tmp_root)
            ledger = obs.get_paula_zahn_ledger()

            cat_map = {item["episode_code"]: item for item in ledger["catalog"]}
            # PZ_01 and PZ_02 are now cooled down and READY
            assert cat_map["PZ_01"]["cooldown_status"] == "READY"
            assert cat_map["PZ_01"]["remaining_cooldown_rounds"] == 0
            assert cat_map["PZ_02"]["cooldown_status"] == "READY"
            assert cat_map["PZ_02"]["remaining_cooldown_rounds"] == 0

            # PZ_07 and PZ_08 (from M_03) are in active cooldown (distance 0 -> 3 left)
            assert cat_map["PZ_07"]["cooldown_status"] == "COOLDOWN (3 left)"

    def test_pz_ledger_unordered_pair_symmetry(self):
        """
        Adversarially asserts that if pair {A, B} is locked, the permutation {B, A}
        is strictly added to banned_permutations, preventing reversed re-use.
        """
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            pz_out = tmp_root / "output_paula_zahn_tail"
            pz_out.mkdir(parents=True, exist_ok=True)

            locked = ["PZ_A__PZ_B", "PZ_X__PZ_Y"]
            ledger_data = {
                "episode_usage_counts": {"PZ_A": 1, "PZ_B": 1, "PZ_X": 1, "PZ_Y": 1},
                "locked_unordered_pairs": locked,
                "allocations": {},
            }
            with open(pz_out / "paula_zahn_usage_ledger.json", "w", encoding="utf-8") as f:
                json.dump(ledger_data, f)

            obs = ObservabilityService(workspace_root=tmp_root)
            ledger = obs.get_paula_zahn_ledger()

            assert "PZ_B__PZ_A" in ledger["banned_permutations"]
            assert "PZ_Y__PZ_X" in ledger["banned_permutations"]
            assert len(ledger["banned_permutations"]) == 2

            # Verify that any set-equality check {A, B} == {B, A} succeeds
            for pair in locked:
                a, b = pair.split("__")
                assert set([a, b]) == set([b, a])

    def test_pz_ledger_malformed_pair_entries(self):
        """Adversarially injects corrupt strings into locked_unordered_pairs and verifies graceful handling."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            pz_out = tmp_root / "output_paula_zahn_tail"
            pz_out.mkdir(parents=True, exist_ok=True)

            malformed_locked = ["CORRUPT_PAIR_NO_DELIM", "", "A__B__C__D", "VALID__PAIR"]
            ledger_data = {
                "episode_usage_counts": {"A": 1, "B": 1, "VALID": 1, "PAIR": 1},
                "locked_unordered_pairs": malformed_locked,
                "allocations": {},
            }
            with open(pz_out / "paula_zahn_usage_ledger.json", "w", encoding="utf-8") as f:
                json.dump(ledger_data, f)

            obs = ObservabilityService(workspace_root=tmp_root)
            ledger = obs.get_paula_zahn_ledger()

            # Only "VALID__PAIR" has exactly 2 parts, so banned_permutations should have "PAIR__VALID"
            assert "PAIR__VALID" in ledger["banned_permutations"]
            assert len(ledger["banned_permutations"]) == 1


# =============================================================================
# OBJECTIVE 4: Thumbnail Cache Concurrency & Disk Pollution
# =============================================================================
class TestThumbnailCacheConcurrencyAndPollution:
    """
    Adversarially tests on-the-fly thumbnail generation and disk caching:
    - Missing files return 404 with zero disk cache pollution
    - Non-image files return 500 with zero cache creation
    - Corrupted image bytes return 500 without crashing server process
    - Zero-byte files return 500 without ZeroDivisionError
    - Path traversal attacks return 404/403
    - Cache key determinism and invalidation on mtime
    - High-concurrency request stress on single and multiple assets
    """

    def test_thumbnail_missing_file_returns_404(self, sidecar_server):
        port = sidecar_server.port
        url = f"http://127.0.0.1:{port}/media/thumb?path=episodes/S14E01/nan_nhan/non_existent_ghost_file.jpg"

        req = urllib.request.Request(url)
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(req)
        assert exc_info.value.code == 404

    def test_thumbnail_non_image_file_returns_500_no_pollution(self, sidecar_server, workspace_root: Path):
        port = sidecar_server.port
        text_file = workspace_root / ".agents" / "artifacts" / "test_fake_text.txt"
        text_file.write_text("This is not an image or video file.", encoding="utf-8")

        try:
            rel_path = f".agents/artifacts/{text_file.name}"
            url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w=160&h=90"

            req = urllib.request.Request(url)
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req)
            assert exc_info.value.code == 500

            # Verify no thumbnail cache entry was polluted
            thumb_cache_dir = workspace_root / ".agents" / "artifacts" / "thumb_cache"
            matching_thumbs = list(thumb_cache_dir.glob(f"*{text_file.stem}*"))
            assert len(matching_thumbs) == 0
        finally:
            if text_file.exists():
                text_file.unlink()

    def test_thumbnail_corrupted_image_returns_500_gracefully(self, sidecar_server, workspace_root: Path):
        port = sidecar_server.port
        corrupt_jpg = workspace_root / ".agents" / "artifacts" / "corrupt_garbage.jpg"
        # Write random binary garbage that violates JPEG spec
        corrupt_jpg.write_bytes(os.urandom(512))

        try:
            rel_path = f".agents/artifacts/{corrupt_jpg.name}"
            url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w=160&h=90"

            req = urllib.request.Request(url)
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req)
            assert exc_info.value.code == 500

            # Server must remain responsive after handling corrupt input
            health_url = f"http://127.0.0.1:{port}/api/health"
            with urllib.request.urlopen(health_url) as res:
                assert res.status == 200
        finally:
            if corrupt_jpg.exists():
                corrupt_jpg.unlink()

    def test_thumbnail_zero_byte_file_returns_500_no_crash(self, sidecar_server, workspace_root: Path):
        port = sidecar_server.port
        zero_file = workspace_root / ".agents" / "artifacts" / "zero_bytes.jpg"
        zero_file.write_bytes(b"")

        try:
            rel_path = f".agents/artifacts/{zero_file.name}"
            url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w=160&h=90"

            req = urllib.request.Request(url)
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req)
            assert exc_info.value.code == 500

            # Server remains healthy
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health") as res:
                assert res.status == 200
        finally:
            if zero_file.exists():
                zero_file.unlink()

    def test_thumbnail_path_traversal_blocked(self, sidecar_server):
        port = sidecar_server.port
        malicious_paths = [
            "../../Windows/System32/drivers/etc/hosts",
            "..\\..\\Windows\\win.ini",
            "/etc/passwd",
            "....//....//Windows//System32",
        ]
        for bad_path in malicious_paths:
            url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(bad_path)}&w=160&h=90"
            req = urllib.request.Request(url)
            with pytest.raises(urllib.error.HTTPError) as exc_info:
                urllib.request.urlopen(req)
            assert exc_info.value.code in (404, 403)

    def test_thumbnail_cache_determinism_and_invalidation(self, sidecar_server, workspace_root: Path):
        port = sidecar_server.port
        src_path = (
            workspace_root
            / "episodes"
            / "S14E01"
            / "nan_nhan"
            / "s14e01_case_31_christina_sanoubane_victim_smiling_portrait.jpg"
        )
        assert src_path.exists(), "Source image missing for test"

        rel_path = "episodes/S14E01/nan_nhan/s14e01_case_31_christina_sanoubane_victim_smiling_portrait.jpg"
        w, h = 240, 135

        # 1. Compute expected cache hash
        stat = src_path.stat()
        mtime = int(stat.st_mtime)
        resolved_path = src_path.resolve()
        expected_cache_id = hashlib.md5(f"{resolved_path}_{w}_{h}_{mtime}".encode("utf-8")).hexdigest()
        expected_cache_file = (
            workspace_root / ".agents" / "artifacts" / "thumb_cache" / f"{expected_cache_id}_{w}x{h}.jpg"
        )

        # 2. First request: generates cache
        url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w={w}&h={h}"
        with urllib.request.urlopen(url) as res:
            assert res.status == 200
            assert res.headers.get("Content-Type") == "image/jpeg"
            data1 = res.read()
            assert len(data1) > 0

        assert expected_cache_file.exists(), "Cache file was not created at expected deterministic path"

        # 3. Second request: hits disk cache
        with urllib.request.urlopen(url) as res:
            assert res.status == 200
            data2 = res.read()
            assert data1 == data2, "Subsequent request did not match disk cache byte-for-byte"

    def test_thumbnail_concurrency_stress_single_asset(self, sidecar_server, workspace_root: Path):
        """
        Launches 15 concurrent threads requesting the exact same thumbnail simultaneously.
        Verifies all threads receive HTTP 200 and valid image data without race corruption.
        """
        port = sidecar_server.port
        rel_path = "episodes/S14E01/nan_nhan/s14e01_case_32_christina_sanoubane_victim_family_portrait.jpg"
        w, h = 320, 180
        url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w={w}&h={h}"

        def fetch_thumb():
            with urllib.request.urlopen(url, timeout=5) as res:
                return res.status, len(res.read())

        with concurrent.futures.ThreadPoolExecutor(max_workers=15) as executor:
            futures = [executor.submit(fetch_thumb) for _ in range(15)]
            results = [f.result() for f in futures]

        for status, length in results:
            assert status == 200
            assert length > 1000

    def test_thumbnail_concurrency_stress_multi_asset(self, sidecar_server, workspace_root: Path):
        """
        Launches 12 concurrent requests across photos and cold open video clips simultaneously.
        """
        port = sidecar_server.port
        assets = [
            "episodes/S14E01/nan_nhan/s14e01_case_25_christina_sanoubane_oak_hill_cemetery_cedar_rapids.jpg",
            "episodes/S14E01/nan_nhan/s14e01_case_31_christina_sanoubane_victim_smiling_portrait.jpg",
            "episodes/S14E01/nan_nhan/s14e01_case_32_christina_sanoubane_victim_family_portrait.jpg",
            "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_00051_00072_1080p.mp4",
            "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_00549_00574_1080p.mp4",
            "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_06120_06156_1080p.mp4",
        ]

        def fetch_asset_thumb(rel_p):
            url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_p)}&w=200&h=112"
            with urllib.request.urlopen(url, timeout=8) as res:
                data = res.read()
                return res.status, len(data)

        # Dispatch 2 requests per asset across threads
        tasks = assets * 2
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as executor:
            futures = [executor.submit(fetch_asset_thumb, p) for p in tasks]
            results = [f.result() for f in futures]

        for status, length in results:
            assert status == 200
            assert length > 500

    def test_thumbnail_cold_cache_thundering_herd_concurrency(self, sidecar_server, workspace_root: Path):
        """
        Adversarially stress-tests cold-cache thundering herd:
        10 concurrent threads request the exact same uncached video thumbnail simultaneously.
        Exposes race condition where secondary threads observe partially written files or
        hit EOF prematurely, causing IncompleteRead on client sockets.
        """
        port = sidecar_server.port
        rel_path = "episodes/S14E01/cold_open/cold_open_v4_full16x9_01_00051_00072_1080p.mp4"
        # Unique dimension guaranteed to not exist in cache
        cold_w = int(time.time() * 1000) % 800 + 150
        cold_h = int(cold_w * 9 / 16)
        url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w={cold_w}&h={cold_h}"

        def fetch_cold_thumb():
            try:
                with urllib.request.urlopen(url, timeout=10) as res:
                    data = res.read()
                    return ("OK", res.status, len(data))
            except Exception as e:
                return ("FAIL", type(e).__name__, str(e))

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(fetch_cold_thumb) for _ in range(10)]
            results = [f.result() for f in futures]

        failures = [r for r in results if r[0] == "FAIL"]
        assert len(failures) == 0, (
            f"Cold-cache thundering herd race condition triggered: {len(failures)}/10 requests failed! "
            f"Errors: {failures}"
        )

    def test_thumbnail_malformed_dimensions_non_integer(self, sidecar_server):
        """
        Adversarially tests handling of non-integer 'w' or 'h' query parameters.
        Expects HTTP 400 Bad Request instead of unhandled ValueError socket termination.
        """
        port = sidecar_server.port
        rel_path = "episodes/S14E01/nan_nhan/s14e01_case_31_christina_sanoubane_victim_smiling_portrait.jpg"
        url = f"http://127.0.0.1:{port}/media/thumb?path={urllib.parse.quote(rel_path)}&w=abc&h=180"

        req = urllib.request.Request(url)
        try:
            with urllib.request.urlopen(req) as res:
                status = res.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        except Exception as exc:
            # If server crashes or disconnects without HTTP response
            pytest.fail(
                f"Server dropped connection on malformed dimension input instead of returning HTTP 400: {type(exc).__name__}: {exc}"
            )

        assert status == 400, f"Expected HTTP 400 for malformed dimension 'w=abc', got {status}"
