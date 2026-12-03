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

# 1. Update mainTrack per M2 specs
tl["durationSec"] = 1180.467
main = tl.get("mainTrack", {})
main["videoSrc"] = "media/episodes/S14E05/video_xuat/Forensic_Files_S14E05_TrackV1_Synced.mp4"
main["trimBeforeSec"] = 0.0
main["part1DurationSec"] = 1180.467
main["durationSec"] = 1180.467
main["audioSrc"] = "media/episodes/S14E05/audio/audio_mastered_isolated_vocals.wav"
tl["mainTrack"] = main

# 2. Comprehensive Slot Replacement Dictionary
slot_updates = {
    # --- Fake duplicate photos & blockchain diagram ---
    "slot-040": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_12_medical_examiner_coroner_morgue_autopsy.jpg",
        "type": "IMAGE", "label": "s14e05_case_12_medical_examiner_coroner_morgue_autopsy.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-052": {
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_35_lead_homicide_detective_lucas.jpg",
        "type": "IMAGE", "label": "s14e05_case_35_lead_homicide_detective_lucas.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-053": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_autopsy_coroner_record.jpg",
        "type": "IMAGE", "label": "s14e05_case_autopsy_coroner_record.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-059": {
        "src": "media/episodes/S14E05/hung_thu/s14e05_case_28_ari_squire_suspect_mugshot.jpg",
        "type": "IMAGE", "label": "s14e05_case_28_ari_squire_suspect_mugshot.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-071": {
        "src": "media/episodes/S14E05/boi_canh/archival_photo_ari_squire_home_lake_barrington.jpg",
        "type": "IMAGE", "label": "archival_photo_ari_squire_home_lake_barrington.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-072": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_16_computer_hard_drive_digital_forensics.jpg",
        "type": "IMAGE", "label": "s14e05_case_16_computer_hard_drive_digital_forensics.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-088": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_13_forensic_odontology_dental_xray.jpg",
        "type": "IMAGE", "label": "s14e05_case_13_forensic_odontology_dental_xray.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-089": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_34_pathology_laboratory_microscope_exhibit.jpg",
        "type": "IMAGE", "label": "s14e05_case_34_pathology_laboratory_microscope_exhibit.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-100": {
        # Disabled so dental xray on Track 2 is visible
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_autopsy_coroner_record.jpg",
        "type": "IMAGE", "label": "s14e05_case_autopsy_coroner_record.jpg",
        "kenBurns": "zoom-out",
        "enabled": False
    },
    "slot-113": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_10_home_depot_retail_store_exterior.jpg",
        "type": "IMAGE", "label": "s14e05_case_10_home_depot_retail_store_exterior.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-115": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_17_driver_license_identity_document.jpg",
        "type": "IMAGE", "label": "s14e05_case_17_driver_license_identity_document.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-121": {
        "src": "media/episodes/S14E05/hung_thu/s14e05_case_30_ari_squire_police_mugshot.jpg",
        "type": "IMAGE", "label": "s14e05_case_30_ari_squire_police_mugshot.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-141": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_11_cctv_security_surveillance_camera.jpg",
        "type": "IMAGE", "label": "s14e05_case_11_cctv_security_surveillance_camera.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-152": {
        "src": "media/episodes/S14E05/cold_open/broll_sb_police_flashing_lights_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_police_flashing_lights_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-153": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_18_interstate_highway_corridor_missouri.jpg",
        "type": "IMAGE", "label": "s14e05_case_18_interstate_highway_corridor_missouri.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-160": {
        "src": "media/episodes/S14E05/boi_canh/archival_photo_eureka_motel_standoff.jpg",
        "type": "IMAGE", "label": "archival_photo_eureka_motel_standoff.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-175": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_19_days_inn_motel_exterior_building.jpg",
        "type": "IMAGE", "label": "s14e05_case_19_days_inn_motel_exterior_building.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-188": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/archival_news_headline_body_switch_unraveled.jpg",
        "type": "IMAGE", "label": "archival_news_headline_body_switch_unraveled.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-200": {
        "src": "media/episodes/S14E05/cold_open/broll_sb_insurance_policy_cabinet_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_insurance_policy_cabinet_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-205": {
        "src": "media/episodes/S14E05/cold_open/broll_sb_contract_signature_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_contract_signature_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-212": {
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_01_lake_county_courthouse_waukegan.jpg",
        "type": "IMAGE", "label": "s14e05_case_01_lake_county_courthouse_waukegan.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-213": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_22_lake_county_government_center_waukegan.jpg",
        "type": "IMAGE", "label": "s14e05_case_22_lake_county_government_center_waukegan.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-217": {
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_36_forensic_scientist_coroner_keller.jpg",
        "type": "IMAGE", "label": "s14e05_case_36_forensic_scientist_coroner_keller.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-219": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/scientific-microscope-SBV-119830-HD.mp4",
        "type": "VIDEO", "label": "scientific-microscope-SBV-119830-HD.mp4",
        "kenBurns": "none"
    },
    "slot-221": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_33_truck_filter_tool_mark_exhibit.jpg",
        "type": "IMAGE", "label": "s14e05_case_33_truck_filter_tool_mark_exhibit.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-222": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/macro-view-of-panoramic-dental-xray-film-SBV-358312-HD.mp4",
        "type": "VIDEO", "label": "macro-view-of-panoramic-dental-xray-film-SBV-358312-HD.mp4",
        "kenBurns": "none"
    },
    "slot-223": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/police-tape-at-the-crime-scene-close-up-SBV-346867062-HD.mp4",
        "type": "VIDEO", "label": "police-tape-at-the-crime-scene-close-up-SBV-346867062-HD.mp4",
        "kenBurns": "none"
    },
    "slot-231": {
        "src": "media/episodes/S14E05/chung_cu_phap_y/s14e05_case_09_forensic_evidence_markers_scene.jpg",
        "type": "IMAGE", "label": "s14e05_case_09_forensic_evidence_markers_scene.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-237": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/contract-signature-macro-pen-SBV-349174394-HD.mp4",
        "type": "VIDEO", "label": "contract-signature-macro-pen-SBV-349174394-HD.mp4",
        "kenBurns": "none"
    },
    "slot-239": {
        "src": "media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_24_judicial_gavel_verdict_and_justice.jpg",
        "type": "IMAGE", "label": "s14e05_case_24_judicial_gavel_verdict_and_justice.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-244": {
        "src": "media/episodes/S14E05/cold_open/broll_sb_burned_car_arson_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_burned_car_arson_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-245": {
        "src": "media/episodes/S14E05/cold_open/broll_sb_smoldering_fire_1080p.mp4",
        "type": "VIDEO", "label": "broll_sb_smoldering_fire_1080p.mp4",
        "kenBurns": "none"
    },
    "slot-247": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_23_cemetery_memorial_monument_tribute.jpg",
        "type": "IMAGE", "label": "s14e05_case_23_cemetery_memorial_monument_tribute.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-248": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_03_residential_suburban_home_garage.jpg",
        "type": "IMAGE", "label": "s14e05_case_03_residential_suburban_home_garage.jpg",
        "kenBurns": "zoom-out"
    },
    "slot-250": {
        "src": "media/episodes/S14E05/boi_canh/s14e05_case_20_motel_room_doorway_corridor.jpg",
        "type": "IMAGE", "label": "s14e05_case_20_motel_room_doorway_corridor.jpg",
        "kenBurns": "zoom-in"
    },
    "slot-251": {
        "src": "media/episodes/S14E05/hung_thu/s14e05_case_29_ari_squire_booking_portrait.jpg",
        "type": "IMAGE", "label": "s14e05_case_29_ari_squire_booking_portrait.jpg",
        "kenBurns": "zoom-out"
    },

    # --- 13 Additional Prison / Inmate / Drug / Handcuff Slots ---
    "slot-126": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/fingerprint-examination-forensic-SBV-162034-HD.mp4",
        "type": "VIDEO", "label": "fingerprint-examination-forensic-SBV-162034-HD.mp4",
        "kenBurns": "none"
    },
    "slot-142": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/dna-gel-electrophoresis-forensic-biometric-SBV-354480083-HD.mp4",
        "type": "VIDEO", "label": "dna-gel-electrophoresis-forensic-biometric-SBV-354480083-HD.mp4",
        "kenBurns": "none"
    },
    "slot-143": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/fire-department-truck-siren-night-SBV-348400757-HD.mp4",
        "type": "VIDEO", "label": "fire-department-truck-siren-night-SBV-348400757-HD.mp4",
        "kenBurns": "none"
    },
    "slot-144": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/driving-on-dark-highway-night-SBV-353985351-HD.mp4",
        "type": "VIDEO", "label": "driving-on-dark-highway-night-SBV-353985351-HD.mp4",
        "kenBurns": "none"
    },
    "slot-149": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/blue-flashing-siren-lights-night-SBV-10822704-HD.mp4",
        "type": "VIDEO", "label": "blue-flashing-siren-lights-night-SBV-10822704-HD.mp4",
        "kenBurns": "none"
    },
    "slot-150": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/microscope-slide-laboratory-work-SBV-2017693-HD.mp4",
        "type": "VIDEO", "label": "microscope-slide-laboratory-work-SBV-2017693-HD.mp4",
        "kenBurns": "none"
    },
    "slot-156": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/scale-of-justice-gavel-legal-books-SBV-346988224-HD.mp4",
        "type": "VIDEO", "label": "scale-of-justice-gavel-legal-books-SBV-346988224-HD.mp4",
        "kenBurns": "none"
    },
    "slot-158": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/judge-gavel-court-ruling-SBV-352201512-HD.mp4",
        "type": "VIDEO", "label": "judge-gavel-court-ruling-SBV-352201512-HD.mp4",
        "kenBurns": "none"
    },
    "slot-191": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/dental-x-ray-human-teeth-jaw-scan-SBV-11104337-HD.mp4",
        "type": "VIDEO", "label": "dental-x-ray-human-teeth-jaw-scan-SBV-11104337-HD.mp4",
        "kenBurns": "none"
    },
    "slot-195": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/currency-counter-processing-dollar-bills-SBV-348854450-HD.mp4",
        "type": "VIDEO", "label": "currency-counter-processing-dollar-bills-SBV-348854450-HD.mp4",
        "kenBurns": "none"
    },
    "slot-203": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/scientific-microscope-SBV-119830-HD.mp4",
        "type": "VIDEO", "label": "scientific-microscope-SBV-119830-HD.mp4",
        "kenBurns": "none"
    },
    "slot-206": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/microscope-slide-laboratory-work-SBV-2017693-HD.mp4",
        "type": "VIDEO", "label": "microscope-slide-laboratory-work-SBV-2017693-HD.mp4",
        "kenBurns": "none"
    },
    "slot-225": {
        "src": "media/video_vu_an/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/scale-of-justice-gavel-legal-books-SBV-346988224-HD.mp4",
        "type": "VIDEO", "label": "scale-of-justice-gavel-legal-books-SBV-346988224-HD.mp4",
        "kenBurns": "none"
    },

    # --- HUD Repositioning ---
    "slot-104": {
        # HUD 1: Odontology dental match at ~372s - 384s
        "startSec": 372.0, "endSec": 384.0, "trackIndex": 4,
        "src": "media/episodes/S14E05/chung_cu_phap_y/hud_01_forensic_odontology_match.png",
        "type": "IMAGE", "label": "hud_01_forensic_odontology_match.png",
        "kenBurns": "zoom-in",
        "transitionFrames": 0
    },
    "slot-122": {
        # HUD 2: Home Depot alias paper trail at ~468s - 478s
        "startSec": 468.0, "endSec": 478.0, "trackIndex": 4,
        "src": "media/episodes/S14E05/chung_cu_phap_y/hud_02_home_depot_credit_card_trail.png",
        "type": "IMAGE", "label": "hud_02_home_depot_credit_card_trail.png",
        "kenBurns": "zoom-out",
        "transitionFrames": 0
    },
    "slot-140": {
        # HUD 3: Life insurance fraud motive at ~876s - 888s
        "startSec": 876.0, "endSec": 888.0, "trackIndex": 4,
        "src": "media/episodes/S14E05/chung_cu_phap_y/hud_03_life_insurance_fraud_motive.png",
        "type": "IMAGE", "label": "hud_03_life_insurance_fraud_motive.png",
        "kenBurns": "zoom-in",
        "transitionFrames": 0
    },

    # Adjust Track 4 boundaries around HUD 1 (372s - 384s)
    "slot-090": {
        "endSec": 372.0
    },
    "slot-091": {
        "enabled": False
    },
    "slot-093": {
        "startSec": 384.0
    }
}

