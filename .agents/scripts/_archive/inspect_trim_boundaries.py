"""
Inspects Whisper transcript boundaries for S29E09.
"""
import json
import sys

sys.stdout.reconfigure(encoding="utf-8")

manifest_path = "d:/True_Crime_Documentary_Full_Package/downloads/Paula_Zahn_Original/s29e09_trim_manifest.json"
with open(manifest_path, "r", encoding="utf-8") as f:
    data = json.load(f)

print(f"Total segments: {len(data['segments'])}")
print(f"Raw duration: {data['raw_duration_sec']:.2f}s")

print("\n--- FIRST 35 SEGMENTS (Opening 0s - 200s) ---")
for s in data["segments"][:35]:
    print(f"[{s['start']:6.2f}s - {s['end']:6.2f}s] {s['text']}")

print("\n--- LAST 10 SEGMENTS (Closing 2400s - End) ---")
for s in data["segments"][-10:]:
    print(f"[{s['start']:6.2f}s - {s['end']:6.2f}s] {s['text']}")
