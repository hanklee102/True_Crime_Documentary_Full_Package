import json
import os
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

WORKSPACE = Path(r"d:\True_Crime_Documentary_Full_Package")
TIMELINE_PATH = WORKSPACE / "Remotion_Studio" / "public" / "timelines" / "s14e05.json"
TRANSCRIPT_PATH = WORKSPACE / "episodes" / "S14E05" / "ho_so_tai_lieu" / "Medical_Detectives_-Forensic_Files-_in_HD_-_Season_14-_Episode_5_-_A_Squire-s_Riches_transcript.json"

def main():
    print("=== INSPECTING S14E05 TIMELINE ===")
    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        tl = json.load(f)
        
    print(f"Composition: {tl.get('compositionId')}")
    print(f"DurationSec: {tl.get('durationSec')}")
    mt = tl.get("mainTrack", {})
    print(f"MainTrack: videoSrc={mt.get('videoSrc')}")
    print(f"MainTrack: trimBeforeSec={mt.get('trimBeforeSec')}")
    print(f"MainTrack: audioSrc={mt.get('audioSrc')}")
    print(f"MainTrack: scale={mt.get('scale')}, transX={mt.get('transX')}, transY={mt.get('transY')}")
    
    overlays = tl.get("overlays", [])
    print(f"Total overlays: {len(overlays)}")
    
    # Track breakdown
    tr_counts = {}
    for o in overlays:
        tr = o.get("trackIndex", 2)
        tr_counts[tr] = tr_counts.get(tr, 0) + 1
    print(f"Track counts: {tr_counts}")
    
    # Ken burns breakdown
    kb_counts = {}
    for o in overlays:
        kb = o.get("kenBurns", "none")
        kb_counts[kb] = kb_counts.get(kb, 0) + 1
    print(f"Ken Burns counts: {kb_counts}")
    
    # Transitions
    t_stage1 = [o for o in overlays if o.get("startSec", 0) <= 20.0 and o.get("transitionFrames", 0) > 0]
    t_after_stage1 = [o for o in overlays if o.get("startSec", 0) > 20.0 and o.get("transitionFrames", 0) > 0]
    print(f"Transitions in Stage 1 (<=20s): {len(t_stage1)}")
    print(f"Transitions after Stage 1 (>20s): {len(t_after_stage1)}")
    if t_after_stage1:
        for o in t_after_stage1:
            print(f"  Violation transition: slot={o.get('slot')} start={o.get('startSec')} src={o.get('src')}")
            
    # HUD overlays
    print("\n--- HUD Overlays ---")
    for o in overlays:
        if "hud" in o.get("src", "").lower():
            print(f"Slot {o.get('slot')}: {o.get('src')} [{o.get('startSec')}s - {o.get('endSec')}s] kb={o.get('kenBurns')} zoomStart={o.get('zoomStart')} zoomEnd={o.get('zoomEnd')}")
            
    # Witness cutaways
    print("\n--- Witness Cutaway Overlays ---")
    for o in overlays:
        if "witness_cutaway" in o.get("src", "").lower():
            print(f"Slot {o.get('slot')}: {o.get('src')} [{o.get('startSec')}s - {o.get('endSec')}s]")
            
    # Find all gaps (Track V1 exposure)
    cursor = 0.0
    gaps = []
    # Sort overlays by startSec
    sorted_ov = sorted(overlays, key=lambda x: x.get("startSec", 0))
    for o in sorted_ov:
        s = o.get("startSec", 0)
        e = o.get("endSec", 0)
        if s > cursor + 0.05:
            gaps.append((round(cursor, 3), round(s, 3), round(s - cursor, 3)))
        cursor = max(cursor, e)
    dur = tl.get("durationSec", 1166.1)
    if dur > cursor + 0.05:
        gaps.append((round(cursor, 3), round(dur, 3), round(dur - cursor, 3)))
        
    print(f"\nTotal uncovered gaps (opening to Track V1): {len(gaps)}")
    post_150_gaps = [g for g in gaps if g[0] >= 150.0]
    print(f"Post-150s witness gaps: {len(post_150_gaps)}")
    invalid_gaps = [g for g in post_150_gaps if not (1.95 <= g[2] <= 4.05)]
    print(f"Invalid witness gap durations (outside [2.0, 4.0]): {len(invalid_gaps)}")
    for g in invalid_gaps[:10]:
        print(f"  Gap {g[0]}s - {g[1]}s (dur={g[2]}s)")
        
    # Overlays at specific timestamps
    test_points = [24.0, 35.0, 65.5, 375.0, 420.0, 426.0, 483.0]
    print("\n--- Active Overlays & Track V1 Raw Time at Test Points ---")
    trim_before = mt.get("trimBeforeSec", 40.0)
    for tp in test_points:
        raw_v1_t = tp + trim_before
        active = [o for o in overlays if o.get("startSec", 0) <= tp < o.get("endSec", 0)]
        print(f"\n[Timeline t = {tp}s] -> Track V1 raw video t = {raw_v1_t}s:")
        if not active:
            print("  NO OVERLAY (Track V1 exposed!)")
        else:
            for a in active:
                print(f"  Track {a.get('trackIndex')} | {a.get('type')} | slot={a.get('slot')} | [{a.get('startSec')}s - {a.get('endSec')}s] | {a.get('src')}")

    # Inspect Transcript around key moments
    if TRANSCRIPT_PATH.exists():
        print("\n--- Transcript Inspection (0s - 120s) ---")
        with open(TRANSCRIPT_PATH, "r", encoding="utf-8") as tf:
            tr_data = json.load(tf)
        segments = tr_data.get("segments", [])
        for s in segments:
            if s.get("start", 0) <= 120:
                print(f"  [{s.get('start'):.2f}s - {s.get('end'):.2f}s] {s.get('text')}")

if __name__ == "__main__":
    main()
