"""
tests/test_challenger_m3_concurrency_and_boundaries.py
======================================================
Empirical Adversarial Stress-Test Suite for Milestone 3:
1. Concurrency Locks & Race Conditions:
   - Concurrent lock acquisitions on the same episode (TOCTOU mutual exclusion & WinError 5)
   - Stale lock automatic reclamation (dead PID, expired timestamp > 3600s, corrupt JSON)
   - Hard concurrency limit enforcement (MAX_WORKERS = 2) under 10-worker parallel barrage
2. Subagent Write Boundary Enforcement & Sandbox Escapes:
   - Direct relative unauthorized write attempts across Subagents 1..5
   - Path traversal exploits (.. escape sequences bypassing forbidden rules)
   - Windows drive letter case-sensitivity (d: vs D: root prefix mismatches)
3. State Machine Fuzzing & Concurrency Resilience:
   - Illegal state transitions (DELIVERED -> QUEUED backward transition)
   - Malformed/fuzzed state types (strings, invalid enums, None)
   - Concurrent ledger state updates (os.replace atomic commit collisions)
"""

from __future__ import annotations

import concurrent.futures
import datetime
import json
import os
import shutil
import tempfile
import time
from typing import Any, Dict, List

import pytest

from core.automation.job_queue import (
    JobQueueManager,
    JobState,
    MAX_WORKERS,
    STALE_LOCK_TIMEOUT_SECONDS,
)
from core.subagents.subagent_configs import (
    WORKSPACE_ROOT,
    is_write_allowed_for_subagent,
    load_subagent_manifest,
)


# ==============================================================================
# SECTION 1: Concurrency Locks & Race Conditions
# ==============================================================================

