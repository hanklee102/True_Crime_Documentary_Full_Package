#!/usr/bin/env python3
"""
scripts/sync_visual_script_m2.py
================================
Registers Milestone 2 enrichments (Dual-layer witness cutaways, Forensic HUD Overlays,
Storyblocks macro B-roll, Archival news photos) into episodes/S14E05/ho_so_tai_lieu/visual_script.json
and updates its SHA-256 cryptographic seal.
"""

import hashlib
import json
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
VS_PATH = REPO_ROOT / "episodes" / "S14E05" / "ho_so_tai_lieu" / "visual_script.json"
SHA_PATH = REPO_ROOT / "episodes" / "S14E05" / "ho_so_tai_lieu" / "visual_script.json.sha256"


def main():
    with open(VS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    existing_slots = data.get("slots", [])
    existing_ids = {s.get("slot_id") for s in existing_slots}

    m2_slots = [
        # 1. Dual-Layer Guarantee Witness Cutaways
        {
            "slot_id": "slot_m2_witness_cutaway_01",
            "thought_unit_id": "thought_witness_01",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 22.60,
            "end_sec": 25.40,
            "duration_sec": 2.80,
            "slot_type": "WITNESS_INTERVIEW_CUTAWAY",
            "visual_cue": "episodes/S14E05/cold_open/witness_cutaway_01.mp4",
            "speaker": "Chief Assistant State's Attorney",
            "speech_text": "Witness interview cutaway with zero black frames.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_witness_cutaway_02",
            "thought_unit_id": "thought_witness_02",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 33.80,
            "end_sec": 36.60,
            "duration_sec": 2.80,
            "slot_type": "WITNESS_INTERVIEW_CUTAWAY",
            "visual_cue": "episodes/S14E05/cold_open/witness_cutaway_02.mp4",
            "speaker": "Lead Detective Lucas",
            "speech_text": "Witness interview cutaway with zero black frames.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_witness_cutaway_03",
            "thought_unit_id": "thought_witness_03",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 49.80,
            "end_sec": 52.60,
            "duration_sec": 2.80,
            "slot_type": "WITNESS_INTERVIEW_CUTAWAY",
            "visual_cue": "episodes/S14E05/cold_open/witness_cutaway_03.mp4",
            "speaker": "Fire Department Official",
            "speech_text": "Witness interview cutaway with zero black frames.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        # 2. Forensic Explanatory HUD Overlays
        {
            "slot_id": "slot_m2_hud_01_odontology",
            "thought_unit_id": "thought_hud_01",
            "act": "STAGE_2_INVESTIGATION",
            "stage": 2,
            "start_sec": 426.0,
            "end_sec": 435.0,
            "duration_sec": 9.0,
            "slot_type": "FORENSIC_EXPLANATORY_HUD",
            "visual_cue": "episodes/S14E05/chung_cu_phap_y/hud_01_forensic_odontology_match.png",
            "speaker": "Narrator",
            "speech_text": "Forensic odontology examination reveals virgin enamel on teeth 18 and 19, proving victim is Justin Newman.",
            "transition_in": "Dissolve",
            "transition_duration_sec": 0.33,
            "uncovered_v1": False,
            "track_index": 4,
        },
        {
            "slot_id": "slot_m2_hud_02_home_depot_trail",
            "thought_unit_id": "thought_hud_02",
            "act": "STAGE_2_INVESTIGATION",
            "stage": 2,
            "start_sec": 518.0,
            "end_sec": 528.0,
            "duration_sec": 10.0,
            "slot_type": "FORENSIC_EXPLANATORY_HUD",
            "visual_cue": "episodes/S14E05/chung_cu_phap_y/hud_02_home_depot_credit_card_trail.png",
            "speaker": "Narrator",
            "speech_text": "Digital paper trail tracks fake alias Arierman and victim debit card through Illinois into Eureka, Missouri.",
            "transition_in": "Dissolve",
            "transition_duration_sec": 0.33,
            "uncovered_v1": False,
            "track_index": 4,
        },
        {
            "slot_id": "slot_m2_hud_03_insurance_motive",
            "thought_unit_id": "thought_hud_03",
            "act": "STAGE_3_VERDICT",
            "stage": 3,
            "start_sec": 601.0,
            "end_sec": 611.0,
            "duration_sec": 10.0,
            "slot_type": "FORENSIC_EXPLANATORY_HUD",
            "visual_cue": "episodes/S14E05/chung_cu_phap_y/hud_03_life_insurance_fraud_motive.png",
            "speaker": "Narrator",
            "speech_text": "Financial motive audit reveals 5 million dollar life insurance policy intended to erase 1.3 million dollars in debt.",
            "transition_in": "Dissolve",
            "transition_duration_sec": 0.33,
            "uncovered_v1": False,
            "track_index": 4,
        },
        # 3. Storyblocks Macro B-Roll Clips
        {
            "slot_id": "slot_m2_broll_smoldering_fire",
            "thought_unit_id": "thought_sb_01",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 68.0,
            "end_sec": 75.0,
            "duration_sec": 7.0,
            "slot_type": "STORYBLOCKS_MACRO_BROLL",
            "visual_cue": "episodes/S14E05/cold_open/broll_sb_smoldering_fire_1080p.mp4",
            "speaker": "Narrator",
            "speech_text": "Smoke and smoldering debris at structure fire.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_broll_police_lights",
            "thought_unit_id": "thought_sb_02",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 82.0,
            "end_sec": 89.0,
            "duration_sec": 7.0,
            "slot_type": "STORYBLOCKS_MACRO_BROLL",
            "visual_cue": "episodes/S14E05/cold_open/broll_sb_police_flashing_lights_1080p.mp4",
            "speaker": "Narrator",
            "speech_text": "Night emergency response flashing cruiser lights.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_broll_burned_car_arson",
            "thought_unit_id": "thought_sb_03",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 98.0,
            "end_sec": 105.0,
            "duration_sec": 7.0,
            "slot_type": "STORYBLOCKS_MACRO_BROLL",
            "visual_cue": "episodes/S14E05/cold_open/broll_sb_burned_car_arson_1080p.mp4",
            "speaker": "Narrator",
            "speech_text": "Burned vehicle wreckage in garage interior.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_broll_dental_xray",
            "thought_unit_id": "thought_sb_04",
            "act": "STAGE_2_INVESTIGATION",
            "stage": 2,
            "start_sec": 414.0,
            "end_sec": 421.0,
            "duration_sec": 7.0,
            "slot_type": "STORYBLOCKS_MACRO_BROLL",
            "visual_cue": "episodes/S14E05/cold_open/broll_sb_dental_xray_jaw_1080p.mp4",
            "speaker": "Narrator",
            "speech_text": "Forensic odontology radiographic analysis.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_broll_contract_signature",
            "thought_unit_id": "thought_sb_05",
            "act": "STAGE_2_INVESTIGATION",
            "stage": 2,
            "start_sec": 508.0,
            "end_sec": 514.0,
            "duration_sec": 6.0,
            "slot_type": "STORYBLOCKS_MACRO_BROLL",
            "visual_cue": "episodes/S14E05/cold_open/broll_sb_contract_signature_1080p.mp4",
            "speaker": "Narrator",
            "speech_text": "Credit card signature and receipt verification.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        {
            "slot_id": "slot_m2_broll_insurance_cabinet",
            "thought_unit_id": "thought_sb_06",
            "act": "STAGE_3_VERDICT",
            "stage": 3,
            "start_sec": 590.0,
            "end_sec": 597.0,
            "duration_sec": 7.0,
            "slot_type": "STORYBLOCKS_MACRO_BROLL",
            "visual_cue": "episodes/S14E05/cold_open/broll_sb_insurance_policy_cabinet_1080p.mp4",
            "speaker": "Narrator",
            "speech_text": "Insurance policy documents and archive files.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 2,
        },
        # 4. Archival News Photos
        {
            "slot_id": "slot_m2_news_01_fire_death",
            "thought_unit_id": "thought_news_01",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 142.0,
            "end_sec": 148.0,
            "duration_sec": 6.0,
            "slot_type": "ARCHIVAL_NEWS_PHOTO",
            "visual_cue": "episodes/S14E05/boi_canh/news_headline_01_garage_fire_death.jpg",
            "speaker": "Narrator",
            "speech_text": "Archival newspaper report on the Lake Barrington garage fire.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 3,
        },
        {
            "slot_id": "slot_m2_news_02_id_theft_probe",
            "thought_unit_id": "thought_news_02",
            "act": "STAGE_1_HOOK",
            "stage": 1,
            "start_sec": 192.0,
            "end_sec": 198.0,
            "duration_sec": 6.0,
            "slot_type": "ARCHIVAL_NEWS_PHOTO",
            "visual_cue": "episodes/S14E05/boi_canh/news_headline_02_identity_theft_probe.jpg",
            "speaker": "Narrator",
            "speech_text": "Archival headline on identity theft and missing person investigation.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 3,
        },
        {
            "slot_id": "slot_m2_photo_squire_home",
            "thought_unit_id": "thought_news_03",
            "act": "STAGE_2_INVESTIGATION",
            "stage": 2,
            "start_sec": 272.0,
            "end_sec": 278.0,
            "duration_sec": 6.0,
            "slot_type": "ARCHIVAL_CASE_PHOTO",
            "visual_cue": "episodes/S14E05/boi_canh/archival_photo_ari_squire_home_lake_barrington.jpg",
            "speaker": "Narrator",
            "speech_text": "Archival aerial photograph of Ari Squire Lake Barrington home and garage.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 3,
        },
        {
            "slot_id": "slot_m2_photo_newman_memorial",
            "thought_unit_id": "thought_news_04",
            "act": "STAGE_2_INVESTIGATION",
            "stage": 2,
            "start_sec": 477.0,
            "end_sec": 483.0,
            "duration_sec": 6.0,
            "slot_type": "ARCHIVAL_NEWS_PHOTO",
            "visual_cue": "episodes/S14E05/nan_nhan/archival_news_photo_justin_newman_memorial.jpg",
            "speaker": "Narrator",
            "speech_text": "Justin Newman memorial tribute service and portrait.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 3,
        },
        {
            "slot_id": "slot_m2_photo_eureka_standoff",
            "thought_unit_id": "thought_news_05",
            "act": "STAGE_3_VERDICT",
            "stage": 3,
            "start_sec": 736.0,
            "end_sec": 742.0,
            "duration_sec": 6.0,
            "slot_type": "ARCHIVAL_CASE_PHOTO",
            "visual_cue": "episodes/S14E05/hung_thu/archival_photo_eureka_motel_standoff.jpg",
            "speaker": "Narrator",
            "speech_text": "Days Inn motel exterior during police tactical standoff in Eureka, Missouri.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 3,
        },
        {
            "slot_id": "slot_m2_news_body_switch_unraveled",
            "thought_unit_id": "thought_news_06",
            "act": "STAGE_3_VERDICT",
            "stage": 3,
            "start_sec": 807.0,
            "end_sec": 813.0,
            "duration_sec": 6.0,
            "slot_type": "ARCHIVAL_NEWS_PHOTO",
            "visual_cue": "episodes/S14E05/chung_cu_phap_y/archival_news_headline_body_switch_unraveled.jpg",
            "speaker": "Narrator",
            "speech_text": "Archival headline detailing how the body switch scheme unraveled.",
            "transition_in": "Cut",
            "transition_duration_sec": 0.0,
            "uncovered_v1": False,
            "track_index": 3,
        },
    ]

    for ns in m2_slots:
        if ns["slot_id"] not in existing_ids:
            existing_slots.append(ns)
            existing_ids.add(ns["slot_id"])

    # Sort by start_sec
    existing_slots.sort(key=lambda s: s.get("start_sec", 0.0))
    data["slots"] = existing_slots
    data["total_slots"] = len(existing_slots)

    raw_json = json.dumps(data, indent=2, ensure_ascii=False)
    with open(VS_PATH, "w", encoding="utf-8") as f:
        f.write(raw_json)

    # Compute and write SHA-256 seal
    sha256_hash = hashlib.sha256(raw_json.encode("utf-8")).hexdigest()
    with open(SHA_PATH, "w", encoding="utf-8") as f:
        f.write(f"{sha256_hash}  visual_script.json\n")

    print(f"[OK] Updated {VS_PATH} with {len(existing_slots)} total slots.")
    print(f"[OK] SHA-256 seal: {sha256_hash}")


if __name__ == "__main__":
    main()
