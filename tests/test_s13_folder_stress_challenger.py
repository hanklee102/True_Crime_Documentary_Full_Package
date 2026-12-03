"""
test_s13_folder_stress_challenger.py
====================================
Empirical Adversarial Challenge Test Harness for Milestone 2:
Forensic Files Season 13 Canonical 9-Folder Scaffolding & Path Resolution.

Sweeps:
1. Exact directory existence and read/write/exec permissions for all 50 episodes S13E01..S13E50 (450 subfolders).
2. Boundary & invalid inputs: S13E00, S13E51, S13E999, invalid_ep, empty string, None, whitespace, traversal.
3. Idempotency: re-running ensure_episode_structure must preserve existing files, hashes, and mtimes.
4. Concurrency: high-concurrency multi-threaded execution of ensure_episode_structure and path resolutions.
5. Path resolution & API contracts: get_subfolder, get_export_dir, and empirical check for resolve_subfolder.
6. Audit manifest integrity and cross-verification with physical filesystem state.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import pytest

# Ensure application core package is in sys.path
TESTS_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = TESTS_DIR.parent
APP_ROOT = WORKSPACE_ROOT / "Forensic_Files_iOS27_App"
EPISODES_ROOT = WORKSPACE_ROOT / "episodes"
AUDIT_JSON_PATH = EPISODES_ROOT / "s13_folder_verification_audit.json"

if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.adapters.episode_path_resolver import (
    SUBFOLDERS,
    EVIDENCE_PHOTO_SUBFOLDERS,
    EpisodePathResolver,
    normalize_episode_code,
)


@pytest.fixture(scope="module")
def resolver() -> EpisodePathResolver:
    return EpisodePathResolver(workspace_root=WORKSPACE_ROOT, prefer_canonical=True)


# =====================================================================
# 1. 50 EPISODES DIRECTORY EXISTENCE, 9 SUBFOLDERS & PERMISSIONS SWEEP
# =====================================================================

class TestS13EpisodeDirectorySweep:
    """Sweeps all 50 Season 13 episodes (S13E01..S13E50) for exact structure and permissions."""

    @pytest.mark.parametrize("ep_num", list(range(1, 51)))
    def test_episode_root_exists_and_permissions(self, resolver: EpisodePathResolver, ep_num: int):
        ep_code = f"S13E{ep_num:02d}"
        ep_root = resolver.get_episode_root(ep_code)

        # 1. Physical existence
        assert ep_root.exists(), f"Episode directory does not exist: {ep_root}"
        assert ep_root.is_dir(), f"Episode path is not a directory: {ep_root}"

        # 2. Permissions: Read, Write, Execute/Traverse
        assert os.access(ep_root, os.R_OK), f"Read permission denied on {ep_root}"
        assert os.access(ep_root, os.W_OK), f"Write permission denied on {ep_root}"
        assert os.access(ep_root, os.X_OK), f"Execution/traverse permission denied on {ep_root}"

    @pytest.mark.parametrize("ep_num", list(range(1, 51)))
    def test_episode_all_9_subfolders_exist_and_permissions(self, resolver: EpisodePathResolver, ep_num: int):
        ep_code = f"S13E{ep_num:02d}"
        ep_root = resolver.get_episode_root(ep_code)

        assert len(SUBFOLDERS) == 9
        for sub in SUBFOLDERS:
            sub_dir = ep_root / sub
            assert sub_dir.exists(), f"Subfolder '{sub}' missing in {ep_code} at {sub_dir}"
            assert sub_dir.is_dir(), f"Subfolder '{sub}' in {ep_code} is not a directory: {sub_dir}"

            # Permissions
            assert os.access(sub_dir, os.R_OK), f"Read permission denied on {sub_dir}"
            assert os.access(sub_dir, os.W_OK), f"Write permission denied on {sub_dir}"
            assert os.access(sub_dir, os.X_OK), f"Traverse permission denied on {sub_dir}"

    def test_no_extra_unexpected_items_in_s13_folders(self, resolver: EpisodePathResolver):
        """Verifies that none of the 50 episodes have rogue or unapproved subdirectories."""
        expected_subs = set(SUBFOLDERS)
        for ep_num in range(1, 51):
            ep_code = f"S13E{ep_num:02d}"
            ep_root = resolver.get_episode_root(ep_code)
            actual_subdirs = {d.name for d in ep_root.iterdir() if d.is_dir()}
            extra = actual_subdirs - expected_subs
            assert len(extra) == 0, f"Unexpected extra subdirectories in {ep_code}: {extra}"

    def test_write_and_read_canary_in_sample_subfolders(self, resolver: EpisodePathResolver):
        """Actively writes, reads, and deletes a canary file in sample S13 subfolders to prove filesystem writeability."""
        sample_episodes = ["S13E01", "S13E25", "S13E50"]
        for ep_code in sample_episodes:
            for sub in ("nan_nhan", "ho_so_tai_lieu", "video_xuat"):
                sub_dir = resolver.get_subfolder(ep_code, sub)
                canary_file = sub_dir / f"_challenger_probe_{sub}.tmp"
                payload = f"Empirical Challenger Canary Probe {ep_code} {sub}".encode("utf-8")
                try:
                    canary_file.write_bytes(payload)
                    assert canary_file.exists()
                    assert canary_file.read_bytes() == payload
                finally:
                    if canary_file.exists():
                        canary_file.unlink()


# =====================================================================
# 2. BOUNDARY & INVALID INPUT TESTS
# =====================================================================

class TestBoundaryAndInvalidInputs:
    """Stress tests boundary conditions, non-existent episodes, and malformed inputs."""

    def test_boundary_episodes_do_not_exist_on_disk(self, resolver: EpisodePathResolver):
        """Verifies boundary episodes S13E00, S13E51, S13E999 do not exist on disk."""
        boundary_eps = ["S13E00", "S13E51", "S13E999", "S00E00", "S99E99"]
        for bad_ep in boundary_eps:
            bad_root = resolver.get_episode_root(bad_ep)
            assert not bad_root.exists(), f"Boundary non-existent episode path should NOT exist on disk: {bad_root}"

    def test_invalid_string_episodes_do_not_exist_on_disk(self, resolver: EpisodePathResolver):
        """Arbitrary invalid episode names must not exist on disk."""
        invalid_names = ["invalid_ep", "unknown_case", "S13E_INVALID"]
        for inv in invalid_names:
            root = resolver.get_episode_root(inv)
            assert not root.exists(), f"Invalid episode path should not exist on disk: {root}"

    def test_empty_string_and_none_input_raises_value_error(self, resolver: EpisodePathResolver):
        """Empty string, whitespace, and None must raise ValueError in get_episode_root."""
        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.get_episode_root("")

        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.get_episode_root(None)  # type: ignore

        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.get_episode_root("   ")

        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.get_episode_root("\t\n")

    def test_ensure_episode_structure_empty_or_none_raises_value_error(self, resolver: EpisodePathResolver):
        """ensure_episode_structure must reject empty string or None without modifying disk."""
        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.ensure_episode_structure("")

        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.ensure_episode_structure(None)  # type: ignore

        with pytest.raises(ValueError, match="cannot be empty"):
            resolver.ensure_episode_structure("   ")

    def test_invalid_subfolder_name_raises_value_error(self, resolver: EpisodePathResolver):
        """get_subfolder strictly validates subfolder name against allowed SUBFOLDERS."""
        with pytest.raises(ValueError, match="Invalid subfolder"):
            resolver.get_subfolder("S13E01", "invalid_subfolder")

        with pytest.raises(ValueError, match="Invalid subfolder"):
            resolver.get_subfolder("S13E01", "NAN_NHAN")  # uppercase not allowed

        with pytest.raises(ValueError, match="Invalid subfolder"):
            resolver.get_subfolder("S13E01", "nan_nhan/")  # trailing slash not allowed

        with pytest.raises(ValueError, match="Invalid subfolder"):
            resolver.get_subfolder("S13E01", "../..")  # path traversal not allowed

        with pytest.raises(ValueError, match="Invalid subfolder"):
            resolver.get_subfolder("S13E01", "")


# =====================================================================
# 3. PATH RESOLUTION & INTERFACE CONTRACTS
# =====================================================================

class TestPathResolutionAndInterfaceContracts:
    """Verifies get_subfolder, get_export_dir, and probes resolve_subfolder."""

    def test_get_subfolder_returns_real_existing_paths(self, resolver: EpisodePathResolver):
        """get_subfolder returns existing Path for all 9 subfolders in S13 episodes."""
        for ep_num in [1, 10, 25, 50]:
            ep_code = f"S13E{ep_num:02d}"
            ep_root = resolver.get_episode_root(ep_code)
            for sub in SUBFOLDERS:
                sub_path = resolver.get_subfolder(ep_code, sub)
                assert sub_path == ep_root / sub
                assert sub_path.exists()
                assert sub_path.is_dir()

    def test_get_export_dir_returns_real_existing_path(self, resolver: EpisodePathResolver):
        """get_export_dir returns existing video_xuat Path for S13 episodes."""
        for ep_num in [1, 20, 35, 50]:
            ep_code = f"S13E{ep_num:02d}"
            ep_root = resolver.get_episode_root(ep_code)
            export_dir = resolver.get_export_dir(ep_code)
            assert export_dir == ep_root / "video_xuat"
            assert export_dir.exists()
            assert export_dir.is_dir()

    def test_resolve_subfolder_empirical_check(self, resolver: EpisodePathResolver):
        """
        EMPIRICAL CHALLENGE FINDING:
        The mission task requested verifying `resolve_subfolder`.
        This test checks whether `resolve_subfolder` exists on `EpisodePathResolver`.
        Empirical observation: EpisodePathResolver does NOT implement `resolve_subfolder`.
        Instead, the canonical API is `get_subfolder(episode_id, subfolder) -> Path`.
        """
        has_resolve_subfolder = hasattr(resolver, "resolve_subfolder")
        if not has_resolve_subfolder:
            # We document that calling resolve_subfolder raises AttributeError
            with pytest.raises(AttributeError):
                getattr(resolver, "resolve_subfolder")("S13E01", "nan_nhan")
        else:
            # If ever implemented in the future, it must return an existing path
            p = getattr(resolver, "resolve_subfolder")("S13E01", "nan_nhan")
            assert p is not None
            assert Path(p).exists()


# =====================================================================
# 4. IDEMPOTENCY & NON-DESTRUCTIVE INTEGRITY TESTS
# =====================================================================

class TestIdempotencyAndNonDestructiveIntegrity:
    """Verifies that re-running ensure_episode_structure never overwrites, wipes, or mutates files."""

    def test_idempotency_preserves_existing_files_and_hashes(self, tmp_path: Path):
        """Creates an episode structure with canary files, re-runs ensure_episode_structure 50 times, verifies files intact."""
        test_resolver = EpisodePathResolver(workspace_root=tmp_path, prefer_canonical=True)
        ep_code = "S13E88"

        # 1. Initial creation
        ep_root = test_resolver.ensure_episode_structure(ep_code)
        assert ep_root.is_dir()

        # 2. Plant canary files with known content in multiple subfolders
        canary_data: Dict[Path, Tuple[bytes, str, float]] = {}
        for sub in ("nan_nhan", "ho_so_tai_lieu", "video_xuat"):
            sub_dir = ep_root / sub
            file_path = sub_dir / f"canary_evidence_{sub}.bin"
            payload = f"CRITICAL CANARY PAYLOAD FOR {sub} - {time.time()}".encode("utf-8")
            file_path.write_bytes(payload)
            sha = hashlib.sha256(payload).hexdigest()
            mtime = os.stat(file_path).st_mtime
            canary_data[file_path] = (payload, sha, mtime)

        # 3. Repeatedly re-run ensure_episode_structure 50 times
        for _ in range(50):
            res_root = test_resolver.ensure_episode_structure(ep_code)
            assert res_root == ep_root

        # 4. Verify all canary files are completely untouched
        for fpath, (expected_bytes, expected_sha, expected_mtime) in canary_data.items():
            assert fpath.exists(), f"Canary file was deleted by ensure_episode_structure: {fpath}"
            assert fpath.is_file()
            actual_bytes = fpath.read_bytes()
            assert actual_bytes == expected_bytes, f"Canary payload mutated in {fpath}"
            actual_sha = hashlib.sha256(actual_bytes).hexdigest()
            assert actual_sha == expected_sha, f"SHA-256 hash mismatch on canary: {fpath}"
            actual_mtime = os.stat(fpath).st_mtime
            assert actual_mtime == expected_mtime, f"mtime was updated when it should be untouched: {fpath}"

    def test_idempotency_on_real_s13_episodes(self, resolver: EpisodePathResolver):
        """Re-running ensure_episode_structure on real S13 episode directory completes cleanly without error."""
        ep_root = resolver.ensure_episode_structure("S13E01")
        assert ep_root.is_dir()
        for sub in SUBFOLDERS:
            assert (ep_root / sub).is_dir()


# =====================================================================
# 5. CONCURRENCY & THREAD-SAFETY STRESS TESTS
# =====================================================================

class TestConcurrencyAndThreadSafety:
    """Stress tests EpisodePathResolver under multi-threaded concurrency."""

    def test_concurrent_ensure_episode_structure(self, tmp_path: Path):
        """Simulates 16 concurrent threads executing ensure_episode_structure on the same episode."""
        test_resolver = EpisodePathResolver(workspace_root=tmp_path, prefer_canonical=True)
        ep_code = "S13E77"

        errors: List[str] = []

        def worker(thread_idx: int) -> None:
            try:
                for _ in range(10):
                    ep_root = test_resolver.ensure_episode_structure(ep_code)
                    assert ep_root.is_dir()
            except Exception as e:
                errors.append(f"Thread {thread_idx} failed: {e}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as executor:
            futures = [executor.submit(worker, i) for i in range(16)]
            concurrent.futures.wait(futures)

        assert len(errors) == 0, f"Concurrent ensure_episode_structure encountered errors: {errors}"
        ep_root = test_resolver.get_episode_root(ep_code)
        for sub in SUBFOLDERS:
            assert (ep_root / sub).is_dir()

    def test_concurrent_sweep_across_all_50_s13_episodes(self, resolver: EpisodePathResolver):
        """Simulates 25 concurrent threads querying paths across all 50 S13 episodes."""
        errors: List[str] = []

        def worker(thread_idx: int) -> None:
            try:
                for i in range(1, 51):
                    ep_code = f"S13E{i:02d}"
                    root = resolver.get_episode_root(ep_code)
                    assert root.exists()
                    for sub in SUBFOLDERS:
                        sub_path = resolver.get_subfolder(ep_code, sub)
                        assert sub_path.exists()
                    exp = resolver.get_export_dir(ep_code)
                    assert exp.exists()
            except Exception as e:
                errors.append(f"Thread {thread_idx} failed: {e}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=25) as executor:
            futures = [executor.submit(worker, i) for i in range(25)]
            concurrent.futures.wait(futures)

        assert len(errors) == 0, f"Concurrent S13 sweep encountered errors: {errors}"


# =====================================================================
# 6. NTFS CASE SENSITIVITY & NORMALIZATION
# =====================================================================

class TestNTFSCaseSensitivityAndNormalization:
    """Tests case normalization and NTFS path handling."""

    def test_s13_casing_variants_resolve_to_same_canonical_path(self, resolver: EpisodePathResolver):
        """Various casing and formatting variants must resolve to the identical canonical path."""
        for ep_num in [1, 15, 30, 45, 50]:
            canonical_root = EPISODES_ROOT / f"S13E{ep_num:02d}"
            variants = [
                f"S13E{ep_num:02d}",
                f"s13e{ep_num:02d}",
                f"S13e{ep_num:02d}",
                f"s13E{ep_num:02d}",
                f"s13e{ep_num}",
                f"S13E{ep_num}",
                f"s13e{ep_num:03d}",
                f"Season 13 Episode {ep_num}",
                f"season 13, episode {ep_num}",
                f"13x{ep_num:02d}",
                f"13x{ep_num}",
            ]
            for v in variants:
                resolved = resolver.get_episode_root(v)
                assert resolved == canonical_root, f"Variant {v!r} resolved to {resolved}, expected {canonical_root}"

    def test_alias_frozen_assets_resolves_to_s13e01(self, resolver: EpisodePathResolver):
        """Alias 'frozen_assets' maps to S13E01."""
        up, low = normalize_episode_code("frozen_assets")
        assert up == "S13E01"
        assert low == "s13e01"
        root = resolver.get_episode_root("frozen_assets")
        assert root == EPISODES_ROOT / "S13E01"
        assert root.exists()


# =====================================================================
# 7. AUDIT MANIFEST INTEGRITY & PHYSICAL SYNCHRONIZATION
# =====================================================================

class TestAuditManifestIntegrity:
    """Cross-validates the audit manifest episodes/s13_folder_verification_audit.json with disk."""

    def test_audit_manifest_matches_physical_disk(self):
        assert AUDIT_JSON_PATH.is_file(), f"Audit manifest file missing: {AUDIT_JSON_PATH}"

        with open(AUDIT_JSON_PATH, "r", encoding="utf-8") as f:
            audit = json.load(f)

        assert audit["success"] is True
        assert audit["season"] == 13
        assert audit["total_episodes_planned"] == 50
        assert audit["total_episodes_verified"] == 50
        assert audit["total_subfolders_expected"] == 450
        assert audit["total_subfolders_verified"] == 450
        assert audit["missing_subfolders_count"] == 0

        episodes = audit["episodes"]
        assert len(episodes) == 50

        # Cross-verify every single entry in audit against physical disk
        for i in range(1, 51):
            ep_code = f"S13E{i:02d}"
            assert ep_code in episodes, f"{ep_code} missing in audit manifest"
            ep_info = episodes[ep_code]
            assert ep_info["status"] == "VERIFIED"
            assert ep_info["root_exists"] is True
            assert ep_info["subfolders_count"] == 9
            assert ep_info["missing_subfolders"] == []
            assert ep_info["extra_subfolders"] == []

            # Physical disk check
            canon_dir = Path(ep_info["canonical_path"])
            assert canon_dir.is_dir()
            for sub in SUBFOLDERS:
                sub_path = canon_dir / sub
                assert sub_path.is_dir()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
