#!/usr/bin/env python3
"""
Antigravity 2.0 Lifecycle Hook: PostInvocation Audit Trigger
Location: scripts/hooks/post_invocation_audit.py

Input: stdin JSON (invocationNum, initialNumSteps, conversationId, lastUserInput, etc.)
Output: stdout JSON ({"injectSteps": [...], "terminationBehavior": "force_continue"|""})
"""
import glob
import json
import os
import re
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
AUDIT_LOG_STATE = os.path.join(WORKSPACE_ROOT, ".agents", ".hook_state", "audit_hook_state.json")


def load_audit_state() -> dict:
    if os.path.isfile(AUDIT_LOG_STATE):
        try:
            with open(AUDIT_LOG_STATE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    if not isinstance(data.get("last_audited_mtimes"), dict):
                        data["last_audited_mtimes"] = {}
                    return data
        except Exception:
            pass
    return {"last_audited_mtimes": {}}


def save_audit_state(state: dict) -> None:
    os.makedirs(os.path.dirname(AUDIT_LOG_STATE), exist_ok=True)
    try:
        with open(AUDIT_LOG_STATE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except Exception:
        pass


def detect_modified_drafts() -> list:
    drafts_root = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts")
    if not os.path.isdir(drafts_root):
        return []

    state = load_audit_state()
    last_mtimes = state.get("last_audited_mtimes", {})
    modified = []

    for draft_dir in glob.glob(os.path.join(drafts_root, "*")):
        if not os.path.isdir(draft_dir):
            continue
        content_json = os.path.join(draft_dir, "draft_content.json")
        if os.path.isfile(content_json):
            mtime = os.path.getmtime(content_json)
            draft_name = os.path.basename(draft_dir)
            if draft_name not in last_mtimes or mtime > last_mtimes[draft_name]:
                # Extract episode ID from draft name (e.g. Forensic_Files_S14E01_V4 -> S14E01)
                m = re.search(r"(S\d{2}E\d{2})", draft_name, re.IGNORECASE)
                ep_id = m.group(1).upper() if m else None
                modified.append({"draft_name": draft_name, "episode_id": ep_id, "mtime": mtime})

    return modified


def main():
    try:
        raw_input = sys.stdin.read()
        parsed = json.loads(raw_input) if raw_input.strip() else {}
        payload = parsed if isinstance(parsed, dict) else {}
    except Exception:
        payload = {}

    modified_drafts = detect_modified_drafts()

    if not modified_drafts:
        print(json.dumps({"injectSteps": [], "terminationBehavior": ""}))
        return

    # Check if audit report is newer than draft for these episodes
    needs_audit = []
    state = load_audit_state()
    last_mtimes = state.get("last_audited_mtimes", {})

    for item in modified_drafts:
        ep_id = item["episode_id"]
        if not ep_id:
            continue
        audit_report = os.path.join(
            WORKSPACE_ROOT, "episodes", ep_id, "thanh_pham_kiem_dinh", "extended_8gate_audit_report.json"
        )
        if not os.path.isfile(audit_report) or os.path.getmtime(audit_report) < item["mtime"]:
            if ep_id not in needs_audit:
                needs_audit.append(ep_id)
        else:
            # Already audited
            last_mtimes[item["draft_name"]] = item["mtime"]

    state["last_audited_mtimes"] = last_mtimes
    save_audit_state(state)

    if not needs_audit:
        print(json.dumps({"injectSteps": [], "terminationBehavior": ""}))
        return

    # Inject reminder and force continuation
    ep_list = ", ".join(needs_audit)
    cmd_example = f"python scripts/audit_episode_adversarial.py --episode {needs_audit[0]}"
    inject_msg = (
        f"[8-GATE AUDIT MANDATORY GATEKEEPER] CapCut draft modifications detected for {ep_list}. "
        f"You MUST execute the 8-Gate Adversarial Quality Audit before completing your task:\n"
        f"  `{cmd_example}`\n"
        f"Verify that all 8 gates pass and zero remediation tickets remain."
    )

    print(json.dumps({
        "injectSteps": [
            {
                "ephemeralMessage": inject_msg
            }
        ],
        "terminationBehavior": "force_continue"
    }))


if __name__ == "__main__":
    main()
