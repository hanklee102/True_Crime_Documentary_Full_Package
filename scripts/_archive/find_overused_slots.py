import json

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

targets = [
    's14e05_case_31_odontology_dental_cast_exhibit.jpg',
    's14e05_case_25_justin_newman_victim_portrait.jpg',
    's14e05_case_26_justin_newman_victim_headshot.jpg',
    's14e05_case_27_justin_newman_family_victim_photo.jpg'
]

for ov in tl['overlays']:
    src = ov.get('src', '')
    for t in targets:
        if t in src:
            print(f"{ov['id']}: [{ov['startSec']} - {ov['endSec']}] Trk{ov['trackIndex']} -> {t}")
