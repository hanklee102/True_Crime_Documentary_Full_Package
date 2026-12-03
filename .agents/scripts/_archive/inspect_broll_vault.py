"""
Indexes B-roll clips in Video_Vu_An/
"""
import glob
import os
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

vault_dir = Path("d:/True_Crime_Documentary_Full_Package/Video_Vu_An")
categories = [d for d in vault_dir.iterdir() if d.is_dir()]
print(f"Total categories: {len(categories)}")

clips = []
for cat in categories:
    cat_clips = list(cat.glob("*.mp4"))
    print(f"  {cat.name}: {len(cat_clips)} clips")
    for c in cat_clips:
        clips.append({
            "category": cat.name,
            "filename": c.name,
            "path": str(c),
            "size_mb": round(c.stat().st_size / (1024 * 1024), 2),
        })

print(f"\nTotal B-roll clips indexed: {len(clips)}")
with open("d:/True_Crime_Documentary_Full_Package/assets/broll_cache/broll_vault_index.json", "w", encoding="utf-8") as f:
    json.dump({"total": len(clips), "clips": clips}, f, indent=2, ensure_ascii=False)
