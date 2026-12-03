import json
from pathlib import Path

episodes = ["S13E03", "S13E40", "S14E07", "S14E13", "S14E19", "S14E20"]

for ep in episodes:
    dossier_path = Path(f"episodes/{ep}/ho_so_tai_lieu/case_dossier.json")
    print(f"\n=================== {ep} ===================")
    if dossier_path.exists():
        with open(dossier_path, "r", encoding="utf-8") as f:
            d = json.load(f)
            print("Case Name:", d.get("case_name") or d.get("episode_title"))
            print("Victim:", d.get("victim"))
            print("Perpetrator/Suspect:", d.get("perpetrator") or d.get("suspect"))
    else:
        print("Dossier not found at", dossier_path)
