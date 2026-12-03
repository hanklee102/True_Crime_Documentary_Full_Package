---
name: capcut-true-crime-editor
description: >-
  Build, rebuild, verify, and troubleshoot Forensic Files CapCut PC drafts using
  the V4 pyCapCut pipeline with 7-Defect Remediation (Conditional DAR V1 framing:
  4:3 -> Scale 133% Y=-122 vs 16:9 Native HD -> Scale 100% Y=0, 100% original
  brightness, 2m30s real-case opening with 20s beat-synced transitions, 2-4s
  witness-only cutaways, Visual Semantic Proxy B-roll, Action-Level Ontology Veto,
  0% PIL text cards, and 4-Tier Active Speaker guard). Use when creating or
  updating CapCut drafts, fixing missing drafts on the CapCut Home screen,
  harvesting case footage/photos, or generating visual audit contact sheets.
---

# CapCut True Crime Documentary V4 Production Skill

## 1. End-to-End Rebuild & Verification Pipeline

Always execute commands with `PYTHONIOENCODING='utf-8'`:

1. **Harvest & Render Full-Bleed `16:9` Real Case Photos (`100%` Real Photos, `0%` PIL Cards)**:
   ```powershell
   $env:PYTHONIOENCODING='utf-8'
   # Episode S11E27 (4:3 SD - Purcell):
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\harvest_purcell_public_case_images.py
   # Episode S14E02 (16:9 Native HD - Hear No Evil):
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\harvest_s14e02_public_case_images.py
   ```
2. **Rebuild Full V4 CapCut Drafts & Register in CapCut PC**:
   ```powershell
   $env:PYTHONIOENCODING='utf-8'
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\rebuild_ep1_full_21m_draft.py
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\rebuild_s14e02_full_draft.py
   ```
3. **Run 7-Defect Remediation Suite & 6-Gate V4 Deliverable Verification**:
   ```powershell
   $env:PYTHONIOENCODING='utf-8'
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\tests\test_7_defects_remediation_suite.py
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\verify_ep1_deliverable.py
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\verify_s14e02_deliverable.py
   ```
4. **Generate Visual Comparison Contact Sheets**:
   ```powershell
   $env:PYTHONIOENCODING='utf-8'
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\generate_ep1_visual_contact_sheet.py
   python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\generate_s14e02_visual_contact_sheet.py
   ```

## 2. Six Open-Source Remediation Adapters (`Forensic_Files_iOS27_App/core/adapters/`)

- `dar_framing_adapter.py`: Conditional DAR & multi-timestamp pillarbox detector (`4:3` -> `scale=1.3347458, ty=-0.0960452`; `16:9` Native HD -> `scale=1.0, ty=0.0`).
- `open_clip_adapter.py`: `VisualSemanticProxyAdapter` scoring external B-roll/photos against Track V1 broadcast context while keeping `0%` broadcast B-roll exposed after `150.0s`.
- `spacy_chunker_adapter.py`: Atomic compound noun lock (`chainsaw`, `sign language`, `duct tape`), regex word-boundary matcher (`\b{kw}\b`), and `ActionLevelVetoEngine` (vetoing OR surgery, firearms, and traffic collisions when absent from the case dossier).
- `provenance_verifier_adapter.py`: Enforces `kind: "photo"` (`0%` synthetic `PIL.ImageDraw` cards), multi-word query integrity for Wikimedia Commons harvesting, the 4-Category Archival Source Whitelist (`WHITELISTED_ARCHIVE_DOMAINS`), Blocked Content ID / Commercial Stock Domains (`BLOCKED_YOUTUBE_CONTENT_ID_OR_STOCK_DOMAINS`), and YouTube Monetization Graphic Veto (`YOUTUBE_MONETIZATION_GRAPHIC_VETO_TOKENS`).
- `active_speaker_adapter.py`: Caps Cold Open before the episode title card (`<= 24.5s` for Season 14 HD) and runs the 4-Tier `ActiveSpeakerDetectorAdapter` (face geometry + Farneback mouth optical flow + MAR variance) to prevent talking-head leaks on Track V2.
- `librosa_beat_adapter.py`: Enforces Act 3 sustained holding (`>= 3.8s` per sub-chunk after `750.0s`), soft lighting continuity, and `DeterministicNeutralSafeVault` fallback.

### 2.1 Four-Category Archival Source Whitelist & YouTube Monetization Guardrails (`provenance_verifier_adapter.py`)

