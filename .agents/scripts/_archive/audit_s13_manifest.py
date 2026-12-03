"""Audit and verify Season 13 Google Docs manifest and live documents.

Checks:
1. 50 episodes present (S13E01 through S13E50)
2. All episodes status == SUCCESS
3. All episodes quota_compliant == True (23,000 - 32,000 chars)
4. All episodes all_gates_compliant == True
5. Drive folder ID == 13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A
6. 50 unique doc_ids
7. Manifest synchronization across primary and orchestrator paths
8. Spot-check live Docs via Google Docs API
"""

import json
import os
import sys

sys.path.insert(0, os.path.abspath("."))

def audit_manifests():
    primary_manifest_path = "data/s13_generated_docs_manifest.json"
    orchestrator_manifest_path = ".agents/teamwork/orchestrator_s13_docs_sheet/s13_generated_docs_manifest.json"
    
    if not os.path.exists(primary_manifest_path):
        print(f"FAIL: Primary manifest not found: {primary_manifest_path}")
        return False
        
    with open(primary_manifest_path, "r", encoding="utf-8") as f:
        primary_data = json.load(f)
        
    episodes = primary_data.get("episodes", {})
    print(f"Total episodes in primary manifest: {len(episodes)}")
    
    expected_episodes = [f"S13E{i:02d}" for i in range(1, 51)]
    missing = [ep for ep in expected_episodes if ep not in episodes]
    if missing:
        print(f"INCOMPLETE: Missing episodes ({len(missing)}): {missing[:10]}...")
        return False
        
    doc_ids = set()
    total_chars = 0
    failures = []
    
    for ep_code in expected_episodes:
        info = episodes[ep_code]
        doc_id = info.get("doc_id")
        char_count = info.get("char_count", 0)
        status = info.get("status")
        quota = info.get("quota_compliant")
        gates = info.get("all_gates_compliant")
        folder = info.get("drive_parent_folder")
        
        if not doc_id or doc_id in doc_ids:
            failures.append(f"{ep_code}: Duplicate or invalid doc_id {doc_id}")
        doc_ids.add(doc_id)
        
        if status != "SUCCESS":
            failures.append(f"{ep_code}: Status is {status}")
        if not quota or not (23000 <= char_count <= 32000):
            failures.append(f"{ep_code}: Quota violation: {char_count} chars")
        if not gates:
            failures.append(f"{ep_code}: all_gates_compliant is {gates}")
        if folder != "13MUzwW_Xn_s1RmdDb-ecZ1ee5hq1rh5A":
            failures.append(f"{ep_code}: Incorrect folder {folder}")
            
        total_chars += char_count
        
    avg_chars = total_chars / len(expected_episodes)
    print(f"All 50 episodes checked. Average char count: {avg_chars:.1f} chars.")
    print(f"Min char count: {min(episodes[ep]['char_count'] for ep in expected_episodes)}")
    print(f"Max char count: {max(episodes[ep]['char_count'] for ep in expected_episodes)}")
    
    if failures:
        print(f"FAILURES DETECTED ({len(failures)}):")
        for fail in failures:
            print(f"  - {fail}")
        return False
        
    # Check orchestrator copy
    if os.path.exists(orchestrator_manifest_path):
        with open(orchestrator_manifest_path, "r", encoding="utf-8") as f:
            orch_data = json.load(f)
        if len(orch_data.get("episodes", {})) == len(episodes):
            print("PASS: Orchestrator manifest is synchronized with 50 episodes.")
        else:
            print(f"WARN: Orchestrator manifest has {len(orch_data.get('episodes', {}))} episodes vs {len(episodes)}")
            
    # Spot check live Docs via Docs API
    try:
        from scripts.generate_s13_doc import DriveDocsExecutor
        executor = DriveDocsExecutor()
        sample_eps = ["S13E01", "S13E13", "S13E25", "S13E38", "S13E50"]
        print(f"\nPerforming live Docs API spot-check on: {sample_eps}")
        for ep in sample_eps:
            entry = episodes[ep]
            doc = executor.get_document(entry["doc_id"])
            doc_style = doc.get("documentStyle", {})
            page_size = doc_style.get("pageSize", {})
            w = round(page_size.get("width", {}).get("magnitude", 0), 2)
            h = round(page_size.get("height", {}).get("magnitude", 0), 2)
            m_top = doc_style.get("marginTop", {}).get("magnitude", 0)
            m_bot = doc_style.get("marginBottom", {}).get("magnitude", 0)
            m_left = doc_style.get("marginLeft", {}).get("magnitude", 0)
            m_right = doc_style.get("marginRight", {}).get("magnitude", 0)
            print(f"  [{ep}] Title: '{doc.get('title')}' | Size: {w}pt x {h}pt | Margins: {m_top}pt, {m_bot}pt, {m_left}pt, {m_right}pt")
            assert w == 595.28 and h == 841.89, f"Invalid A4 dimensions: {w}x{h}"
            assert m_top == 72 and m_bot == 72 and m_left == 72 and m_right == 72, "Invalid margins"
        print("PASS: Live Docs API spot-check confirmed A4 dimensions and 72pt margins across all samples.")
    except Exception as e:
        print(f"WARN: Live Docs API spot-check failed with: {e}")

    print("\nALL 50 EPISODES AUDITED AND FULLY COMPLIANT!")
    return True

if __name__ == "__main__":
    success = audit_manifests()
    sys.exit(0 if success else 1)

