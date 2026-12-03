#!/usr/bin/env python3
r"""
Surgical Remediation of Gate 7 Portrait Collisions across Season 13 episodes:
- S13E12: Purge s13e12_hung_thu_03 (leaves 01, 02)
- S13E25: Purge s13e25_nan_nhan_03 and s13e25_hung_thu_04 (leaves nan 01,02 and hung 01,02,03)
- S13E26: Purge s13e26_hung_thu_03 (leaves 01, 02)
- S13E28: In draft replace hung_thu_01 with hung_thu_03; purge s13e28_hung_thu_01
- S13E36: Purge s13e36_nan_nhan_04 (leaves 01, 02, 03)
- S13E41: Purge s13e41_hung_thu_03 and 04 (leaves 01, 02)
- S13E42: Purge s13e42_hung_thu_04 (leaves 01, 02, 03)
- S13E48: In draft replace nan_nhan_02 with nan_nhan_03; purge s13e48_nan_nhan_02
"""

import os
import sys
import glob
import json

WORKSPACE_ROOT = r"d:\True_Crime_Documentary_Full_Package"
WS_DRAFTS = os.path.join(WORKSPACE_ROOT, "CapCut_Drafts")
LOCAL_DRAFTS = os.path.expandvars(r"%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft")

def purge_file_everywhere(filename: str):
    matches = glob.glob(os.path.join(WORKSPACE_ROOT, "**", filename), recursive=True)
    for p in matches:
        try:
            os.remove(p)
            print(f"[+] Purged: {p}")
        except Exception as exc:
            print(f"[-] Failed to purge {p}: {exc}")

def update_draft_photo_reference(ep_id: str, old_fn: str, new_fn: str):
    prefix = f"Forensic_Files_{ep_id}_"
    candidates = [d for d in os.listdir(WS_DRAFTS) if d.startswith(prefix) and "V4" in d]
    if not candidates:
        print(f"[-] No draft found for {ep_id}")
        return
    d_name = candidates[0]
    ws_dir = os.path.join(WS_DRAFTS, d_name)
    lc_dir = os.path.join(LOCAL_DRAFTS, d_name)

    for base_dir in [ws_dir, lc_dir]:
        if not os.path.isdir(base_dir):
            continue
        for target_json in ["draft_content.json", "draft_info.json"]:
            jp = os.path.join(base_dir, target_json)
            if not os.path.isfile(jp):
                continue
            with open(jp, "r", encoding="utf-8") as f:
                content = json.load(f)
            modified = False
            for mat in content.get("materials", {}).get("videos", []):
                p = mat.get("path", "")
                if old_fn in p:
                    mat["path"] = p.replace(old_fn, new_fn)
                    modified = True
            if modified:
                with open(jp, "w", encoding="utf-8") as f:
                    json.dump(content, f, ensure_ascii=False)
                print(f"[+] Updated {jp}: replaced {old_fn} with {new_fn}")

        # Also update sequence payload inside Timelines/<main_id>/draft_content.json
        pj_path = os.path.join(base_dir, "Timelines", "project.json")
        if os.path.isfile(pj_path):
            with open(pj_path, "r", encoding="utf-8") as pf:
                pj = json.load(pf)
            main_id = pj.get("main_timeline_id")
            if main_id:
                sub_dc = os.path.join(base_dir, "Timelines", main_id, "draft_content.json")
                if os.path.isfile(sub_dc):
                    with open(sub_dc, "r", encoding="utf-8") as f:
                        sub_content = json.load(f)
                    sub_mod = False
                    for mat in sub_content.get("materials", {}).get("videos", []):
                        p = mat.get("path", "")
                        if old_fn in p:
                            mat["path"] = p.replace(old_fn, new_fn)
                            sub_mod = True
                    if sub_mod:
                        with open(sub_dc, "w", encoding="utf-8") as f:
                            json.dump(sub_content, f, ensure_ascii=False)
                        print(f"[+] Updated sub-sequence {sub_dc}")

def main():
    print("======================================================================")
    print("STARTING SURGICAL REMEDIATION FOR 8 REMAINING GATE 7 EPISODES")
    print("======================================================================")

    # 1. S13E12
    print("\n--- Remediating S13E12 ---")
    purge_file_everywhere("s13e12_hung_thu_03_suspect_mugshot_16x9.jpg")

    # 2. S13E25
    print("\n--- Remediating S13E25 ---")
    purge_file_everywhere("s13e25_nan_nhan_03_victim_portrait_16x9.jpg")
    purge_file_everywhere("s13e25_hung_thu_04_suspect_mugshot_16x9.jpg")

    # 3. S13E26
    print("\n--- Remediating S13E26 ---")
    purge_file_everywhere("s13e26_hung_thu_03_suspect_mugshot_16x9.jpg")

    # 4. S13E28
    print("\n--- Remediating S13E28 ---")
    update_draft_photo_reference("S13E28", "s13e28_hung_thu_01_suspect_mugshot_16x9.jpg", "s13e28_hung_thu_03_suspect_mugshot_16x9.jpg")
    purge_file_everywhere("s13e28_hung_thu_01_suspect_mugshot_16x9.jpg")

    # 5. S13E36
    print("\n--- Remediating S13E36 ---")
    purge_file_everywhere("s13e36_nan_nhan_04_victim_portrait_16x9.jpg")

    # 6. S13E41
    print("\n--- Remediating S13E41 ---")
    purge_file_everywhere("s13e41_hung_thu_03_suspect_mugshot_16x9.jpg")
    purge_file_everywhere("s13e41_hung_thu_04_suspect_mugshot_16x9.jpg")

    # 7. S13E42
    print("\n--- Remediating S13E42 ---")
    purge_file_everywhere("s13e42_hung_thu_04_suspect_mugshot_16x9.jpg")

    # 8. S13E48
    print("\n--- Remediating S13E48 ---")
    update_draft_photo_reference("S13E48", "s13e48_nan_nhan_02_victim_portrait_16x9.jpg", "s13e48_nan_nhan_03_victim_portrait_16x9.jpg")
    purge_file_everywhere("s13e48_nan_nhan_02_victim_portrait_16x9.jpg")

    print("\n======================================================================")
    print("SURGICAL REMEDIATION FINISHED.")
    print("======================================================================")

if __name__ == "__main__":
    main()
