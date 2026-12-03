#!/usr/bin/env python3
"""
core/services/workflow_runtime_guards.py
========================================
Shared Zero-Dependency Runtime Safety Primitives for the Forensic Remotion V6.5 Workflow:
  1. `atomic_write_text` / `atomic_write_json` (temp-file + flush/fsync + `os.replace`, optional `.sha256`).
  2. `FileMutexLock` — cross-process atomic lockfile (`O_CREAT | O_EXCL`) for GPU NVENC rendering
     (`gpu_nvenc_render.lock`) and per-episode mutations (`episode_<EP>.lock`), with live-PID
     inspection so crashed/orphaned locks auto-recover safely while live processes hard-block.
  3. `terminate_process_tree` — clean Windows/POSIX subprocess termination on timeout.
"""

from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_LOCKS_DIR = REPO_ROOT / ".runtime_locks"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_bytes(path: Path, payload: bytes) -> Path:
    """Atomically writes raw bytes via sibling temp file + fsync + `os.replace`."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".tmp_{os.getpid()}_{threading.get_ident()}_{secrets.token_hex(4)}_{target.name}"
    try:
        with open(tmp, "wb") as fh:
            fh.write(payload)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, target)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    return target


def atomic_write_text(path: Path, content: str, *, encoding: str = "utf-8") -> Path:
    """Atomically writes UTF-8 text (BOM-free) via sibling temp file + `os.replace`."""
    return atomic_write_bytes(Path(path), content.encode(encoding))


def atomic_write_sha256_sidecar(target_fp: Path) -> str:
    """Computes SHA-256 of `target_fp` and atomically writes `<name>.sha256`."""
    target = Path(target_fp)
    digest = sha256_file(target)
    sidecar = target.with_name(f"{target.name}.sha256")
    atomic_write_text(sidecar, f"{digest}  {target.name}\n")
    return digest


def atomic_write_json(
    path: Path,
    payload: Any,
    *,
    indent: int = 2,
    write_sha256: bool = False,
) -> Optional[str]:
    """Atomically serializes JSON via temp file + `os.replace`, optionally writing `.sha256`."""
    target = Path(path)
    serialized = json.dumps(payload, indent=indent, ensure_ascii=False)
    atomic_write_text(target, serialized)
    if write_sha256:
        return atomic_write_sha256_sidecar(target)
    return None


def is_pid_alive(pid: int) -> bool:
    """Returns True if OS process `pid` is currently alive (Windows & POSIX)."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            err = ctypes.GetLastError()
            # ERROR_ACCESS_DENIED (5) means process exists under another privilege level
            return err == 5
        try:
            exit_code = ctypes.c_ulong(0)
            if kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return int(exit_code.value) == STILL_ACTIVE
            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def terminate_process_tree(proc: subprocess.Popen) -> None:
    """Force-terminates a timed-out subprocess and its child tree safely on Windows/POSIX."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=10,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception:
            pass
    try:
        if proc.poll() is None:
            proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


class ResourceLockBusyError(RuntimeError):
    """Raised when an exclusive GPU or per-episode mutex lockfile is held by another live process."""


class FileMutexLock:
    """
    Cross-process atomic lockfile (`os.O_CREAT | os.O_EXCL`) with automatic stale-lock recovery.
    If the owning PID is dead or the lock is older than `stale_after_sec`, reclaims cleanly.
    Supports nested same-process re-entrancy via `bypass_env_var` when a parent orchestrator
    (e.g. `batch-render-approved`) intentionally delegates to child render processes.
    """

    def __init__(
        self,
        lock_path: Path,
        *,
        owner_label: str,
        stale_after_sec: float = 14400.0,
        wait_timeout_sec: float = 0.0,
        poll_interval_sec: float = 0.25,
        bypass_env_var: Optional[str] = None,
    ) -> None:
        self.lock_path = Path(lock_path)
        self.owner_label = str(owner_label)
        self.stale_after_sec = float(stale_after_sec)
        self.wait_timeout_sec = max(0.0, float(wait_timeout_sec))
        self.poll_interval_sec = max(0.05, float(poll_interval_sec))
        self.bypass_env_var = bypass_env_var
        self._acquired = False
        self._token = secrets.token_hex(8)

    def _read_holder_info(self) -> Dict[str, Any]:
        try:
            raw = self.lock_path.read_text(encoding="utf-8")
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def _is_stale(self) -> bool:
        if not self.lock_path.exists():
            return False
        info = self._read_holder_info()
        holder_pid = info.get("pid")
        if isinstance(holder_pid, int) and holder_pid > 0:
            if not is_pid_alive(holder_pid):
                return True
        try:
            age = time.time() - self.lock_path.stat().st_mtime
            if age > self.stale_after_sec:
                return True
        except OSError:
            return True
        return False

    def acquire(self) -> "FileMutexLock":
        if self.bypass_env_var and os.environ.get(self.bypass_env_var) == "1":
            self._acquired = False
            return self

        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.wait_timeout_sec
        payload = json.dumps(
            {
                "pid": os.getpid(),
                "owner": self.owner_label,
                "token": self._token,
                "acquired_at": _utc_now_iso(),
            },
            indent=2,
            ensure_ascii=False,
        ).encode("utf-8")

        while True:
            try:
                fd = os.open(str(self.lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                try:
                    os.write(fd, payload)
                finally:
                    os.close(fd)
                self._acquired = True
                return self
            except FileExistsError:
                if self._is_stale():
                    try:
                        self.lock_path.unlink(missing_ok=True)
                        continue
                    except OSError:
                        pass
                if time.monotonic() < deadline:
                    time.sleep(self.poll_interval_sec)
                    continue
                holder = self._read_holder_info()
                raise ResourceLockBusyError(
                    f"[LOCK BUSY] Cannot acquire {self.lock_path.name} for '{self.owner_label}'; "
                    f"currently held by live process pid={holder.get('pid')} owner={holder.get('owner')!r} "
                    f"since {holder.get('acquired_at')}. Wait for it to finish or verify no duplicate GPU/episode worker is running."
                )

    def release(self) -> None:
        if not self._acquired:
            return
        try:
            holder = self._read_holder_info()
            if not holder or holder.get("token") == self._token or holder.get("pid") == os.getpid():
                self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass
        finally:
            self._acquired = False

    def __enter__(self) -> "FileMutexLock":
        return self.acquire()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()


def gpu_render_lock(
    owner_label: str,
    *,
    locks_dir: Optional[Path] = None,
    wait_timeout_sec: float = 0.0,
) -> FileMutexLock:
    base = Path(locks_dir) if locks_dir is not None else RUNTIME_LOCKS_DIR
    return FileMutexLock(
        base / "gpu_nvenc_render.lock",
        owner_label=owner_label,
        stale_after_sec=14400.0,
        wait_timeout_sec=wait_timeout_sec,
        bypass_env_var="FORENSIC_GPU_LOCK_HELD_BY_PARENT",
    )


def episode_mutation_lock(
    episode_id: str,
    owner_label: str,
    *,
    locks_dir: Optional[Path] = None,
    wait_timeout_sec: float = 0.0,
) -> FileMutexLock:
    ep_clean = str(episode_id or "UNKNOWN").strip().upper()
    base = Path(locks_dir) if locks_dir is not None else RUNTIME_LOCKS_DIR
    return FileMutexLock(
        base / f"episode_{ep_clean}.lock",
        owner_label=owner_label,
        stale_after_sec=7200.0,
        wait_timeout_sec=wait_timeout_sec,
        bypass_env_var="FORENSIC_EPISODE_LOCK_HELD_BY_PARENT",
    )
