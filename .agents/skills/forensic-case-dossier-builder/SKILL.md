---
name: forensic-case-dossier-builder
description: >-
  Build, enrich, and audit schema-compliant legal case dossiers (case_dossier.json
  + .sha256) in episodes/<EPISODE_ID>/ho_so_tai_lieu/ for Forensic Files episodes.
  Extracts real victim and perpetrator identities, appellate court citations,
  chronological milestones, forensic evidence items, and negative veto keywords
  for ActionLevelVetoEngine using deterministic trafilatura whitelisted archival
  web extraction + Whisper/Catalog NER synthesis. Enforces 0% generic placeholders.
  Use whenever initializing a new episode or auditing case_dossier.json.
---

# Forensic Case Dossier Builder Skill (`ho_so_tai_lieu/case_dossier.json`)

Use this skill whenever Subagent 1 (`CaseResearchService`) needs to build, enrich, or audit the canonical legal case dossier (`episodes/<EPISODE_ID>/ho_so_tai_lieu/case_dossier.json`) for any *Forensic Files* episode (`S01..S14` + Specials).

## 1. Core Production Rules & Quality Invariants

1. **Zero Generic Placeholders (`0.0%` Dummy Data) & Anonymous/Surviving Victim Protocol (`victim_display_mode: "anonymous_collective"`)**:
   - Every homicide/named-victim `case_dossier.json` MUST contain the real historical victim name(s), perpetrator full name(s), exact city/county/state jurisdiction and court citation, real incident date (`YYYY-MM-DD`, `Month DD, YYYY`, or `YYYY`), `>= 4` specific forensic evidence items, and `>= 3` named investigators/prosecutors/forensic examiners.
   - **Anonymous / Surviving Collective Victims (e.g. `S05E01`)**: When victims are unnamed survivors or collective groups (`"Surviving Victims in Lafayette, Louisiana (Badge of Deceit)"`), `normalize_anonymous_and_leak_free_dossier` sets `"victim_display_mode": "anonymous_collective"`, extracts `"jurisdiction": "Lafayette, Louisiana"` and quarantines `"broadcast_episode_title"` (never rendered on-screen), sets `victim.name = "Confidential Case Subjects"`, and formats `case_name = "State v. <Perpetrator> — <City, State> Forensic Investigation"` with `0%` `SxxExx` or show-brand strings in display fields.
   - Placeholder strings such as `"Case Victim"`, `"Unknown Suspect"`, `"1990-01-01"`, `"Generic City"`, `"Surviving Victims in"`, or `"TBD"` are strictly banned (**Binary Veto**).
2. **Automatic Whitelisted `trafilatura` Archival Web Enrichment (`core/services/archival_web_extractor.py`)**:
   - When building a brand-new unseen episode dossier (`--build` or `--web-enrich`), `build_and_verify_case_dossier.py` automatically queries whitelisted archival/legal repositories (`forensicfilesnow.com`, `law.justia.com`, `justia.com`, `courtlistener.com`, `murderpedia.org`, `findagrave.com`, `thecinemaholic.com`, `wikipedia.org`, `wikimedia.org`) via `trafilatura` (`timeout=12`, strict anti-CAPTCHA skip guard) and merges extracted citations, dates, jurisdictions, and forensic evidence with `catalog.json` + Whisper NER.
   - Degrades 100% gracefully offline (`--offline`) and never mutates locked reference episodes (`S13E01`, `S14E05`).
3. **Chronological Case Milestones (`>= 5` Milestones)**:
   - Every dossier is enriched with `chronological_milestones` covering: (1) incident/disappearance, (2) crime scene discovery, (3) primary forensic laboratory breakthrough, (4) suspect arrest/indictment, and (5) trial conviction & appellate affirmance.
4. **Negative Veto Profile (`negative_veto_profile`)**:
   - Automatically analyzes the episode's `key_evidence`, `victim`, `suspect`, and transcript to compute which high-risk visual categories (`FIREARMS`, `BLADED_WEAPONS`, `TRAFFIC_COLLISION`, `CLINICAL_SURGICAL_PROCEDURES`) are **absent** from the case and must be strictly vetoed by `ActionLevelVetoEngine` in Subagent 3.
5. **Canonical 9-Folder Scaffolding & Hardlink Mirroring**:
   - Scaffolds all canonical subdirectories under `episodes/<EPISODE_ID>/`, writes `case_dossier.json` + `case_dossier.json.sha256` to `episodes/<EPISODE_ID>/ho_so_tai_lieu/`, and links them to `Forensic_Files_iOS27_App/assets/broll_cache/<ep>/`.

---

## 2. One-Command CLI Workflow (`scripts/build_and_verify_case_dossier.py`)

Always run commands with `.venv\Scripts\python.exe -X utf8`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Build or Enrich `case_dossier.json` for Any Episode (Auto Whitelisted Web Enrichment)
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-case-dossier-builder\scripts\build_and_verify_case_dossier.py `
  --episode S05E01 --build --audit
```
- Optional flags:
  - `--archival-url "https://forensicfilesnow.com/..."`: Supply one or more explicit whitelisted archival URLs.
  - `--web-enrich`: Force whitelisted `trafilatura` web enrichment on an existing draft dossier.
  - `--offline`: Disable network lookups and rely strictly on local transcript + catalog metadata.

### Step 2: Audit Existing `case_dossier.json`
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-case-dossier-builder\scripts\build_and_verify_case_dossier.py `
  --episode S13E01 --audit
```
- Verifies Draft-07 schema compliance (`CASE_DOSSIER_SCHEMA`), checks `0%` placeholder tokens, validates `chronological_milestones >= 5`, verifies `negative_veto_profile`, and confirms `.sha256` cryptographic integrity.