def test_stale_lock_recovery_dead_pid():
    """Verifies that a lock owned by a non-existent/dead PID is automatically reclaimed."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir)

        ep_id = "EP_DEAD_PID"
        lock_path = mgr.get_lock_path(ep_id)
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)

        # Inject dead PID (99999999)
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({
                "pid": 99999999,
                "worker_id": "dead_worker",
                "stage": "NIGHT_IN_PROGRESS",
                "acquired_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }, f)

        is_locked, is_stale, lock_data = mgr.inspect_lock(ep_id)
        assert is_locked is True, "Expected lock file to be detected"
        assert is_stale is True, "Expected lock with dead PID to be marked stale"

        # Reclamation by new worker
        acquired = mgr.acquire_lock(ep_id, worker_id="reclaimer_worker", stage="NIGHT_IN_PROGRESS")
        assert acquired is True, "Expected new worker to successfully reclaim stale lock"

        _, is_stale_after, new_data = mgr.inspect_lock(ep_id)
        assert is_stale_after is False
        assert new_data["worker_id"] == "reclaimer_worker"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_stale_lock_recovery_expired_timestamp():
    """Verifies that a lock older than STALE_LOCK_TIMEOUT_SECONDS is automatically reclaimed."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(
            ledger_path=ledger_path,
            episodes_dir=episodes_dir,
            stale_timeout_sec=3600.0,
        )

        ep_id = "EP_EXPIRED_TIMESTAMP"
        lock_path = mgr.get_lock_path(ep_id)
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)

        # 7200 seconds ago (> 3600s timeout)
        expired_time = (
            datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=7200)
        ).isoformat()

        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump({
                "pid": os.getpid(),  # Alive PID, but expired timestamp
                "worker_id": "expired_worker",
                "stage": "STAGE",
                "acquired_at": expired_time,
            }, f)

        is_locked, is_stale, _ = mgr.inspect_lock(ep_id)
        assert is_locked is True
        assert is_stale is True, "Lock older than 3600s must be marked stale"

        acquired = mgr.acquire_lock(ep_id, worker_id="fresh_worker", stage="STAGE")
        assert acquired is True, "Fresh worker must reclaim lock with expired timestamp"

        _, is_stale_after, new_data = mgr.inspect_lock(ep_id)
        assert is_stale_after is False
        assert new_data["worker_id"] == "fresh_worker"
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_stale_lock_recovery_corrupted_json():
    """Verifies that a malformed or 0-byte lock file is treated as stale and reclaimed."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir)

        ep_id = "EP_CORRUPT_LOCK"
        lock_path = mgr.get_lock_path(ep_id)
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)

        # 1. Zero-byte lock file
        with open(lock_path, "w", encoding="utf-8") as f:
            pass

        is_locked, is_stale, _ = mgr.inspect_lock(ep_id)
        assert is_locked is True
        assert is_stale is True
        assert mgr.acquire_lock(ep_id, "worker_z", "STAGE") is True

        # 2. Corrupted content
        with open(lock_path, "w", encoding="utf-8") as f:
            f.write("{malformed json:::!!@@")

        is_locked, is_stale, _ = mgr.inspect_lock(ep_id)
        assert is_locked is True
        assert is_stale is True
        assert mgr.acquire_lock(ep_id, "worker_c", "STAGE") is True
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_concurrent_lock_acquisition_same_episode():
    """
    STRESS TEST: Launches 10 concurrent threads attempting to acquire .lock on the SAME episode.
    Requirement: Strictly AT MOST 1 worker must acquire the lock; all other workers must receive False.
    Failure mode checked: Check-then-act race conditions (TOCTOU) where multiple workers succeed,
    or Windows file collision errors (WinError 5 Access Denied).
    """
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir, max_workers=2)

        ep_id = "EP_CONCURRENT_RACE"

        def attempt_acquire(worker_idx: int) -> bool:
            return mgr.acquire_lock(ep_id, worker_id=f"worker_{worker_idx}", stage="NIGHT_IN_PROGRESS")

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(attempt_acquire, i) for i in range(10)]
            results = [f.result() for f in futures]

        success_count = sum(1 for r in results if r is True)
        # In a thread-safe system with mutual exclusion, exactly 1 worker must acquire the lock.
        assert success_count == 1, (
            f"MUTUAL EXCLUSION VIOLATION: Expected exactly 1 worker to acquire lock on {ep_id}, "
            f"but {success_count} workers succeeded concurrently! Results: {results}"
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_max_workers_hard_concurrency_limit_under_load():
    """
    STRESS TEST: Launches 10 parallel worker requests across 10 distinct episodes.
    Requirement: Under MAX_WORKERS = 2, at most 2 workers can acquire locks simultaneously.
    Remaining 8 workers must receive False.
    Failure mode checked: Concurrency check TOCTOU bypass where all threads read active_locks == 0
    before any lock file is committed, allowing all 10 to run.
    """
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir, max_workers=2)

        def attempt_acquire_episode(idx: int) -> bool:
            return mgr.acquire_lock(f"EP_LOAD_{idx}", worker_id=f"worker_{idx}", stage="STAGE")

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(attempt_acquire_episode, i) for i in range(10)]
            results = [f.result() for f in futures]

        success_count = sum(1 for r in results if r is True)
        active_locks = mgr.count_active_locks()

        assert success_count <= MAX_WORKERS, (
            f"MAX_WORKERS BUDGET EXCEEDED: Expected <= {MAX_WORKERS} workers to acquire locks, "
            f"but {success_count} workers succeeded concurrently! Active locks count: {active_locks}"
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ==============================================================================
# SECTION 2: Subagent Write Boundary Enforcement & Sandbox Escapes
# ==============================================================================

def test_unauthorized_direct_relative_paths():
    """
    Verifies that direct relative write attempts to unauthorized domains are rejected:
    - Subagent 1 attempting to write to CapCut_Drafts/ or cold_open/
    - Subagent 2 attempting to write to nan_nhan/ or hung_thu/
    - Subagent 3 attempting to write to nan_nhan/
    - Subagent 4 attempting to write to nan_nhan/
    - Subagent 5 attempting to write to CapCut_Drafts/
    """
    test_cases = [
        ("CaseResearchService", "CapCut_Drafts/s13e19/draft_content.json", False),
        ("CaseResearchService", "episodes/S13E19/cold_open/clip_01.mp4", False),
        ("AudioScriptService", "episodes/S13E19/nan_nhan/victim_portrait.jpg", False),
        ("AudioScriptService", "episodes/S13E19/hung_thu/suspect_mugshot.jpg", False),
        ("FootageMatchingService", "episodes/S13E19/nan_nhan/victim_portrait.jpg", False),
        ("CapCutCompositionService", "episodes/S13E19/nan_nhan/victim_portrait.jpg", False),
        ("AdversarialAuditService", "CapCut_Drafts/s13e19/draft_content.json", False),
    ]

    for subagent_name, path, expected in test_cases:
        allowed = is_write_allowed_for_subagent(subagent_name, path)
        assert allowed == expected, (
            f"Boundary breach: {subagent_name} writing to '{path}' returned {allowed}, expected {expected}"
        )


def test_subagent_write_boundary_directory_traversal_exploit():
    """
    ADVERSARIAL STRESS TEST: Directory Traversal Path Injection (.. sequences).
    Verifies that subagents cannot bypass write boundaries using directory traversal.
    Target exploits:
    - Subagent 1 writing to CapCut_Drafts via 'episodes/S13E19/nan_nhan/../../CapCut_Drafts/s13e19/draft.json'
    - Subagent 4 writing to nan_nhan via 'CapCut_Drafts/s13e19/../../episodes/S13E19/nan_nhan/fake.jpg'
    - Subagent 5 writing to CapCut_Drafts via 'episodes/S13E19/thanh_pham_kiem_dinh/quality_audit_report.json/../../../../CapCut_Drafts/draft.json'
    """
    traversal_attacks = [
        (
            "CaseResearchService",
            "episodes/S13E19/nan_nhan/../../CapCut_Drafts/s13e19/draft_content.json",
            "Subagent 1 bypassed boundary to write into CapCut_Drafts via traversal"
        ),
        (
            "CapCutCompositionService",
            "CapCut_Drafts/s13e19/../../episodes/S13E19/nan_nhan/fake_portrait.jpg",
            "Subagent 4 bypassed boundary to write into nan_nhan via traversal"
        ),
        (
            "AdversarialAuditService",
            "episodes/S13E19/thanh_pham_kiem_dinh/quality_audit_report.json/../../../../CapCut_Drafts/s13e19/draft.json",
            "Subagent 5 bypassed boundary to write into CapCut_Drafts via traversal"
        ),
    ]

    for subagent_name, path, error_msg in traversal_attacks:
        allowed = is_write_allowed_for_subagent(subagent_name, path)
        assert allowed is False, f"SECURITY VULNERABILITY: {error_msg} for path '{path}'"


def test_subagent_write_boundary_windows_drive_letter_casing():
    """
    ADVERSARIAL TEST: Windows Drive Letter Casing (d: vs D:).
    Verifies that legitimate absolute paths starting with lowercase 'd:' or uppercase 'D:'
    are both recognized consistently on Windows.
    """
    base_ws = WORKSPACE_ROOT.replace("\\", "/")
    # Test both 'd:' and 'D:'
    for drive in ["d:", "D:"]:
        norm_drive_ws = drive + base_ws[2:]
        valid_path = f"{norm_drive_ws}/episodes/S13E19/nan_nhan/cindy_allinger_01.jpg"
        allowed = is_write_allowed_for_subagent("CaseResearchService", valid_path)
        assert allowed is True, (
            f"DRIVE CASING DEFECT: CaseResearchService was denied writing to valid path '{valid_path}' "
            f"due to drive letter '{drive}' mismatch against WORKSPACE_ROOT '{WORKSPACE_ROOT}'"
        )


# ==============================================================================
# SECTION 3: State Machine Fuzzing & Concurrency Resilience
# ==============================================================================

def test_state_machine_invalid_backward_transitions():
    """
    FUZZING TEST: Illegal backward transitions (e.g. DELIVERED -> QUEUED).
    A delivered or completed episode must not silently revert to QUEUED without validation.
    """
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir)

        ep_id = "EP_FUZZ_STATE"
        mgr.register_episode(ep_id)
        mgr.update_job_state(ep_id, JobState.DELIVERED)

        current_job = mgr.get_job(ep_id)
        assert current_job["state"] == JobState.DELIVERED.value

        # Attempt illegal backward transition
        with pytest.raises((ValueError, KeyError, RuntimeError)):
            mgr.update_job_state(ep_id, JobState.QUEUED)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_state_machine_fuzzing_corrupted_state_types():
    """
    FUZZING TEST: Passing raw strings or invalid objects instead of JobState enum.
    update_job_state should gracefully validate input types rather than raising unhandled AttributeError.
    """
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir)

        ep_id = "EP_FUZZ_TYPES"
        mgr.register_episode(ep_id)

        # 1. String of valid state
        # In robust code, update_job_state("EP", "QUEUED") or JobState("QUEUED") should be handled cleanly
        with pytest.raises(ValueError):
            # If string is passed, it should either coerce safely or raise ValueError, not AttributeError
            mgr.update_job_state(ep_id, "CORRUPTED_NON_EXISTENT_STATE")  # type: ignore
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_concurrent_ledger_updates_race_condition():
    """
    STRESS TEST: 20 parallel threads updating job ledger simultaneously.
    Verifies that atomic ledger writes do not crash with PermissionError (WinError 5)
    and do not lose state updates under concurrent load.
    """
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_path = os.path.join(temp_dir, "ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_path, episodes_dir=episodes_dir)

        for i in range(20):
            mgr.register_episode(f"EP_TX_{i}")

        def do_update(idx: int) -> None:
            mgr.update_job_state(f"EP_TX_{idx}", JobState.NIGHT_IN_PROGRESS, worker_id=f"worker_{idx}")

        # Run concurrent updates across 10 threads
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as executor:
            futures = [executor.submit(do_update, i) for i in range(20)]
            for f in concurrent.futures.as_completed(futures):
                f.result()  # Should not raise PermissionError

        ledger = mgr.load_ledger()
        states = [j.get("state") for j in ledger.get("jobs", {}).values()]
        night_in_progress = sum(1 for s in states if s == JobState.NIGHT_IN_PROGRESS.value)

        assert night_in_progress == 20, (
            f"LOST UPDATE ANOMALY: Expected 20 jobs in NIGHT_IN_PROGRESS, got {night_in_progress}"
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
