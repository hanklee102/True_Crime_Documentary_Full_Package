#!/usr/bin/env python3
"""
Antigravity 2.0 Lifecycle Hook: Stop Guard
Location: scripts/hooks/stop_batch_guard.py

Input: stdin JSON (executionNum, terminationReason, error, fullyIdle, etc.)
Output: stdout JSON ({"decision": "continue"|"allow_stop", "reason": "..."})
"""
import glob
import json
import os
import sys

# Ensure UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

def find_workspace_root() -> str:
    cand = os.path.abspath(os.path.dirname(__file__))
    for _ in range(5):
        if os.path.isfile(os.path.join(cand, "AGENTS.md")) or os.path.isdir(os.path.join(cand, "episodes")):
            return cand
        parent = os.path.dirname(cand)
        if parent == cand:
            break
        cand = parent
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


WORKSPACE_ROOT = find_workspace_root()
STATE_FILE = os.path.join(WORKSPACE_ROOT, ".agents", ".hook_state", "stop_guard_state.json")
MAX_FORCED_CONTINUATIONS = 4


def load_state() -> dict:
    if os.path.isfile(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    try:
                        data["continuation_count"] = int(data.get("continuation_count", 0))
                    except (TypeError, ValueError):
                        data["continuation_count"] = 0
                    if not isinstance(data.get("last_unresolved_hash"), str):
                        data["last_unresolved_hash"] = str(data.get("last_unresolved_hash") or "")
                    return data
        except Exception:
            pass
    return {"continuation_count": 0, "last_unresolved_hash": ""}


def save_state(state: dict) -> None:
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


def check_unresolved_remediation_tickets(batch_ep_ids: set | None = None) -> list:
    tickets_pattern = os.path.join(
        WORKSPACE_ROOT, "episodes", "*", "thanh_pham_kiem_dinh", "remediation_tickets.json"
    )
    unresolved = []
    for ticket_path in glob.glob(tickets_pattern):
        try:
            with open(ticket_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            ep_id = data.get("episode_id", os.path.basename(os.path.dirname(os.path.dirname(ticket_path))))
            if batch_ep_ids is not None and ep_id not in batch_ep_ids:
                continue
            t_count = data.get("tickets_count", 0)
            raw_tickets = data.get("remediation_tickets", [])
            if t_count > 0 or len(raw_tickets) > 0:
                unresolved.append({"episode_id": ep_id, "path": ticket_path, "tickets": raw_tickets})
        except Exception:
            continue
    return unresolved


def check_pending_batch_queue() -> tuple[list, set]:
    queue_file = os.path.join(WORKSPACE_ROOT, "batch_manifest.json")
    if os.path.isfile(queue_file):
        try:
            with open(queue_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            all_ep_ids = {item.get("episode_id") for item in data.get("queue", []) if item.get("episode_id")}
            pending = [item for item in data.get("queue", []) if item.get("status") in ("pending", "in_progress")]
            return pending, all_ep_ids
        except Exception:
            pass
    return [], set()


def main():
    try:
        raw_input = sys.stdin.read()
        parsed = json.loads(raw_input) if raw_input.strip() else {}
        payload = parsed if isinstance(parsed, dict) else {}
    except Exception:
        payload = {}

    raw_reason = payload.get("terminationReason")
    term_reason = str(raw_reason) if raw_reason is not None else "NO_TOOL_CALL"

    # Pass-through emergency exits: never trap user or engine errors
    if term_reason in ("USER_CANCELED", "ERROR", "MAX_INVOCATIONS", "MAX_FORCED_INVOCATIONS", "MAX_TOKEN_BUDGET_EXCEEDED"):
        # Reset state on hard stop
        save_state({"continuation_count": 0, "last_unresolved_hash": ""})
        print(json.dumps({"decision": "allow_stop"}))
        return

    queue_file = os.path.join(WORKSPACE_ROOT, "batch_manifest.json")
    if not os.path.isfile(queue_file):
        # No active batch processing session -> allow stop
        save_state({"continuation_count": 0, "last_unresolved_hash": ""})
        print(json.dumps({"decision": "allow_stop"}))
        return

    pending_queue, batch_ep_ids = check_pending_batch_queue()
    unresolved_tickets = check_unresolved_remediation_tickets(batch_ep_ids)

    if not unresolved_tickets and not pending_queue:
        # All clear -> Allow stop & reset state
        save_state({"continuation_count": 0, "last_unresolved_hash": ""})
        print(json.dumps({"decision": "allow_stop"}))
        return

    # Check anti-deadlock counter
    state = load_state()
    try:
        current_count = int(state.get("continuation_count", 0))
    except (TypeError, ValueError):
        current_count = 0
    current_hash = str(sorted([t["episode_id"] for t in unresolved_tickets])) + str(len(pending_queue))

    if current_count >= MAX_FORCED_CONTINUATIONS and state.get("last_unresolved_hash") == current_hash:
        # Safety tripwire: agent attempted multiple times without progress
        save_state({"continuation_count": 0, "last_unresolved_hash": ""})
        print(json.dumps({
            "decision": "allow_stop",
            "reason": f"Safety tripwire triggered: {current_count} consecutive attempts did not resolve remaining items. Halting to avoid infinite loop."
        }))
        return

    # Force continuation with actionable directions
    state["continuation_count"] = current_count + 1
    state["last_unresolved_hash"] = current_hash
    save_state(state)

    reasons = []
    if unresolved_tickets:
        summary = ", ".join([f"{u['episode_id']} ({len(u['tickets'])} tickets)" for u in unresolved_tickets])
        reasons.append(f"Unresolved 8-Gate remediation tickets detected in: {summary}.")
    if pending_queue:
        reasons.append(f"{len(pending_queue)} pending batch queue episodes remain in batch_manifest.json.")

    reasons.append("You MUST self-remediate all failed gates and process remaining queue items before concluding.")

    print(json.dumps({
        "decision": "continue",
        "reason": " ".join(reasons)
    }))


if __name__ == "__main__":
    main()
