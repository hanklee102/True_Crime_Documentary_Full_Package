import json
import os

with open('Remotion_Studio/public/timelines/s14e05.json', 'r', encoding='utf-8') as f:
    tl = json.load(f)

replacements = {
    'slot-040': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_06_firefighters_extinguishing_structure_fire.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_06_firefighters_extinguishing_structure_fire.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.10
    },
    'slot-052': {
        'src': 'media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_35_lead_homicide_detective_lucas.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_35_lead_homicide_detective_lucas.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-053': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_autopsy_coroner_record.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_autopsy_coroner_record.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.10, 'zoomEnd': 1.0
    },
    'slot-059': {
        'src': 'media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_07_lake_county_sheriff_patrol_cruiser.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_07_lake_county_sheriff_patrol_cruiser.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-071': {
        'src': 'media/episodes/S14E05/boi_canh/archival_photo_ari_squire_home_lake_barrington.jpg',
        'type': 'IMAGE', 'label': 'archival_photo_ari_squire_home_lake_barrington.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.05, 'zoomEnd': 1.0
    },
    'slot-072': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_16_computer_hard_drive_digital_forensics.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_16_computer_hard_drive_digital_forensics.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.07
    },
    'slot-088': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_31_odontology_dental_cast_exhibit.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_31_odontology_dental_cast_exhibit.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-089': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_34_pathology_laboratory_microscope_exhibit.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_34_pathology_laboratory_microscope_exhibit.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-100': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_13_forensic_odontology_dental_xray.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_13_forensic_odontology_dental_xray.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.10, 'zoomEnd': 1.0,
        'enabled': False
    },
    'slot-113': {
        'src': 'media/episodes/S14E05/nan_nhan/s14e05_case_25_justin_newman_victim_portrait.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_25_justin_newman_victim_portrait.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.10
    },
    'slot-115': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_32_charred_wallet_evidence_marker_exhibit.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_32_charred_wallet_evidence_marker_exhibit.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-121': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_17_driver_license_identity_document.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_17_driver_license_identity_document.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.10
    },
    'slot-141': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_11_cctv_security_surveillance_camera.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_11_cctv_security_surveillance_camera.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-152': {
        'src': 'media/episodes/S14E05/cold_open/broll_sb_police_flashing_lights_1080p.mp4',
        'type': 'VIDEO', 'label': 'broll_sb_police_flashing_lights_1080p.mp4',
        'kenBurns': 'none'
    },
    'slot-153': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_18_interstate_highway_corridor_missouri.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_18_interstate_highway_corridor_missouri.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-160': {
        'src': 'media/episodes/S14E05/boi_canh/archival_photo_eureka_motel_standoff.jpg',
        'type': 'IMAGE', 'label': 'archival_photo_eureka_motel_standoff.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.10, 'zoomEnd': 1.0
    },
    'slot-175': {
        'src': 'media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_21_police_tactical_perimeter_standoff.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_21_police_tactical_perimeter_standoff.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-188': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/archival_news_headline_body_switch_unraveled.jpg',
        'type': 'IMAGE', 'label': 'archival_news_headline_body_switch_unraveled.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-200': {
        'src': 'media/episodes/S14E05/cold_open/broll_sb_insurance_policy_cabinet_1080p.mp4',
        'type': 'VIDEO', 'label': 'broll_sb_insurance_policy_cabinet_1080p.mp4',
        'kenBurns': 'none'
    },
    'slot-205': {
        'src': 'media/episodes/S14E05/cold_open/broll_sb_contract_signature_1080p.mp4',
        'type': 'VIDEO', 'label': 'broll_sb_contract_signature_1080p.mp4',
        'kenBurns': 'none'
    },
    'slot-212': {
        'src': 'media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_01_lake_county_courthouse_waukegan.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_01_lake_county_courthouse_waukegan.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.10
    },
    'slot-213': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_22_lake_county_government_center_waukegan.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_22_lake_county_government_center_waukegan.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-217': {
        'src': 'media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_36_forensic_scientist_coroner_keller.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_36_forensic_scientist_coroner_keller.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-219': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_14_toxicology_spectrometer_laboratory.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_14_toxicology_spectrometer_laboratory.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.12, 'zoomEnd': 1.0
    },
    'slot-221': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_33_truck_filter_tool_mark_exhibit.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_33_truck_filter_tool_mark_exhibit.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-222': {
        'src': 'media/Video_Vu_An/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/scientific-microscope-SBV-119830-HD.mp4',
        'type': 'VIDEO', 'label': 'scientific-microscope-SBV-119830-HD.mp4',
        'kenBurns': 'none'
    },
    'slot-223': {
        'src': 'media/Video_Vu_An/Phong Tỏa Hiện Trường & Pháp Y Khám Nghiệm/police-tape-at-the-crime-scene-close-up-SBV-346867062-HD.mp4',
        'type': 'VIDEO', 'label': 'police-tape-at-the-crime-scene-close-up-SBV-346867062-HD.mp4',
        'kenBurns': 'none'
    },
    'slot-231': {
        'src': 'media/episodes/S14E05/chung_cu_phap_y/s14e05_case_09_forensic_evidence_markers_scene.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_09_forensic_evidence_markers_scene.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-237': {
        'src': 'media/episodes/S14E05/cold_open/broll_sb_smoldering_fire_1080p.mp4',
        'type': 'VIDEO', 'label': 'broll_sb_smoldering_fire_1080p.mp4',
        'kenBurns': 'none'
    },
    'slot-239': {
        'src': 'media/episodes/S14E05/nhan_chung_dieu_tra/s14e05_case_24_judicial_gavel_verdict_and_justice.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_24_judicial_gavel_verdict_and_justice.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-244': {
        'src': 'media/episodes/S14E05/nan_nhan/s14e05_case_27_justin_newman_family_victim_photo.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_27_justin_newman_family_victim_photo.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.10
    },
    'slot-245': {
        'src': 'media/episodes/S14E05/nan_nhan/s14e05_case_26_justin_newman_victim_headshot.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_26_justin_newman_victim_headshot.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-247': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_23_cemetery_memorial_monument_tribute.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_23_cemetery_memorial_monument_tribute.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-248': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_03_residential_suburban_home_garage.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_03_residential_suburban_home_garage.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.08, 'zoomEnd': 1.0
    },
    'slot-250': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_05_hydraulic_floor_jack_garage_tools.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_05_hydraulic_floor_jack_garage_tools.jpg',
        'kenBurns': 'zoom-in', 'zoomStart': 1.0, 'zoomEnd': 1.08
    },
    'slot-251': {
        'src': 'media/episodes/S14E05/boi_canh/s14e05_case_02_lake_barrington_illinois_countryside.jpg',
        'type': 'IMAGE', 'label': 's14e05_case_02_lake_barrington_illinois_countryside.jpg',
        'kenBurns': 'zoom-out', 'zoomStart': 1.05, 'zoomEnd': 1.0
    }
}

# Apply to timeline
for ov in tl.get('overlays', []):
    sid = ov.get('id')
    if sid in replacements:
        rep = replacements[sid]
        for k, v in rep.items():
            ov[k] = v

with open('Remotion_Studio/public/timelines/s14e05.json', 'w', encoding='utf-8') as f:
    json.dump(tl, f, indent=2)

print('All 36 slots successfully updated in s14e05.json!')
