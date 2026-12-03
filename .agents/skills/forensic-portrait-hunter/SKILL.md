---
name: forensic-portrait-hunter
description: >-
  Hunt, extract, crop to full-bleed 1920x1080 (16:9), and verify real human face
  portraits of the victim (nan_nhan/) and perpetrator/mugshots (hung_thu/) for
  Forensic Files episodes. Combines deterministic trafilatura + BeautifulSoup
  whitelisted archival web extraction (forensicfilesnow.com, murderpedia.org,
  thecinemaholic.com, findagrave.com, courtlistener.com, wikipedia.org,
  wikimedia.org) with broadcast archival portrait/mugshot frame scanning, YuNet
  face verification, 0% bottom-right watermark veto, and imagehash/pHash > 10
  deduplication. Use whenever populating or auditing nan_nhan/ and hung_thu/
  subfolders for any episode.
---

# Forensic Portrait Hunter Skill (`nan_nhan/` & `hung_thu/`)

Use this skill whenever a subagent needs to find, extract, crop, or verify **real human face portraits** of the victim (`episodes/<EPISODE_ID>/nan_nhan/`) and perpetrator/suspect (`episodes/<EPISODE_ID>/hung_thu/`).

## 1. Core Production Rules (Distilled from `S13E01`, `S14E01`–`S14E05`)

1. **Mandatory Real Face Quotas (`>= 2–3` Face Portraits Each)**:
   - `episodes/<EPISODE_ID>/nan_nhan/` MUST contain **`>= 2` (recommended `3`) clear, real human face portraits** of the victim (studio portrait, smiling headshot, family photo).
   - `episodes/<EPISODE_ID>/hung_thu/` MUST contain **`>= 2` (recommended `3`) clear, real human face/mugshot portraits** of the perpetrator (official DOC/police booking mugshot, arrest custody shot, courtroom trial portrait, or interrogation shot).
   - **Strictly Forbidden**: Never leave `nan_nhan/` or `hung_thu/` populated only with faceless cemetery/grave landscapes, prison building exteriors, cellblock bars, or handcuff stock photos. Route inanimate cemetery/prison building exteriors to `boi_canh/`.
2. **Closed-Loop Dual-Source Hunting Strategy**:
   - **Source A — Automated Whitelisted Archival Web Portrait Hunter (`--hunt-web` via `core/services/archival_web_extractor.py`)**:
     - Automatically triggered via `--hunt-web` or whenever `--scan-video-grid` finds `< 2` verified human faces in broadcast frames.
     - Restricts fetches strictly to whitelisted archival/legal domains (`forensicfilesnow.com`, `law.justia.com`, `justia.com`, `courtlistener.com`, `murderpedia.org`, `findagrave.com`, `thecinemaholic.com`, `wikipedia.org`, `wikimedia.org`) with `timeout=12` and strict anti-CAPTCHA skip guard (`0%` bypass attempts).
     - Validates every candidate through `YuNet` (`PortraitIdentityVerifier`) human face detection (`0%` stone statues), `0%` bottom-right AI/Gemini `✦` watermark veto, face-centered `1920x1080` (`16:9`) formatting, and `imagehash` (`phash` + `dhash` `hamming > 10`) + `ProvenanceAuditor` (`pHash > 10`) zero-cannibalization.
   - **Source B — Broadcast Archival Portrait & Mugshot Frame Extraction (`pHash > 10`)**:
     - Scans the episode video in `Forensic_Files_iOS27_App/downloads/`:
       - **Victim introduction window (`40s .. 200s` & `1180s .. 1225s`)**
       - **Suspect arrest / interrogation / trial / conviction window (`450s .. 1215s`, plus late verdict window `t >= 0.85 * dur` allowing `1–3` faces when courtroom counsel stands beside the defendant)**
     - **ASL / Pre-Arrest Suspect Self-Veto Guard (`episode_v6_bootstrap.py`)**: Exclude strong role-narration windows (`v_nar/s_nar >= 2.5`) when seeding `studio_speaker_embs` so suspects signing ASL or appearing in pre-arrest interviews never self-veto their own mugshots; cluster static archival frames (`face_diff_02s <= 3.8`) before accepting `< 2` portraits, and retry `"First Last"` web queries when 3+ token names include a middle name.
     - Crops out broadcast picture frames or lower-third banners, formats to `1920x1080` (`16:9`) with upper-focal priority, and verifies `pHash Hamming distance > 10` against indexed broadcast keyframes.
3. **Zero Pillarbox, Zero Watermark & Immutability Guard**:
   - Every saved `.jpg` must be `1920x1080`, `448x252 INTER_AREA` `detect_overlay_border_defect == None`, `detect_synthetic_pil_card == False`, `0%` bottom-right watermark, and `0` `448x252` DCT-pHash, horizontal-mirror (`tile[:, ::-1, :]`), or same-frame subcrop (`_get_portrait_clone_detector()`) clones.
   - `S13E01` is permanently locked unless `FORENSIC_ALLOW_LOCKED_MUTATION=1`; `S14E05` unlocks once upgraded to V6.5 (`v6_visual_hygiene_manifest.json` `version >= 2`).

---

## 2. One-Command CLI Workflow (`scripts/hunt_and_verify_portraits.py`)

Always run commands with `.venv\Scripts\python.exe -X utf8`:

### Step 1: Audit Existing Portraits & Generate Visual Portrait Grid
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-hunter\scripts\hunt_and_verify_portraits.py `
  --episode S13E01 --audit
```

### Step 2: Hunt Missing Portraits from Whitelisted Web Archives (`< 2` Verified Faces)
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-hunter\scripts\hunt_and_verify_portraits.py `
  --episode S05E01 --hunt-web --dry-run
```
- Pass `--archival-url "https://..."` to target specific whitelisted pages, or `--offline` to disable network requests.

### Step 3: Scan Episode Video & Extract Tightly Cropped Broadcast Portraits (`pHash > 10`)
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-hunter\scripts\hunt_and_verify_portraits.py `
  --episode S14E01 --scan-video-grid --window victim

& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-hunter\scripts\hunt_and_verify_portraits.py `
  --episode S14E01 --extract-timestamp 95.0 --crop 0.02,0.98,0.14,0.56 `
  --role victim --asset-id s14e01_case_32_christina_sanoubane_victim_family_portrait `
  --source-url "https://thecinemaholic.com/christina-sanoubane-murder/"
```

---

## 3. Classification & Naming Guardrails

- **Victim Portrait Filenames (`nan_nhan/`)**: Include `<victim_name>_victim_portrait`, `victim_studio_portrait`, `victim_headshot`, or `victim_family_portrait`. Do **not** include `courthouse`, `autopsy`, `dna`, or `police`.
- **Suspect Portrait Filenames (`hung_thu/`)**: Include `<suspect_name>_suspect_mugshot`, `booking_mugshot_portrait`, `suspect_jail_custody_mugshot`, or `booking_custody_portrait`.
