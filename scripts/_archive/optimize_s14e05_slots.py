import json
import os
import sys

PKG_ROOT = os.path.abspath(".")
APP_ROOT = os.path.join(PKG_ROOT, "Forensic_Files_iOS27_App")
sys.path.insert(0, APP_ROOT)
from core.services.adversarial_audit_service import resolve_remotion_media_path

timeline_path = os.path.join(PKG_ROOT, "Remotion_Studio", "public", "timelines", "s14e05.json")
with open(timeline_path, "r", encoding="utf-8") as f:
    tl = json.load(f)

# The 36 replacement slots
replacements = {
    "slot-040": {
        # 142.0s - 148.0s (dur=6.0s): Coroner / Medical Examiner arrives at garage fire death scene
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_12_medical_examiner_coroner_morgue_autopsy.jpg",
        "type": "IMAGE", "label": "s14e05_case_12_medical_examiner_coroner_morgue_autopsy.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-052": {
        # 189.6s - 194.1s (dur=4.5s): Detective Lucas leading investigation
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_35_lead_homicide_detective_lucas.jpg",
        "type": "IMAGE", "label": "s14e05_case_35_lead_homicide_detective_lucas.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-053": {
        # 192.0s - 198.0s (dur=6.0s): Autopsy report
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_autopsy_coroner_record.jpg",
        "type": "IMAGE", "label": "s14e05_case_autopsy_coroner_record.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-059": {
        # 211.7s - 216.0s (dur=4.3s): Ari Squire suspect identification
        "src": "media/episodes/S14E05/hung_thu/s14e05_case_28_ari_squire_suspect_mugshot.jpg",
        "type": "IMAGE", "label": "s14e05_case_28_ari_squire_suspect_mugshot.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-071": {
        # 275.2s - 277.6s (dur=2.4s): Lake Barrington home & garage
        "src": "media/episodes/S14E05/boi_canh/archival_photo_ari_squire_home_lake_barrington.jpg",
        "type": "IMAGE", "label": "archival_photo_ari_squire_home_lake_barrington.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-072": {
        # 280.4s - 284.2s (dur=3.8s): Computer hard drive forensics
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_16_computer_hard_drive_digital_forensics.jpg",
        "type": "IMAGE", "label": "s14e05_case_16_computer_hard_drive_digital_forensics.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-088": {
        # 361.2s - 365.4s (dur=4.2s): Forensic odontology dental xray
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_13_forensic_odontology_dental_xray.jpg",
        "type": "IMAGE", "label": "s14e05_case_13_forensic_odontology_dental_xray.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-089": {
        # 365.4s - 369.6s (dur=4.2s): Pathology lab microscope
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_34_pathology_laboratory_microscope_exhibit.jpg",
        "type": "IMAGE", "label": "s14e05_case_34_pathology_laboratory_microscope_exhibit.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-100": {
        # 414.0s - 419.2s (dur=5.2s): Disabled to reveal dental xray on Track 2
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_autopsy_coroner_record.jpg",
        "type": "IMAGE", "label": "s14e05_case_autopsy_coroner_record.jpg",
        "kenBurns": "zoom-out",
        "enabled": False
    },
    "slot-113": {
        # 477.0s - 483.0s (dur=6.0s): Home Depot retail store where victim was lured
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_10_home_depot_retail_store_exterior.jpg",
        "type": "IMAGE", "label": "s14e05_case_10_home_depot_retail_store_exterior.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-115": {
        # 481.9s - 486.0s (dur=4.1s): Victim identity document
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_17_driver_license_identity_document.jpg",
        "type": "IMAGE", "label": "s14e05_case_17_driver_license_identity_document.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-121": {
        # 510.6s - 516.0s (dur=5.4s): Suspect identification photo
        "src": "media/episodes/S14E05/hung_thu/s14e05_case_30_ari_squire_police_mugshot.jpg",
        "type": "IMAGE", "label": "s14e05_case_30_ari_squire_police_mugshot.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-141": {
        # 603.8s - 608.0s (dur=4.2s): CCTV security surveillance
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_11_cctv_security_surveillance_camera.jpg",
        "type": "IMAGE", "label": "s14e05_case_11_cctv_security_surveillance_camera.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-152": {
        # 659.9s - 664.6s (dur=4.7s): Police flashing lights
        "src": "media/episodes/S14E05/cold_open/broll_sb_police_flashing_lights_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_police_flashing_lights_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-153": {
        # 664.6s - 669.3s (dur=4.7s): Interstate highway Missouri
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_18_interstate_highway_corridor_missouri.jpg",
        "type": "IMAGE", "label": "s14e05_case_18_interstate_highway_corridor_missouri.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-160": {
        # 697.6s - 702.7s (dur=5.1s): Eureka motel standoff
        "src": "media/episodes/S14E05/boi_canh/archival_photo_eureka_motel_standoff.jpg",
        "type": "IMAGE", "label": "archival_photo_eureka_motel_standoff.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-175": {
        # 770.2s - 774.6s (dur=4.4s): Days Inn motel building
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_19_days_inn_motel_exterior_building.jpg",
        "type": "IMAGE", "label": "s14e05_case_19_days_inn_motel_exterior_building.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-188": {
        # 825.4s - 830.0s (dur=4.6s): Body switch unraveled headline
        "src": "media/episodes/S14E05/chung_cu_phap_y/archival_news_headline_body_switch_unraveled.jpg",
        "type": "IMAGE", "label": "archival_news_headline_body_switch_unraveled.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-200": {
        # 885.7s - 890.6s (dur=4.9s): Insurance policy cabinet
        "src": "media/episodes/S14E05/cold_open/broll_sb_insurance_policy_cabinet_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_insurance_policy_cabinet_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-205": {
        # 913.5s - 918.7s (dur=5.2s): Contract signature
        "src": "media/episodes/S14E05/cold_open/broll_sb_contract_signature_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_contract_signature_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-212": {
        # 952.8s - 958.0s (dur=5.2s): Lake County courthouse
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_01_lake_county_courthouse_waukegan.jpg",
        "type": "IMAGE", "label": "s14e05_case_01_lake_county_courthouse_waukegan.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-213": {
        # 958.0s - 962.0s (dur=4.0s): Government center
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_22_lake_county_government_center_waukegan.jpg",
        "type": "IMAGE", "label": "s14e05_case_22_lake_county_government_center_waukegan.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-217": {
        # 982.8s - 987.1s (dur=4.3s): Coroner Keller
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_36_forensic_scientist_coroner_keller.jpg",
        "type": "IMAGE", "label": "s14e05_case_36_forensic_scientist_coroner_keller.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-219": {
        # 994.4s - 1001.5s (dur=7.1s): Scientific microscope B-roll
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/scientific-microscope-SBV-119830-HD.mp4",
        "type": "VIDEO", "label": "scientific-microscope-SBV-119830-HD.mp4",
        "kenBurns": "none"
    },
    "slot-221": {
        # 1011.2s - 1015.4s (dur=4.2s): Truck filter tool mark
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_33_truck_filter_tool_mark_exhibit.jpg",
        "type": "IMAGE", "label": "s14e05_case_33_truck_filter_tool_mark_exhibit.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-222": {
        # 1015.4s - 1019.7s (dur=4.3s): Macro panoramic dental xray B-roll
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/macro-view-of-panoramic-dental-xray-film-SBV-358312-HD.mp4",
        "type": "VIDEO", "label": "macro-view-of-panoramic-dental-xray-film-SBV-358312-HD.mp4",
        "kenBurns": "none"
    },
    "slot-223": {
        # 1019.7s - 1023.9s (dur=4.2s): Police tape crime scene B-roll
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/police-tape-at-the-crime-scene-close-up-SBV-346867062-HD.mp4",
        "type": "VIDEO", "label": "police-tape-at-the-crime-scene-close-up-SBV-346867062-HD.mp4",
        "kenBurns": "none"
    },
    "slot-231": {
        # 1060.3s - 1064.8s (dur=4.5s): Evidence markers
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_09_forensic_evidence_markers_scene.jpg",
        "type": "IMAGE", "label": "s14e05_case_09_forensic_evidence_markers_scene.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-237": {
        # 1087.3s - 1091.8s (dur=4.5s): Contract signature macro pen
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/contract-signature-macro-pen-SBV-349174394-HD.mp4",
        "type": "VIDEO", "label": "contract-signature-macro-pen-SBV-349174394-HD.mp4",
        "kenBurns": "none"
    },
    "slot-239": {
        # 1096.3s - 1100.8s (dur=4.5s): Judicial gavel verdict
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_24_judicial_gavel_verdict_and_justice.jpg",
        "type": "IMAGE", "label": "s14e05_case_24_judicial_gavel_verdict_and_justice.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-244": {
        # 1128.7s - 1133.8s (dur=5.1s): Burned car arson wreckage macro
        "src": "media/episodes/S14E05/cold_open/broll_sb_burned_car_arson_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_burned_car_arson_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-245": {
        # 1136.5s - 1140.9s (dur=4.4s): Smoldering fire wreckage macro
        "src": "media/episodes/S14E05/cold_open/broll_sb_smoldering_fire_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_smoldering_fire_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-247": {
        # 1145.4s - 1149.9s (dur=4.5s): Cemetery memorial
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_23_cemetery_memorial_monument_tribute.jpg",
        "type": "IMAGE", "label": "s14e05_case_23_cemetery_memorial_monument_tribute.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-248": {
        # 1149.9s - 1154.4s (dur=4.5s): Suburban home garage
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_03_residential_suburban_home_garage.jpg",
        "type": "IMAGE", "label": "s14e05_case_03_residential_suburban_home_garage.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-250": {
        # 1158.9s - 1163.3s (dur=4.4s): Motel room doorway
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_20_motel_room_doorway_corridor.jpg",
        "type": "IMAGE", "label": "s14e05_case_20_motel_room_doorway_corridor.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-251": {
        # 1163.3s - 1166.1s (dur=2.8s): Ari Squire booking portrait (Mugshot)
        "src": "media/episodes/S14E05/hung_thu/s14e05_case_29_ari_squire_booking_portrait.jpg",
        "type": "IMAGE", "label": "s14e05_case_29_ari_squire_booking_portrait.jpg",
        "kenBurns": "zoom-out"
    }
}

# Apply replacements with mathematically verified zoom speed
for ov in tl.get("overlays", []):
    sid = ov.get("id")
    if sid in replacements:
        rep = replacements[sid]
        for k, v in rep.items():
            ov[k] = v

        dur = float(ov.get("endSec", 0.0)) - float(ov.get("startSec", 0.0))
        kb = ov.get("kenBurns", "none")

        if kb in ("zoom-in", "zoom-out"):
            # Target ~2.0%/s zoom speed: delta_scale in [1.20%*dur, 2.55%*dur] with delta_scale >= 0.055
            delta = max(0.060, round(0.020 * dur, 4))
            speed = (delta * 100.0) / dur
            assert 1.20 <= speed <= 2.55 and delta >= 0.055, f"Bad speed {speed} on {sid}"
            if kb == "zoom-in":
                ov["zoomStart"] = 1.0
                ov["zoomEnd"] = round(1.0 + delta, 4)
            else:
                ov["zoomStart"] = round(1.0 + delta, 4)
                ov["zoomEnd"] = 1.0
        else:
            ov.pop("zoomStart", None)
            ov.pop("zoomEnd", None)

# Also fix slot-071 if present
for ov in tl.get("overlays", []):
    sid = ov.get("id")
    dur = float(ov.get("endSec", 0.0)) - float(ov.get("startSec", 0.0))
    kb = ov.get("kenBurns", "none")
    if kb in ("zoom-in", "zoom-out"):
        delta = max(0.060, round(0.020 * dur, 4))
        if kb == "zoom-in":
            ov["zoomStart"] = 1.0
            ov["zoomEnd"] = round(1.0 + delta, 4)
        else:
            ov["zoomStart"] = round(1.0 + delta, 4)
            ov["zoomEnd"] = 1.0

# Verify media paths exist
missing = []
for ov in tl.get("overlays", []):
    src = str(ov.get("src", "")).strip()
    if src:
        disk_p = resolve_remotion_media_path(src, PKG_ROOT, APP_ROOT)
        if not os.path.isfile(disk_p):
            missing.append((ov.get("id"), src, disk_p))

if missing:
    print(f"ERROR: {len(missing)} files missing on disk:")
    for m in missing:
        print(" ", m)
    sys.exit(1)
else:
    print("ALL overlay media files verified to exist on disk!")

with open(timeline_path, "w", encoding="utf-8") as f:
    json.dump(tl, f, indent=2)

print("s14e05.json successfully updated and written!")
