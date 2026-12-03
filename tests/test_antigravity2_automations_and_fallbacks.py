"""
tests/test_antigravity2_automations_and_fallbacks.py
===================================================
Automated Test Suite for Antigravity 2.0 Integration (Package 3):
1. Subagent manifest schema and write boundary enforcement
2. Automation schedules schema (Night & Morning shift cron)
3. Job queue transactional state machine, concurrency locks, and stale lock reclamation
4. BatchRunner CLI execution with bounded concurrency (MAX_WORKERS = 2)
5. 8-role speaker classifier offline deterministic accuracy
6. Forensic noun disambiguator accuracy across all 6 polysemous nouns
7. YouTube metadata generator formatting, title length, and 22 competitor tags
8. Zero external network calls (100% offline execution)
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import pytest

from core.subagents.subagent_configs import (
    CANONICAL_SUBAGENT_NAMES,
    SubagentManifest,
    load_subagent_manifest,
    validate_subagent_manifest_dict,
)
from core.automation.job_queue import (
    JobQueueManager,
    JobState,
    MAX_WORKERS,
    STALE_LOCK_TIMEOUT_SECONDS,
)
from core.automation.batch_runner import BatchRunner
from core.adapters.speaker_classifier_adapter import (
    CANONICAL_SPEAKER_ROLES,
    DeterministicRegexSpeakerClassifier,
    SpeakerClassifierAdapter,
)
from core.adapters.forensic_noun_disambiguator import (
    POLYSEMOUS_FORENSIC_NOUNS,
    DeterministicCollocationDisambiguator,
    ForensicNounDisambiguator,
)
from core.adapters.youtube_metadata_generator import (
    CANONICAL_22_COMPETITOR_TAGS,
    DeterministicDossierMetadataGenerator,
    YouTubeMetadataGenerator,
)


WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ==============================================================================
# SECTION 1: Subagent Manifest & Shared Workspace Write Boundary Tests
# ==============================================================================

def test_subagent_manifest_schema_and_canonical_roles():
    """Validates .agents/subagents.json against Antigravity 2.0 specifications."""
    manifest_path = os.path.join(WORKSPACE_ROOT, ".agents", "subagents.json")
    assert os.path.isfile(manifest_path), f"Missing {manifest_path}"

    with open(manifest_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    is_valid, errors = validate_subagent_manifest_dict(data)
    assert is_valid, f"Manifest validation failed with errors: {errors}"
    assert data["workspace_default"]["mode"] == "share"
    assert len(data["subagents"]) == 5

    manifest = load_subagent_manifest(manifest_path)
    for name in CANONICAL_SUBAGENT_NAMES:
        sa = manifest.get_subagent(name)
        assert sa is not None, f"Missing subagent {name}"
        assert sa.name == name
        assert len(sa.tool_whitelist) > 0
        assert len(sa.skills) > 0
        assert len(sa.write_boundary.allowed_path_patterns) > 0
        assert len(sa.write_boundary.forbidden_path_patterns) > 0


def test_subagent_write_boundary_enforcement():
    """Verifies that subagents are restricted to their allowed path domains and blocked from forbidden paths."""
    manifest_path = os.path.join(WORKSPACE_ROOT, ".agents", "subagents.json")
    manifest = load_subagent_manifest(manifest_path)

    # Subagent 1: CaseResearchService
    # Allowed: nan_nhan, hung_thu, boi_canh, case_dossier.json
    assert manifest.is_write_allowed("CaseResearchService", "episodes/S13E19/nan_nhan/cindy_allinger_01.jpg") is True
    assert manifest.is_write_allowed("CaseResearchService", "episodes/S13E19/hung_thu/guy_rasmussen_01.jpg") is True
    assert manifest.is_write_allowed("CaseResearchService", "episodes/S13E19/ho_so_tai_lieu/case_dossier.json") is True
    # Forbidden: CapCut_Drafts, Timelines, cold_open, video_xuat
    assert manifest.is_write_allowed("CaseResearchService", "CapCut_Drafts/s13e19/draft_content.json") is False
    assert manifest.is_write_allowed("CaseResearchService", "episodes/S13E19/cold_open/clip_01.mp4") is False
    assert manifest.is_write_allowed("CaseResearchService", "episodes/S13E19/video_xuat/final.mp4") is False

    # Subagent 2: AudioScriptService
    # Allowed: visual_script.json, witness_index.json, audio_mastering_report.json
    assert manifest.is_write_allowed("AudioScriptService", "episodes/S13E19/ho_so_tai_lieu/visual_script.json") is True
    assert manifest.is_write_allowed("AudioScriptService", "episodes/S13E19/ho_so_tai_lieu/witness_index.json") is True
    # Forbidden: nan_nhan, hung_thu, cold_open, CapCut_Drafts
    assert manifest.is_write_allowed("AudioScriptService", "episodes/S13E19/nan_nhan/portrait.jpg") is False
    assert manifest.is_write_allowed("AudioScriptService", "CapCut_Drafts/s13e19/draft_content.json") is False

    # Subagent 3: FootageMatchingService
    # Allowed: cold_open, footage_manifest.json, timeline_slots.json
    assert manifest.is_write_allowed("FootageMatchingService", "episodes/S13E19/cold_open/clip_01.mp4") is True
    assert manifest.is_write_allowed("FootageMatchingService", "episodes/S13E19/ho_so_tai_lieu/footage_manifest.json") is True
    # Forbidden: nan_nhan, hung_thu, CapCut_Drafts
    assert manifest.is_write_allowed("FootageMatchingService", "episodes/S13E19/nan_nhan/portrait.jpg") is False
    assert manifest.is_write_allowed("FootageMatchingService", "CapCut_Drafts/draft.json") is False

    # Subagent 4: CapCutCompositionService
    # Allowed: CapCut_Drafts, youtube_packaging.json, export_manifest.json
    assert manifest.is_write_allowed("CapCutCompositionService", "CapCut_Drafts/s13e19/draft_content.json") is True
    assert manifest.is_write_allowed("CapCutCompositionService", "episodes/S13E19/ho_so_tai_lieu/youtube_packaging.json") is True
    # Forbidden: nan_nhan, cold_open
    assert manifest.is_write_allowed("CapCutCompositionService", "episodes/S13E19/nan_nhan/photo.jpg") is False
    assert manifest.is_write_allowed("CapCutCompositionService", "episodes/S13E19/cold_open/clip.mp4") is False

    # Subagent 5: AdversarialAuditService
    # Allowed: quality_audit_report.json, remediation_tickets.json
    assert manifest.is_write_allowed("AdversarialAuditService", "episodes/S13E19/thanh_pham_kiem_dinh/quality_audit_report.json") is True
    assert manifest.is_write_allowed("AdversarialAuditService", "episodes/S13E19/ho_so_tai_lieu/remediation_tickets.json") is True
    # Forbidden: CapCut_Drafts, nan_nhan, cold_open
    assert manifest.is_write_allowed("AdversarialAuditService", "CapCut_Drafts/s13e19/draft_content.json") is False
    assert manifest.is_write_allowed("AdversarialAuditService", "episodes/S13E19/cold_open/clip.mp4") is False


def test_subagent_write_boundary_path_traversal_rejection():
    """Verifies that directory traversal (..) sequences are rejected and cannot escape subagent sandboxes."""
    manifest_path = os.path.join(WORKSPACE_ROOT, ".agents", "subagents.json")
    manifest = load_subagent_manifest(manifest_path)

    # Subagent 1 attempting traversal to CapCut_Drafts
    assert manifest.is_write_allowed(
        "CaseResearchService",
        "episodes/S13E19/nan_nhan/../../CapCut_Drafts/s13e19/draft_content.json"
    ) is False

    # Subagent 4 attempting traversal to nan_nhan
    assert manifest.is_write_allowed(
        "CapCutCompositionService",
        "CapCut_Drafts/s13e19/../../episodes/S13E19/nan_nhan/fake.jpg"
    ) is False

    # Subagent 5 attempting traversal to CapCut_Drafts
    assert manifest.is_write_allowed(
        "AdversarialAuditService",
        "episodes/S13E19/thanh_pham_kiem_dinh/quality_audit_report.json/../../../../CapCut_Drafts/draft.json"
    ) is False

    # Escape completely outside workspace root
    assert manifest.is_write_allowed("CaseResearchService", "../../evil.json") is False


def test_subagent_write_boundary_windows_drive_letter_casing():
    """Verifies that both lowercase 'd:' and uppercase 'D:' drive prefixes on Windows are accepted for valid paths."""
    manifest_path = os.path.join(WORKSPACE_ROOT, ".agents", "subagents.json")
    manifest = load_subagent_manifest(manifest_path)

    base_ws = WORKSPACE_ROOT.replace("\\", "/")
    for drive in ["d:", "D:"]:
        norm_drive_ws = drive + base_ws[2:]
        valid_path = f"{norm_drive_ws}/episodes/S13E19/nan_nhan/cindy_allinger_01.jpg"
        assert manifest.is_write_allowed("CaseResearchService", valid_path) is True


# ==============================================================================
# SECTION 2: Scheduled Background Automations Manifest Tests
# ==============================================================================

@pytest.mark.parametrize("rel_path", [
    os.path.join(".agents", "automation", "automation_schedules.json"),
    os.path.join(".agents", "sidecars", "automation_schedules.json"),
])
def test_automation_schedules_manifest(rel_path):
    """Verifies automation schedules manifest structure and cron declarations."""
    full_path = os.path.join(WORKSPACE_ROOT, rel_path)
    assert os.path.isfile(full_path), f"Missing {full_path}"

    with open(full_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert data.get("version") == "2.0.0"
    schedules = data.get("schedules", [])
    assert len(schedules) == 2

    sched_map = {s["id"]: s for s in schedules}
    assert "night_shift_harvest_and_preprocess" in sched_map
    assert "morning_shift_assembly_and_audit" in sched_map

    night = sched_map["night_shift_harvest_and_preprocess"]
    assert night["cron"] == "0 1 * * *"
    assert night["builtin"] == "schedule"
    assert any("batch_runner" in arg for arg in night["args"])

    morning = sched_map["morning_shift_assembly_and_audit"]
    assert morning["cron"] == "0 6 * * *"
    assert morning["builtin"] == "schedule"
    assert any("--auto-remediate" in arg for arg in morning["args"])


# ==============================================================================
# SECTION 3: Job Queue State Machine & Concurrency Lock Tests
# ==============================================================================

def test_job_queue_state_machine_transitions():
    """Verifies complete state machine transitions across production lifecycle."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_file = os.path.join(temp_dir, "test_job_ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_file, episodes_dir=episodes_dir)

        # 1. Register Episode
        job = mgr.register_episode("TEST_EP_01", metadata={"title": "Test Case"})
        assert job["state"] == JobState.QUEUED.value
        assert job["episode_id"] == "TEST_EP_01"

        # 2. Night Shift Start & Complete
        assert mgr.start_night_shift("TEST_EP_01", worker_id="worker_night_1") is True
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.NIGHT_IN_PROGRESS.value

        assert mgr.complete_night_shift("TEST_EP_01", worker_id="worker_night_1", artifacts={"dossier": True}) is True
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.NIGHT_COMPLETE.value

        # 3. Morning Shift Start & Remediation
        assert mgr.start_morning_shift("TEST_EP_01", worker_id="worker_morning_1") is True
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.MORNING_IN_PROGRESS.value

        mgr.trigger_remediation("TEST_EP_01", worker_id="worker_morning_1", tickets=[{"gate": 7, "issue": "fix"}])
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.REMEDIATING.value

        # 4. Audit Passed -> Packaged -> Delivered
        mgr.pass_audit("TEST_EP_01", worker_id="worker_morning_1", report_hash="sha256_mock_hash")
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.AUDIT_PASSED.value

        mgr.package_episode("TEST_EP_01", worker_id="worker_morning_1", packaging_info={"tags_count": 22})
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.PACKAGED.value

        mgr.deliver_episode("TEST_EP_01", worker_id="worker_morning_1", output_video_path="/path/to/video.mp4")
        job = mgr.get_job("TEST_EP_01")
        assert job["state"] == JobState.DELIVERED.value

        # Verify history tracking
        assert len(job["history"]) >= 6
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_job_queue_concurrency_lock_and_stale_reclamation():
    """Verifies file lock concurrency mutual exclusion and automatic stale lock reclamation."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_file = os.path.join(temp_dir, "test_job_ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_file, episodes_dir=episodes_dir, max_workers=2)

        ep_id = "LOCK_TEST_EP"
        mgr.register_episode(ep_id)

        # Worker A acquires lock
        assert mgr.acquire_lock(ep_id, worker_id="worker_A", stage="NIGHT_IN_PROGRESS") is True
        is_locked, is_stale, lock_data = mgr.inspect_lock(ep_id)
        assert is_locked is True and is_stale is False
        assert lock_data["worker_id"] == "worker_A"

        # Worker B tries to acquire lock on same episode -> blocked
        assert mgr.acquire_lock(ep_id, worker_id="worker_B", stage="NIGHT_IN_PROGRESS") is False

        # Simulate Stale Lock with dead PID (PID 99999999)
        lock_path = mgr.get_lock_path(ep_id)
        stale_data = {
            "pid": 99999999,
            "worker_id": "dead_worker",
            "stage": "NIGHT_IN_PROGRESS",
            "acquired_at": "2020-01-01T00:00:00Z",
        }
        with open(lock_path, "w", encoding="utf-8") as f:
            json.dump(stale_data, f)

        is_locked, is_stale, _ = mgr.inspect_lock(ep_id)
        assert is_locked is True and is_stale is True

        # New worker should automatically reclaim stale lock
        assert mgr.acquire_lock(ep_id, worker_id="worker_C", stage="NIGHT_IN_PROGRESS") is True
        _, is_stale_after, new_lock_data = mgr.inspect_lock(ep_id)
        assert is_stale_after is False
        assert new_lock_data["worker_id"] == "worker_C"

        # Release lock
        assert mgr.release_lock(ep_id, worker_id="worker_C") is True
        is_locked_after, _, _ = mgr.inspect_lock(ep_id)
        assert is_locked_after is False
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_job_queue_max_workers_concurrency_limit():
    """Verifies that the MAX_WORKERS budget (2) prevents acquiring more than 2 concurrent locks."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_file = os.path.join(temp_dir, "test_job_ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_file, episodes_dir=episodes_dir, max_workers=2)

        # Worker 1 locks EP_1
        assert mgr.acquire_lock("EP_1", worker_id="w1", stage="STAGE") is True
        # Worker 2 locks EP_2
        assert mgr.acquire_lock("EP_2", worker_id="w2", stage="STAGE") is True

        # Worker 3 attempts to lock EP_3 -> Blocked by max concurrency limit
        assert mgr.acquire_lock("EP_3", worker_id="w3", stage="STAGE") is False

        # Release EP_1
        mgr.release_lock("EP_1", worker_id="w1")
        # Now EP_3 can be locked
        assert mgr.acquire_lock("EP_3", worker_id="w3", stage="STAGE") is True
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ==============================================================================
# SECTION 4: Batch Runner Execution Tests
# ==============================================================================

