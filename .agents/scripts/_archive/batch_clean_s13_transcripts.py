import json
from pathlib import Path

def is_synthetic_line(text):
    if not text: return False
    t_low = text.lower()
    synthetic_phrases = [
        "opened the forensic file on",
        "investigators examined the crime scene where",
        "forensic analysts collected trace evidence and documented every surface",
        "crime lab testing focused on",
        "meanwhile, investigators examined the background and alibi provided by",
        "additional forensic testing revealed",
        "finally, luminol chemiluminescence blood detection",
    ]
    return any(p in t_low for p in synthetic_phrases)

episodes_dir = Path("episodes")
cleaned_files = 0
purged_segments_total = 0

for ep_dir in sorted(episodes_dir.iterdir()):
    if not ep_dir.is_dir() or not ep_dir.name.startswith("S13"):
        continue
    
    ho_so = ep_dir / "ho_so_tai_lieu"
    if not ho_so.is_dir():
        continue
    
    # Clean transcript files
    for tf in ho_so.glob("*transcript*.json"):
        try:
            with open(tf, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            is_dict = isinstance(data, dict)
            segs = data.get("segments", []) if is_dict else data
            
            clean_segs = [s for s in segs if not is_synthetic_line(s.get("text", ""))]
            purged = len(segs) - len(clean_segs)
            if purged > 0:
                if is_dict:
                    data["segments"] = clean_segs
                    out_data = data
                else:
                    out_data = clean_segs
                with open(tf, "w", encoding="utf-8") as f:
                    json.dump(out_data, f, indent=2, ensure_ascii=False)
                cleaned_files += 1
                purged_segments_total += purged
                print(f"Purged {purged} synthetic segments from {ep_dir.name}/{tf.name} (remaining: {len(clean_segs)})")
        except Exception as e:
            print(f"Error cleaning {tf}: {e}")

    # Clean visual_script.json if present
    vs_p = ho_so / "visual_script.json"
    if vs_p.exists():
        try:
            with open(vs_p, "r", encoding="utf-8") as f:
                vs_data = json.load(f)
            if isinstance(vs_data, list):
                clean_vs = [s for s in vs_data if not is_synthetic_line(s.get("speech_text", "")) and not is_synthetic_line(s.get("text", ""))]
                purged_vs = len(vs_data) - len(clean_vs)
                if purged_vs > 0:
                    with open(vs_p, "w", encoding="utf-8") as f:
                        json.dump(clean_vs, f, indent=2, ensure_ascii=False)
                    print(f"Purged {purged_vs} synthetic slots from {ep_dir.name}/visual_script.json (remaining: {len(clean_vs)})")
            elif isinstance(vs_data, dict) and "scenes" in vs_data:
                clean_scenes = [s for s in vs_data["scenes"] if not is_synthetic_line(s.get("speech_text", "")) and not is_synthetic_line(s.get("text", ""))]
                purged_vs = len(vs_data["scenes"]) - len(clean_scenes)
                if purged_vs > 0:
                    vs_data["scenes"] = clean_scenes
                    with open(vs_p, "w", encoding="utf-8") as f:
                        json.dump(vs_data, f, indent=2, ensure_ascii=False)
                    print(f"Purged {purged_vs} synthetic scenes from {ep_dir.name}/visual_script.json (remaining: {len(clean_scenes)})")
        except Exception as e:
            print(f"Error cleaning {vs_p}: {e}")

    # Clean witness_index.json if present
    wi_p = ho_so / "witness_index.json"
    if wi_p.exists():
        try:
            with open(wi_p, "r", encoding="utf-8") as f:
                wi_data = json.load(f)
            if isinstance(wi_data, list):
                clean_wi = [w for w in wi_data if not is_synthetic_line(w.get("transcript_excerpt", ""))]
                purged_wi = len(wi_data) - len(clean_wi)
                if purged_wi > 0:
                    with open(wi_p, "w", encoding="utf-8") as f:
                        json.dump(clean_wi, f, indent=2, ensure_ascii=False)
                    print(f"Purged {purged_wi} synthetic witnesses from {ep_dir.name}/witness_index.json (remaining: {len(clean_wi)})")
            elif isinstance(wi_data, dict) and "witnesses" in wi_data:
                clean_wi = [w for w in wi_data["witnesses"] if not is_synthetic_line(w.get("transcript_excerpt", ""))]
                purged_wi = len(wi_data["witnesses"]) - len(clean_wi)
                if purged_wi > 0:
                    wi_data["witnesses"] = clean_wi
                    with open(wi_p, "w", encoding="utf-8") as f:
                        json.dump(wi_data, f, indent=2, ensure_ascii=False)
                    print(f"Purged {purged_wi} synthetic witnesses from {ep_dir.name}/witness_index.json (remaining: {len(clean_wi)})")
        except Exception as e:
            print(f"Error cleaning {wi_p}: {e}")

# Clean broll_cache transcripts as well
broll_trans = Path("Forensic_Files_iOS27_App/assets/broll_cache/transcripts")
if broll_trans.is_dir():
    for tf in broll_trans.glob("*.json"):
        try:
            with open(tf, "r", encoding="utf-8") as f:
                data = json.load(f)
            is_dict = isinstance(data, dict)
            segs = data.get("segments", []) if is_dict else data
            clean_segs = [s for s in segs if not is_synthetic_line(s.get("text", ""))]
            purged = len(segs) - len(clean_segs)
            if purged > 0:
                out_data = data if is_dict else clean_segs
                if is_dict: out_data["segments"] = clean_segs
                with open(tf, "w", encoding="utf-8") as f:
                    json.dump(out_data, f, indent=2, ensure_ascii=False)
                cleaned_files += 1
                purged_segments_total += purged
                print(f"Purged {purged} synthetic segments from broll_cache/{tf.name}")
        except Exception as e:
            pass

print(f"\nCleanup complete. Cleaned {cleaned_files} files, purged {purged_segments_total} synthetic segments.")
