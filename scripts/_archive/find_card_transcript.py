import json

with open('episodes/S14E05/ho_so_tai_lieu/s14e05_whisper_transcript.json', 'r', encoding='utf-8') as f:
    data = json.load(f)

print("=== 460s - 500s ===")
for s in data.get('segments', []):
    if 460 <= s['start'] <= 500:
        print(f"[{s['start']:.2f}s - {s['end']:.2f}s]: {s.get('text', '')}")

print("\n=== 870s - 915s ===")
for s in data.get('segments', []):
    if 870 <= s['start'] <= 915:
        print(f"[{s['start']:.2f}s - {s['end']:.2f}s]: {s.get('text', '')}")