- **Whitelisted Archival Domains (`WHITELISTED_ARCHIVE_DOMAINS`)**:
  1. **Federal & State Government / Judicial Repositories (100% Public Domain)**: `courtlistener.com`, `storage.courtlistener.com`, `archives.gov`, `loc.gov`, `justice.gov`, `fbi.gov`, `ujs.sd.gov`
  2. **Open Archival & FOIA Repositories**: `commons.wikimedia.org`, `upload.wikimedia.org`, `wikipedia.org`, `archive.org`, `muckrock.com`
  3. **University Law Library & Special Collections**: `kent.edu`, `csuohio.edu`
  4. **Historical Memorial & Missing Persons Databases**: `findagrave.com`, `charleyproject.org`, `murderpedia.org`
- **Blocked Content ID & Commercial Stock Domains (`BLOCKED_YOUTUBE_CONTENT_ID_OR_STOCK_DOMAINS`)**:
  - `lawandcrime.com`, `courttv.com`, `aetv.com`, `oxygen.com`, `investigationdiscovery.com`, `gettyimages.com`, `apimages.com`, `reuters.com`, `shutterstock.com`, `pexels.com`, `pixabay.com`
- **YouTube Monetization Graphic Veto (`YOUTUBE_MONETIZATION_GRAPHIC_VETO_TOKENS`)**:
  - `autopsy_corpse`, `crime_scene_cadaver`, `dead_body`, `decapitated`, `mutilated_body`, `open_wound_gore`, `severed_head`, `naked_corpse`

## 3. CapCut PC Home Screen Visibility (`root_meta_info.json` Gotcha)

When `CapCut.exe` is running, CapCut caches `root_meta_info.json` in memory and overwrites it on exit or when returning to the Home screen (often creating `*_Updated` duplicates of older drafts). Also, running `pytest` on `test_capcut_draft_exporter.py` creates temporary `*_120s` test drafts.

**Resolution Steps**:
1. Check if `CapCut.exe` is running (`tasklist /FI "IMAGENAME eq CapCut.exe"`). Never forcefully kill `CapCut.exe` while the user is editing.
2. Ensure any obsolete or test draft names (including `*_Updated` and `*_120s`) are listed in `OBSOLETE_BROKEN_DRAFT_NAMES` in `Forensic_Files_iOS27_App/core/capcut_draft_exporter.py`.
3. Re-run `scripts/rebuild_ep1_full_21m_draft.py` or `scripts/rebuild_s14e02_full_draft.py` after `pytest` finishes or once `CapCut.exe` is closed so the target deliverable draft sits at index `#1` (`all_draft_store[0]`) with the newest `tm_draft_modified` microsecond timestamp.

## 4. Key Technical Coordinates, 4-Layer Track Architecture & Schema Reference

- **4-Layer Provenance-Separated Video Track Architecture (`Tầng 1..4`, `0` Audio Tracks)**:
  - **Tầng 1 (`Track V1`, `relative_index=0`)**: Video gốc đã cắt intro và outro (`intro_trim_sec .. target_duration_sec`), kèm âm thanh gốc (`volume = 1.0`, `alpha = 1.0`).
  - **Tầng 2 (`Track V2`, `relative_index=1`)**: Footage/ảnh thật cắt từ chính video gốc trám lên 2 phút 30 giây đầu (`COLD_OPEN_CASE_VIDEO`, `[0.0s .. 150.0s]`).
  - **Tầng 3 (`Track V3`, `relative_index=2`)**: Footage/ảnh thật 100% của vụ án (`PUBLIC_CASE_IMAGE` / `DOSSIER_FRAME` thu thập bên ngoài, gắn Zoom In/Out keyframe `~2.0%/s` xuyên suốt từ `00:00` đến hết video).
  - **Tầng 4 (`Track V4`, `relative_index=3`)**: Footage/ảnh tương tự minh họa ngữ nghĩa (`BROLL_VIDEO` / `BROLL_IMAGE` từ kho `Video_Vu_An`, xuất hiện từ `02:30` đến hết video).
- **CapCut Inspector -> JSON Mapping (`1920x1080` Canvas)**:
  - **`4:3` SD / Pillarboxed Source**: `Scale: 133%` (`scale_x = 1.3347458`, `scale_y = 1.3347458`), `Position: X = 0, Y = -122` (`transform_x = 0.0`, `transform_y = -0.0960452`)
  - **`16:9` Native HD Source**: `Scale: 100%` (`scale_x = 1.0`, `scale_y = 1.0`), `Position: X = 0, Y = 0` (`transform_x = 0.0`, `transform_y = 0.0`)