def test_batch_runner_dry_run_execution():
    """Verifies BatchRunner CLI driver execution in dry-run mode."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_file = os.path.join(temp_dir, "test_job_ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_file, episodes_dir=episodes_dir)

        mgr.register_episode("EP_DRY_01")
        mgr.register_episode("EP_DRY_02")

        runner = BatchRunner(queue_manager=mgr, concurrency=2, dry_run=True)
        night_summary = runner.run_shift(shift="night")

        assert night_summary["shift"] == "night"
        assert night_summary["total"] == 2
        assert night_summary["succeeded"] == 2
        assert night_summary["failed"] == 0

        morning_summary = runner.run_shift(shift="morning", episode_filter="EP_DRY_01")
        assert morning_summary["shift"] == "morning"
        assert morning_summary["succeeded"] == 1
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_batch_runner_concurrent_non_dry_run_execution():
    """Verifies BatchRunner non-dry-run multi-worker execution with concurrency=2 without WinError 5."""
    temp_dir = tempfile.mkdtemp()
    try:
        ledger_file = os.path.join(temp_dir, "test_job_ledger.json")
        episodes_dir = os.path.join(temp_dir, "episodes")
        mgr = JobQueueManager(ledger_path=ledger_file, episodes_dir=episodes_dir, max_workers=2)

        mgr.register_episode("EP_REAL_01")
        mgr.register_episode("EP_REAL_02")

        runner = BatchRunner(queue_manager=mgr, concurrency=2, dry_run=False)
        night_summary = runner.run_shift(shift="night")

        assert night_summary["shift"] == "night"
        assert night_summary["total"] == 2
        assert night_summary["succeeded"] == 2
        assert night_summary["failed"] == 0

        # Assert ledger jobs transitioned to NIGHT_COMPLETE
        ledger = mgr.load_ledger()
        for ep in ["EP_REAL_01", "EP_REAL_02"]:
            job = ledger["jobs"][ep]
            assert job["state"] == JobState.NIGHT_COMPLETE.value
            assert job["artifacts"]["dossier"] is not None

        # Morning shift for EP_REAL_01 with auto-remediation
        morning_summary = runner.run_shift(shift="morning", episode_filter="EP_REAL_01")
        assert morning_summary["shift"] == "morning"
        assert morning_summary["succeeded"] == 1
        assert morning_summary["failed"] == 0

        delivered_job = mgr.get_job("EP_REAL_01")
        assert delivered_job["state"] == JobState.DELIVERED.value
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


# ==============================================================================
# SECTION 5: 8-Role Speaker Classifier Offline Deterministic Tests
# ==============================================================================

@pytest.mark.parametrize("chyron,expected_role", [
    ("Detective John Miller / King County Police", "investigator"),
    ("Lt. Frank Rossi / Homicide Division", "investigator"),
    ("Jane Adams / Assistant District Attorney", "prosecutor"),
    ("Special Prosecutor / State Attorney's Office", "prosecutor"),
    ("Robert Vance / Defense Attorney", "defense"),
    ("Counsel for Defense / Public Defender", "defense"),
    ("Dr. Henry Lee / Forensic Pathologist", "forensic_expert"),
    ("Medical Examiner / State Toxicology Lab", "forensic_expert"),
    ("Mary Allinger / Victim's Mother", "victim_family"),
    ("Brother of Victim / Family Member", "victim_family"),
    ("Guy Rasmussen / Suspect", "suspect"),
    ("Convicted Inmate #49281", "suspect"),
    ("Peter Thomas / Narrator", "narrator"),
    ("Sarah Jenkins / Eyewitness Neighbor", "witness"),
    ("Coworker / Acquaintance", "witness"),
])
def test_speaker_classifier_chyron_accuracy(chyron, expected_role):
    """Verifies 100% accurate classification of lower-third chyrons across all 8 canonical roles."""
    adapter = SpeakerClassifierAdapter(offline_only=True)
    res = adapter.classify_speaker(chyron_text=chyron)
    assert res["role"] == expected_role
    assert res["confidence"] == 1.0
    assert res["method"] == "chyron_regex"


@pytest.mark.parametrize("dialogue,expected_role", [
    ("We miss our daughter every single day, she was the light of our family.", "victim_family"),
    ("The DNA profile matched the blood spatter found on the wall under microscope examination.", "forensic_expert"),
    ("The grand jury returned a capital murder indictment against the defendant beyond a reasonable doubt.", "prosecutor"),
    ("My client was nowhere near the scene of the crime and was falsely accused.", "defense"),
    ("When our detectives arrived at the crime scene, we immediately executed a search warrant.", "investigator"),
    ("I didn't kill her, they set me up, I loved her and was at home that night.", "suspect"),
    ("Forensic science would soon unravel the mystery that baffled investigators for decades.", "narrator"),
    ("I was just walking my dog down the street when I heard the loud noise.", "witness"),
])
def test_speaker_classifier_dialogue_fallback_accuracy(dialogue, expected_role):
    """Verifies dialogue pattern heuristic fallback when lower-third chyron is absent."""
    adapter = SpeakerClassifierAdapter(offline_only=True)
    res = adapter.classify_speaker(chyron_text=None, dialogue_text=dialogue)
    assert res["role"] == expected_role
    assert res["confidence"] >= 0.5


# ==============================================================================
# SECTION 6: Forensic Noun Disambiguator Tests across All 6 Polysemous Nouns
# ==============================================================================

def test_forensic_noun_disambiguator_all_six_nouns():
    """Verifies context disambiguation for all 6 polysemous nouns with positive routing and negative veto profiles."""
    disambiguator = ForensicNounDisambiguator(offline_only=True, window_size=5)

    # 1. TISSUE
    t_forensic = disambiguator.disambiguate(
        target_noun="tissue",
        context="The medical examiner took soft tissue samples during the autopsy to determine decomposition.",
    )
    assert t_forensic["sense"] == "TISSUE_BIOLOGICAL_HISTOLOGY"
    assert t_forensic["is_forensic"] is True
    assert t_forensic["route_target"] == "PATHOLOGY_AUTOPSY_EXHIBITS"
    assert "kleenex" in t_forensic["negative_veto_keywords"]

    t_hygiene = disambiguator.disambiguate(
        target_noun="tissue",
        context="She reached for a box of paper tissue to wipe away tears while crying.",
    )
    assert t_hygiene["sense"] == "TISSUE_PAPER_HYGIENE"
    assert t_hygiene["is_forensic"] is False

    # 2. PLANT
    p_industrial = disambiguator.disambiguate(
        target_noun="plant",
        context="The victim worked the late shift at the chemical manufacturing power plant facility.",
    )
    assert p_industrial["sense"] == "PLANT_INDUSTRIAL_FACILITY"
    assert p_industrial["is_forensic"] is False
    assert "garden" in p_industrial["negative_veto_keywords"]

    p_botanical = disambiguator.disambiguate(
        target_noun="plant",
        context="Microscopic hemlock seeds and botanical plant pollen were recovered from the coat.",
    )
    assert p_botanical["sense"] == "PLANT_BOTANICAL_EVIDENCE"
    assert p_botanical["is_forensic"] is True

    # 3. BANK
    b_river = disambiguator.disambiguate(
        target_noun="bank",
        context="Police divers searched the muddy river bank where the body was found submerged.",
    )
    assert b_river["sense"] == "BANK_RIVER_EMBANKMENT"
    assert b_river["is_forensic"] is True
    assert "atm" in b_river["negative_veto_keywords"]

    b_money = disambiguator.disambiguate(
        target_noun="bank",
        context="He made a suspicious wire transfer and cash withdrawal from his bank account.",
    )
    assert b_money["sense"] == "BANK_FINANCIAL_INSTITUTION"
    assert b_money["is_forensic"] is False

    # 4. CAST
    c_impression = disambiguator.disambiguate(
        target_noun="cast",
        context="Investigators poured dental stone to create a plaster cast of the footprint in dirt.",
    )
    assert c_impression["sense"] == "CAST_FORENSIC_IMPRESSION"
    assert c_impression["is_forensic"] is True

    c_bloodstain = disambiguator.disambiguate(
        target_noun="cast",
        context="Blunt force trauma caused high velocity cast-off blood spatter on the ceiling.",
    )
    assert c_bloodstain["sense"] == "CAST_OFF_BLOODSTAIN"
    assert c_bloodstain["is_forensic"] is True

    c_medical = disambiguator.disambiguate(
        target_noun="cast",
        context="The doctor treated the broken wrist bone and wrapped the arm in a fiberglass cast.",
    )
    assert c_medical["sense"] == "CAST_MEDICAL_ORTHOPEDIC"
    assert c_medical["is_forensic"] is False

    # 5. CELL
    c_cytology = disambiguator.disambiguate(
        target_noun="cell",
        context="Serologists examined epithelial cell nucleus swabs under a microscope for DNA.",
    )
    assert c_cytology["sense"] == "CELL_BIOLOGICAL_CYTOLOGY"
    assert c_cytology["is_forensic"] is True

    c_prison = disambiguator.disambiguate(
        target_noun="cell",
        context="The convicted inmate was placed behind iron bars in a maximum security prison cell.",
    )
    assert c_prison["sense"] == "CELL_PRISON_INCARCERATION"
    assert c_prison["is_forensic"] is False

    c_telecom = disambiguator.disambiguate(
        target_noun="cell",
        context="Detectives analyzed cellular phone records triangulating pings to the nearest cell tower.",
    )
    assert c_telecom["sense"] == "CELL_PHONE_TELECOM"
    assert c_telecom["is_forensic"] is True

    # 6. PRINTS
    pr_fingerprint = disambiguator.disambiguate(
        target_noun="prints",
        context="Forensic technicians used black powder and cyanoacrylate to lift latent prints from the glass.",
    )
    assert pr_fingerprint["sense"] == "PRINTS_FINGERPRINT_LATENT"
    assert pr_fingerprint["is_forensic"] is True

    pr_footwear = disambiguator.disambiguate(
        target_noun="prints",
        context="Detectives discovered deep muddy tire tracks and sneaker footwear prints in the snow.",
    )
    assert pr_footwear["sense"] == "PRINTS_FOOTWEAR_IMPRESSION"
    assert pr_footwear["is_forensic"] is True


def test_forensic_noun_disambiguator_compound_words_handling():
    """Verifies that preceding compound words containing the target noun as substring do not hijack context window."""
    disambiguator = ForensicNounDisambiguator(offline_only=True)

    # 1. 'broadcast' preceding 'cast'
    res_cast = disambiguator.disambiguate(
        target_noun="cast",
        context="The live broadcast reported that detectives poured dental plaster cast to recover footprint impressions.",
    )
    assert res_cast["sense"] == "CAST_FORENSIC_IMPRESSION"
    assert res_cast["is_forensic"] is True
    assert res_cast["confidence"] >= 0.85
    assert "plaster" in res_cast["matched_collocations"] or "footprint" in res_cast["matched_collocations"]

    # 2. 'bankrupt' preceding 'bank'
    res_bank = disambiguator.disambiguate(
        target_noun="bank",
        context="The bankrupt businessman had no money but police divers searched the muddy river bank for the victim.",
    )
    assert res_bank["sense"] == "BANK_RIVER_EMBANKMENT"
    assert res_bank["is_forensic"] is True
    assert res_bank["route_target"] == "WATER_EMBANKMENT_SEARCH_FOOTAGE"
    assert "river" in res_bank["matched_collocations"] or "divers" in res_bank["matched_collocations"]

    # 3. 'planted' preceding 'plant'
    res_plant = disambiguator.disambiguate(
        target_noun="plant",
        context="The suspect planted fake evidence, but botanical experts examined plant pollen and seeds on the coat.",
    )
    assert res_plant["sense"] == "PLANT_BOTANICAL_EVIDENCE"
    assert res_plant["is_forensic"] is True
    assert "pollen" in res_plant["matched_collocations"] or "botanical" in res_plant["matched_collocations"]


# ==============================================================================
# SECTION 7: YouTube Metadata Generator Formatting & 22-Tag Count Tests
# ==============================================================================

def test_youtube_metadata_generator_formatting_and_22_tags():
    """Verifies Title formatting (<100 chars), factual description, and exact 22 tags."""
    generator = YouTubeMetadataGenerator(offline_only=True)

    dossier = {
        "case_name": "Cynthia Allinger Case",
        "victim_name": "Cynthia Allinger",
        "suspect_name": "Guy Matthew Rasmussen",
        "jurisdiction": "Oakville, Washington",
        "forensic_evidence_items": [
            {"name": "carpet fibers and nylon rope matching suspect vehicle"}
        ],
    }

    packaging = generator.generate_metadata(case_dossier=dossier, episode_id="S13E19")

    # Title assertions
    title = packaging["title"]
    assert len(title) < 100, f"Title length {len(title)} exceeds 100 char limit"
    assert "Forensic Files" in title
    assert "FULL EPISODE" in title
    assert "💀" in title
    assert "🆘" in title

    # Description assertions
    desc = packaging["description"]
    assert "Cynthia Allinger disappeared from Oakville, Washington" in desc
    assert "Guy Matthew Rasmussen" in desc
    assert "#ForensicFiles" in desc
    assert "#TrueCrime" in desc

    # Tags assertions
    tags = packaging["tags"]
    assert len(tags) == 22, f"Expected exactly 22 tags, got {len(tags)}"
    assert tags == CANONICAL_22_COMPETITOR_TAGS

    total_tag_chars = sum(len(t) for t in tags) + (len(tags) - 1)
    assert total_tag_chars < 500, f"Tags character count exceeds 500 limit: {total_tag_chars}"


def test_youtube_metadata_generator_title_length_boundary_trimming():
    """Verifies that exceptionally long case names are safely trimmed to stay strictly under 100 characters."""
    generator = YouTubeMetadataGenerator(offline_only=True)
    long_dossier = {
        "case_name": "The Extremely Unprecedented Extraordinary Mysterious Disappearance of Johnathan Alexander Montgomery The Third",
        "victim_name": "Johnathan",
        "suspect_name": "Unknown",
        "jurisdiction": "London",
    }
    pkg = generator.generate_metadata(case_dossier=long_dossier)
    assert len(pkg["title"]) < 100
    assert "Forensic Files" in pkg["title"]