# Apply all slot updates
for ov in tl.get("overlays", []):
    sid = ov.get("id")
    if sid in slot_updates:
        for k, v in slot_updates[sid].items():
            ov[k] = v

# Ensure all photo overlays have valid ~2.0%/s zoom keyframes and zero transitions after stage 1
for ov in tl.get("overlays", []):
    dur = float(ov.get("endSec", 0.0)) - float(ov.get("startSec", 0.0))
    start_sec = float(ov.get("startSec", 0.0))
    kb = ov.get("kenBurns", "none")
    is_photo = (
        ov.get("type") == "IMAGE"
        or ov.get("src", "").lower().endswith((".jpg", ".jpeg", ".png", ".webp"))
        or "public_case_photos" in ov.get("src", "")
    )

    if start_sec >= 20.0:
        ov["transitionFrames"] = 0

    if is_photo:
        if kb not in ("zoom-in", "zoom-out"):
            kb = "zoom-in"
            ov["kenBurns"] = kb
        delta = max(0.060, round(0.020 * dur, 4))
        if kb == "zoom-in":
            ov["zoomStart"] = 1.0
            ov["zoomEnd"] = round(1.0 + delta, 4)
        else:
            ov["zoomStart"] = round(1.0 + delta, 4)
            ov["zoomEnd"] = 1.0
    else:
        ov["kenBurns"] = "none"
        ov.pop("zoomStart", None)
        ov.pop("zoomEnd", None)

# Validate all media exists on disk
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

with open(timeline_path, "w", encoding="utf-8") as f:
    json.dump(tl, f, indent=2)

print("Master timeline update complete and written to s14e05.json!")
