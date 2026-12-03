"""
core/automation/job_queue.py
============================
Antigravity 2.0 Shift Queue & Concurrency Management Engine.

Provides:
- `JobState`: Canonical state enumeration across 9 production phases.
- `JobQueueManager`: Transactional state machine managing `.agents/automation/job_ledger.json`
  via atomic `os.replace` writes.
- Concurrency control: `episodes/<EPISODE_ID>/.lock` storing PID, worker_id, stage,
  and acquired_at timestamp.
- Strict concurrency enforcement (`MAX_WORKERS = 2`) governed by GPU memory budget.
- Automatic stale lock detection and reclamation (locks older than 3600s or dead PIDs).
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import random
import threading
import time
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import psutil

logger = logging.getLogger("core.automation.job_queue")

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_LEDGER_PATH = os.path.join(WORKSPACE_ROOT, ".agents", "automation", "job_ledger.json")
DEFAULT_EPISODES_DIR = os.path.join(WORKSPACE_ROOT, "episodes")

MAX_WORKERS: int = 2
STALE_LOCK_TIMEOUT_SECONDS: float = 3600.0


class JobState(str, Enum):
    QUEUED = "QUEUED"
    NIGHT_IN_PROGRESS = "NIGHT_IN_PROGRESS"
    NIGHT_COMPLETE = "NIGHT_COMPLETE"
    MORNING_IN_PROGRESS = "MORNING_IN_PROGRESS"
    REMEDIATING = "REMEDIATING"
    AUDIT_PASSED = "AUDIT_PASSED"
    PACKAGED = "PACKAGED"
    DELIVERED = "DELIVERED"
    FAILED = "FAILED"


ALLOWED_TRANSITIONS: Dict[JobState, Set[JobState]] = {
    JobState.QUEUED: {
        JobState.NIGHT_IN_PROGRESS,
        JobState.MORNING_IN_PROGRESS,
        JobState.DELIVERED,
        JobState.FAILED,
    },
    JobState.NIGHT_IN_PROGRESS: {
        JobState.NIGHT_COMPLETE,
        JobState.FAILED,
    },
    JobState.NIGHT_COMPLETE: {
        JobState.MORNING_IN_PROGRESS,
        JobState.REMEDIATING,
        JobState.FAILED,
    },
    JobState.MORNING_IN_PROGRESS: {
        JobState.REMEDIATING,
        JobState.AUDIT_PASSED,
        JobState.PACKAGED,
        JobState.FAILED,
    },
    JobState.REMEDIATING: {
        JobState.MORNING_IN_PROGRESS,
        JobState.AUDIT_PASSED,
        JobState.PACKAGED,
        JobState.FAILED,
    },
    JobState.AUDIT_PASSED: {
        JobState.PACKAGED,
        JobState.DELIVERED,
        JobState.REMEDIATING,
        JobState.FAILED,
    },
    JobState.PACKAGED: {
        JobState.AUDIT_PASSED,
        JobState.DELIVERED,
        JobState.REMEDIATING,
        JobState.FAILED,
    },
    JobState.FAILED: {
        JobState.QUEUED,
        JobState.REMEDIATING,
        JobState.FAILED,
    },
    JobState.DELIVERED: set(),  # Terminal state: cannot transition backward or forward
}


def utc_iso_now() -> str:
    """Returns current UTC timestamp in ISO 8601 format."""
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def is_pid_alive(pid: int) -> bool:
    """
    Checks whether a process with the given PID is currently active.
    """
    if pid <= 0:
        return False
    try:
        if psutil.pid_exists(pid):
            p = psutil.Process(pid)
            return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
        return False
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return False
    except Exception:
        # Fallback check
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


class JobQueueManager:
    """
    Transactional Queue & Concurrency Manager for Episode Production Pipelines.
    """

    def __init__(
        self,
        ledger_path: Optional[str] = None,
        episodes_dir: Optional[str] = None,
        max_workers: int = MAX_WORKERS,
        stale_timeout_sec: float = STALE_LOCK_TIMEOUT_SECONDS,
    ) -> None:
        self._lock = threading.RLock()
        self.ledger_path = os.path.abspath(ledger_path or DEFAULT_LEDGER_PATH)
        self.episodes_dir = os.path.abspath(episodes_dir or DEFAULT_EPISODES_DIR)
        self.max_workers = max_workers
        self.stale_timeout_sec = stale_timeout_sec

        os.makedirs(os.path.dirname(self.ledger_path), exist_ok=True)
        os.makedirs(self.episodes_dir, exist_ok=True)

        with self._lock:
            if not os.path.isfile(self.ledger_path):
                self._init_empty_ledger()

    def _init_empty_ledger(self) -> None:
        with self._lock:
            initial_data = {
                "version": "2.0.0",
                "updated_at": utc_iso_now(),
                "jobs": {},
                "history": [],
            }
            self._atomic_write_json(self.ledger_path, initial_data)

    def _atomic_write_json(self, file_path: str, data: Dict[str, Any]) -> None:
        """
        Transactional atomic write: writes to temporary file in same directory,
        flushes & fsyncs, then calls os.replace with exponential backoff on Windows
        to guarantee atomic commit without PermissionError / Access Denied collisions.
        """
        parent_dir = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(parent_dir, exist_ok=True)
        tmp_name = f"{os.path.basename(file_path)}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
        tmp_path = os.path.join(parent_dir, tmp_name)

        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
                f.flush()
                try:
                    os.fsync(f.fileno())
                except (AttributeError, OSError):
                    pass

            max_attempts = 5
            for attempt in range(max_attempts):
                try:
                    os.replace(tmp_path, file_path)
                    break
                except (PermissionError, OSError):
                    if attempt == max_attempts - 1:
                        raise
                    backoff = 0.02 * (2 ** attempt) + random.uniform(0.005, 0.015)
                    time.sleep(backoff)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            raise

    def load_ledger(self) -> Dict[str, Any]:
        """Loads and returns current job ledger state."""
        with self._lock:
            if not os.path.isfile(self.ledger_path):
                self._init_empty_ledger()
            with open(self.ledger_path, "r", encoding="utf-8") as f:
                return json.load(f)

    def save_ledger(self, data: Dict[str, Any]) -> None:
        """Atomically saves the job ledger."""
        with self._lock:
            data["updated_at"] = utc_iso_now()
            self._atomic_write_json(self.ledger_path, data)

    # --- Lock Management Contract ---

    def get_lock_path(self, episode_id: str) -> str:
        """Returns the file lock path for the given episode."""
        ep_dir = os.path.join(self.episodes_dir, episode_id)
        return os.path.join(ep_dir, ".lock")

    def inspect_lock(self, episode_id: str) -> Tuple[bool, bool, Optional[Dict[str, Any]]]:
        """
        Inspects lock state for an episode.
        Returns:
            (is_locked, is_stale, lock_data)
        """
        with self._lock:
            lock_path = self.get_lock_path(episode_id)
            if not os.path.isfile(lock_path):
                return (False, False, None)

            try:
                with open(lock_path, "r", encoding="utf-8") as f:
                    lock_data = json.load(f)
            except Exception as e:
                logger.warning(f"Malformed lock file for {episode_id}: {e}")
                return (True, True, {"raw_corrupt": True})

            pid = lock_data.get("pid", 0)
            acquired_at_str = lock_data.get("acquired_at", "")

            is_stale = False
            # Check condition A: Dead PID
            if not is_pid_alive(pid):
                is_stale = True
            else:
                # Check condition B: Exceeded stale timeout
                try:
                    acq_dt = datetime.datetime.fromisoformat(acquired_at_str.replace("Z", "+00:00"))
                    now_dt = datetime.datetime.now(datetime.timezone.utc)
                    age_sec = (now_dt - acq_dt).total_seconds()
                    if age_sec > self.stale_timeout_sec:
                        is_stale = True
                except Exception:
                    is_stale = True

            return (True, is_stale, lock_data)

    def count_active_locks(self) -> int:
        """
        Counts the number of active (non-stale) locks across all episodes.
        """
        with self._lock:
            active_count = 0
            if not os.path.isdir(self.episodes_dir):
                return 0

            for entry in os.listdir(self.episodes_dir):
                ep_path = os.path.join(self.episodes_dir, entry)
                if os.path.isdir(ep_path):
                    is_locked, is_stale, _ = self.inspect_lock(entry)
                    if is_locked and not is_stale:
                        active_count += 1
            return active_count

    def reclaim_stale_locks(self) -> int:
        """
        Scans all episode directories and reclaims (deletes) stale locks.
        Returns count of reclaimed locks.
        """
        with self._lock:
            reclaimed_count = 0
            if not os.path.isdir(self.episodes_dir):
                return 0

            for entry in os.listdir(self.episodes_dir):
                ep_path = os.path.join(self.episodes_dir, entry)
                if os.path.isdir(ep_path):
                    is_locked, is_stale, lock_data = self.inspect_lock(entry)
                    if is_locked and is_stale:
                        logger.info(
                            f"Reclaiming stale lock on {entry} from PID "
                            f"{lock_data.get('pid') if lock_data else 'unknown'}"
                        )
                        if self.release_lock(entry, force=True):
                            reclaimed_count += 1
            return reclaimed_count

    def acquire_lock(
        self,
        episode_id: str,
        worker_id: str,
        stage: str = "IN_PROGRESS",
        force_reclaim: bool = False,
        timeout_sec: Optional[float] = None,
    ) -> bool:
        """
        Attempts to acquire concurrency lock for the specified episode.
        Enforces MAX_WORKERS concurrency budget and reclaims stale locks automatically.
        Guarantees strict mutual exclusion on the same episode.
        """
        with self._lock:
            # Clean up stale locks first
            self.reclaim_stale_locks()

            ep_dir = os.path.join(self.episodes_dir, episode_id)
            os.makedirs(ep_dir, exist_ok=True)
            lock_path = self.get_lock_path(episode_id)

            is_locked, is_stale, lock_data = self.inspect_lock(episode_id)

            if is_locked:
                if lock_data and lock_data.get("worker_id") == worker_id and not is_stale:
                    # Re-entrant lock by same worker
                    return True

                if is_stale or force_reclaim:
                    logger.info(
                        f"Reclaiming stale lock on {episode_id} from PID "
                        f"{lock_data.get('pid') if lock_data else 'unknown'}"
                    )
                    self.release_lock(episode_id, force=True)
                else:
                    logger.warning(
                        f"Episode {episode_id} is locked by active worker "
                        f"{lock_data.get('worker_id') if lock_data else 'unknown'} "
                        f"(PID {lock_data.get('pid') if lock_data else 'unknown'})"
                    )
                    return False

            # Verify concurrency budget (active workers < max_workers)
            if self.count_active_locks() >= self.max_workers:
                logger.warning(
                    f"Cannot acquire lock on {episode_id}: Max worker concurrency limit "
                    f"({self.max_workers}) reached."
                )
                return False

            new_lock_data = {
                "pid": os.getpid(),
                "worker_id": worker_id,
                "stage": stage,
                "acquired_at": utc_iso_now(),
            }

            try:
                self._atomic_write_json(lock_path, new_lock_data)
                return True
            except Exception as e:
                logger.error(f"Failed to write lock file for {episode_id}: {e}")
                return False

    def release_lock(
        self,
        episode_id: str,
        worker_id: Optional[str] = None,
        force: bool = False,
    ) -> bool:
        """
        Releases the concurrency lock on an episode.
        """
        with self._lock:
            lock_path = self.get_lock_path(episode_id)
            if not os.path.isfile(lock_path):
                return True

            if not force and worker_id:
                try:
                    with open(lock_path, "r", encoding="utf-8") as f:
                        lock_data = json.load(f)
                    if lock_data.get("worker_id") != worker_id:
                        logger.warning(f"Worker {worker_id} cannot release lock owned by {lock_data.get('worker_id')}")
                        return False
                except Exception:
                    pass

            try:
                os.remove(lock_path)
                return True
            except OSError as e:
                logger.warning(f"Error removing lock file {lock_path}: {e}")
                return False

    # --- Job State Transitions ---

    def register_episode(
        self,
        episode_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Registers an episode into the queue with initial state QUEUED.
        """
        with self._lock:
            ledger = self.load_ledger()
            jobs = ledger.setdefault("jobs", {})

            now = utc_iso_now()
            job = {
                "episode_id": episode_id,
                "state": JobState.QUEUED.value,
                "created_at": now,
                "updated_at": now,
                "worker_id": None,
                "metadata": metadata or {},
                "history": [
                    {
                        "from_state": None,
                        "to_state": JobState.QUEUED.value,
                        "timestamp": now,
                        "worker_id": None,
                        "details": "Job registered in queue",
                    }
                ],
            }
            jobs[episode_id] = job
            self.save_ledger(ledger)
            return job

    def get_job(self, episode_id: str) -> Optional[Dict[str, Any]]:
        """Retrieves a single job by episode_id."""
        with self._lock:
            ledger = self.load_ledger()
            return ledger.get("jobs", {}).get(episode_id)

    def update_job_state(
        self,
        episode_id: str,
        target_state: Union[JobState, str],
        worker_id: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Transitions job state and records event in history.
        Validates transition against ALLOWED_TRANSITIONS and coerces string states.
        """
        # Validate and coerce target_state
        if isinstance(target_state, str):
            try:
                target_state = JobState(target_state)
            except ValueError:
                raise ValueError(f"Invalid JobState string: '{target_state}'")
        elif not isinstance(target_state, JobState):
            raise ValueError(
                f"target_state must be a JobState enum or valid state string, got: {type(target_state).__name__}"
            )

        with self._lock:
            ledger = self.load_ledger()
            jobs = ledger.setdefault("jobs", {})

            if episode_id not in jobs:
                now = utc_iso_now()
                job = {
                    "episode_id": episode_id,
                    "state": JobState.QUEUED.value,
                    "created_at": now,
                    "updated_at": now,
                    "worker_id": None,
                    "metadata": {},
                    "history": [
                        {
                            "from_state": None,
                            "to_state": JobState.QUEUED.value,
                            "timestamp": now,
                            "worker_id": None,
                            "details": "Job registered in queue",
                        }
                    ],
                }
                jobs[episode_id] = job
            else:
                job = jobs[episode_id]

            prev_state_str = job.get("state")
            prev_state: Optional[JobState] = None
            if prev_state_str:
                try:
                    prev_state = JobState(prev_state_str)
                except ValueError:
                    prev_state = None

            if prev_state is not None and prev_state != target_state:
                allowed = ALLOWED_TRANSITIONS.get(prev_state, set())
                if target_state not in allowed:
                    raise ValueError(
                        f"Illegal state transition for episode '{episode_id}': "
                        f"cannot transition from {prev_state.value} to {target_state.value}. "
                        f"Allowed transitions: {[s.value for s in allowed]}"
                    )

            now = utc_iso_now()
            job["state"] = target_state.value
            job["updated_at"] = now
            if worker_id:
                job["worker_id"] = worker_id

            if details:
                job.setdefault("artifacts", {}).update(details)

            history_entry = {
                "from_state": prev_state_str,
                "to_state": target_state.value,
                "timestamp": now,
                "worker_id": worker_id,
                "details": details or {},
            }
            job.setdefault("history", []).append(history_entry)
            self.save_ledger(ledger)
            return job

    # Specific pipeline phase transitions

    def start_night_shift(self, episode_id: str, worker_id: str) -> bool:
        if not self.acquire_lock(episode_id, worker_id, JobState.NIGHT_IN_PROGRESS.value):
            return False
        self.update_job_state(
            episode_id,
            JobState.NIGHT_IN_PROGRESS,
            worker_id=worker_id,
            details={"shift": "night"},
        )
        return True

    def complete_night_shift(
        self,
        episode_id: str,
        worker_id: str,
        artifacts: Optional[Dict[str, Any]] = None,
    ) -> bool:
        self.update_job_state(
            episode_id,
            JobState.NIGHT_COMPLETE,
            worker_id=worker_id,
            details=artifacts,
        )
        self.release_lock(episode_id, worker_id=worker_id)
        return True

    def start_morning_shift(self, episode_id: str, worker_id: str) -> bool:
        if not self.acquire_lock(episode_id, worker_id, JobState.MORNING_IN_PROGRESS.value):
            return False
        self.update_job_state(
            episode_id,
            JobState.MORNING_IN_PROGRESS,
            worker_id=worker_id,
            details={"shift": "morning"},
        )
        return True

    def trigger_remediation(
        self,
        episode_id: str,
        worker_id: str,
        tickets: List[Dict[str, Any]],
    ) -> bool:
        self.update_job_state(
            episode_id,
            JobState.REMEDIATING,
            worker_id=worker_id,
            details={"remediation_tickets": tickets},
        )
        return True

    def pass_audit(
        self,
        episode_id: str,
        worker_id: str,
        report_hash: Optional[str] = None,
    ) -> bool:
        self.update_job_state(
            episode_id,
            JobState.AUDIT_PASSED,
            worker_id=worker_id,
            details={"audit_sha256": report_hash},
        )
        return True

    def package_episode(
        self,
        episode_id: str,
        worker_id: str,
        packaging_info: Optional[Dict[str, Any]] = None,
    ) -> bool:
        self.update_job_state(
            episode_id,
            JobState.PACKAGED,
            worker_id=worker_id,
            details={"packaging": packaging_info or {}},
        )
        return True

    def deliver_episode(
        self,
        episode_id: str,
        worker_id: str,
        output_video_path: str,
    ) -> bool:
        self.update_job_state(
            episode_id,
            JobState.DELIVERED,
            worker_id=worker_id,
            details={"output_video_path": output_video_path},
        )
        self.release_lock(episode_id, worker_id=worker_id)
        return True

    def fail_job(
        self,
        episode_id: str,
        worker_id: str,
        error_message: str,
    ) -> bool:
        self.update_job_state(
            episode_id,
            JobState.FAILED,
            worker_id=worker_id,
            details={"error": error_message},
        )
        self.release_lock(episode_id, worker_id=worker_id)
        return True

    # Queue Query Methods

    def get_jobs_by_state(self, state: JobState) -> List[Dict[str, Any]]:
        with self._lock:
            ledger = self.load_ledger()
            return [
                job for job in ledger.get("jobs", {}).values()
                if job.get("state") == state.value
            ]

    def get_pending_night_jobs(self) -> List[Dict[str, Any]]:
        """Finds jobs eligible for Night-Shift (QUEUED)."""
        with self._lock:
            return self.get_jobs_by_state(JobState.QUEUED)

    def get_pending_morning_jobs(self) -> List[Dict[str, Any]]:
        """Finds jobs eligible for Morning-Shift (NIGHT_COMPLETE or REMEDIATING)."""
        with self._lock:
            ledger = self.load_ledger()
            eligible_states = {JobState.NIGHT_COMPLETE.value, JobState.REMEDIATING.value}
            return [
                job for job in ledger.get("jobs", {}).values()
                if job.get("state") in eligible_states
            ]
