import json
import os

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

# Count current usage of every photo in timeline
photo_counts = {}
for ov in tl.get('overlays', []):
    src = str(ov.get("src", "")).strip()
    is_photo = (
        ov.get("type") == "IMAGE"
        or src.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
        or "public_case_photos" in src
    )
    if is_photo:
        base = os.path.basename(src)
        photo_counts[base] = photo_counts.get(base, 0) + 1

# List all available photos in the 5 subfolders
all_photos = {}
for folder in ['nan_nhan', 'hung_thu', 'boi_canh', 'chung_cu_phap_y', 'nhan_chung_dieu_tra']:
    p = os.path.join('episodes', 'S14E05', folder)
    for f in os.listdir(p):
        if f.endswith(('.jpg', '.png')):
            all_photos[f] = f"media/episodes/S14E05/{folder}/{f}"

print("=== Photo usage counts ===")
under_used = []
for f, path in sorted(all_photos.items()):
    cnt = photo_counts.get(f, 0)
    print(f"{f}: {cnt} uses")
    if cnt < 2:
        under_used.append((f, path, cnt))

print(f"\nTotal available photos: {len(all_photos)}")
print(f"Total under-used photos (< 2): {len(under_used)}")
for f, path, cnt in under_used:
    print(f"  {f} ({cnt} uses) -> {path}")