- **4 Required Files per Draft Folder & `pycapcut==0.0.4` Version Lock**:
  - Pin **`pycapcut==0.0.4`** in `Forensic_Files_iOS27_App/requirements.txt` to lock deterministic CapCut PC `v140.0.0` (`version: 360000`) track/keyframe serialization.
  - `draft_content.json` & `draft_info.json` (`new_version: "140.0.0"`, `version: 360000`)
  - `Timelines/project.json` (CapCut `9.6.0+` Multi-Timeline container index `{"config": ..., "main_timeline_id": ..., "timelines": [...]}` — **NEVER** overwrite it with `draft_content.json`)
  - `draft_meta_info.json` (`draft_fold_path` with forward slashes `/`, `draft_is_invisible: false`)

## 5. Eleven Companion CLI Skills Across All 5 Subagents (`.agents/skills/`)

Delegate specialized episode research, audio/script alignment, asset curation, draft assembly, and 8-gate adversarial auditing to the 11 modular CLI skills:
1. [`forensic-case-dossier-builder`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-case-dossier-builder/SKILL.md) *(Subagent 1)* — Build, enrich, and audit `case_dossier.json` (+ `.sha256`, `>= 5` chronological milestones, `negative_veto_profile`).
2. [`forensic-portrait-hunter`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-portrait-hunter/SKILL.md) *(Subagent 1)* — Hunt, crop (`1920x1080` `16:9` full-bleed, `pHash > 10`), and verify `>= 2–3` real human face portraits in `episodes/<EP>/nan_nhan/` and `hung_thu/`.
3. [`forensic-portrait-enhancer`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-portrait-enhancer/SKILL.md) *(Subagent 1 & 4)* — Enhance portrait clarity, strip 100% of bottom-right Gemini `✦` watermarks, and render `1280x720` `@AmericanMonster-h7y` 3-badge thumbnails.
4. [`forensic-case-photo-harvester`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-case-photo-harvester/SKILL.md) *(Subagent 1)* — Harvest, deduplicate (MD5 + pHash), classify `28–33` real case photos across `boi_canh/`, `chung_cu_phap_y/`, `nhan_chung_dieu_tra/`, render `_<ep>_case_assets_contact_sheet.jpg`, and sync NTFS hardlinks.
5. [`forensic-audio-script-harmonizer`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-audio-script-harmonizer/SKILL.md) *(Subagent 2)* — Audit stereo phase & loudness (`audio_mastering_report.json`), speech-pause alignment (`<= 0.35s`), 8-role speaker classification, and Stage 3 witness cutaway windows (`witness_index.json`).
6. [`forensic-cold-open-extractor`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-cold-open-extractor/SKILL.md) *(Subagent 3)* — Scan, extract, and audit `18–30` clean `1920x1080` (`16:9`) `COLD_OPEN_CASE_VIDEO` clips (`[00:00..02:30]`, 4-Tier `ActiveSpeakerDetectorAdapter` veto, zero lower-third banners).
7. [`forensic-broll-footage-matcher`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-broll-footage-matcher/SKILL.md) *(Subagent 3)* — Audit and repair `BROLL_VIDEO` (`Tầng 4`, `>= 150.0s`) and slot manifests (`0%` generic stock in `[00:00..02:30]`, `ActionLevelVetoEngine`, `0` intra-episode repeats, Stage 3 hold `>= 2.2s`, Act 3 hold `>= 3.8s`).
8. [`forensic-domain-visual-harmonizer`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-domain-visual-harmonizer/SKILL.md) *(Subagent 3)* — Disambiguate polysemous forensic terms, verify cross-track `pHash` uniqueness across `Tầng 2..4`, and audit `alpha == 1.0` (`visual_harmony_report.json`).
9. [`forensic-specialized-science-resolver`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-specialized-science-resolver/SKILL.md) *(Subagent 3)* — Resolve and audit specialized forensic exhibits across the 6 forensic science disciplines in `chung_cu_phap_y/` (`>= 8` files).
10. [`forensic-capcut-draft-builder`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-capcut-draft-builder/SKILL.md) *(Subagent 4)* — Build/audit 4-layer CapCut PC `v140.0.0` drafts and generate `@AmericanMonster-h7y` YouTube Competitor Packaging (`youtube_packaging.json` + `1280x720` thumbnail).
11. [`forensic-adversarial-auditor`](file:///d:/True_Crime_Documentary_Full_Package/.agents/skills/forensic-adversarial-auditor/SKILL.md) *(Subagent 5)* — Run the 8-Gate Adversarial Quality Audit (`quality_audit_report.json` + `.sha256` + `remediation_tickets.json`) with Strict Binary Veto Authority.

