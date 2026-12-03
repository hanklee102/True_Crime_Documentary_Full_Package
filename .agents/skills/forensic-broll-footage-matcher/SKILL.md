---
name: forensic-broll-footage-matcher
description: >-
  Match, filter, and audit semantic B-Roll footage (BROLL_VIDEO from Video_Vu_An
  on Track V4 / Tang 4 after 02:30) and timeline slot manifests for Forensic
  Files episodes. Enforces 0% generic stock in [00:00-02:30], Atomic Compound
  Noun Lock, Action-Level Ontology Veto (banning unauthorized guns, knives, car
  crashes, surgical OR, horror), zero intra-episode clip repeats, Stage 3 hold
  >= 2.2s, and Act 3 (>= 750s) hold >= 3.8s. Use whenever matching or auditing
  episode B-roll footage and timeline manifests.
---

# Forensic B-Roll Footage Matcher & Timeline Slot Auditor Skill (`Tầng 4` — `[>= 02:30]`)

Use this skill whenever a subagent needs to match, filter, repair, or audit external 1080p B-roll footage (`BROLL_VIDEO` from `Video_Vu_An/`, placed on `Tầng 4` / `tracks[3]` after `150.0s`) and episode slot manifests in `episodes/<EPISODE_ID>/ho_so_tai_lieu/`.

## 1. Core Production Rules (Distilled from `S14E01`, `S14E02`, `S14E03`)

1. **Zero Generic Stock in First 2m30s (`[0.0s .. 150.0s]`)**:
   - `BROLL_VIDEO` (`Video_Vu_An/`) is **strictly forbidden** before `150.0s` (`02:30`).
   - If an upstream slot manifest contains a `BROLL_VIDEO` slot in `[20.0s .. 150.0s]`, replace it with an unused `COLD_OPEN_CASE_VIDEO` (`Tầng 2`), a `PUBLIC_CASE_IMAGE` (`Tầng 3`), or a `2.2s–3.0s` `ORIGINAL_CASE_REVEAL` window on `Tầng 1`.
2. **Atomic Compound Noun Lock & Action-Level Veto ([`spacy_chunker_adapter.py`](file:///d:/True_Crime_Documentary_Full_Package/Forensic_Files_iOS27_App/core/adapters/spacy_chunker_adapter.py))**:
   - Uses full `spaCy` (`en_core_web_sm` with `NER` enabled), 384-D neural semantic embeddings (`BAAI/bge-small-en-v1.5`), and active `RapidOCR` (`run_ocr=True` in [`open_clip_adapter.py`](file:///d:/True_Crime_Documentary_Full_Package/Forensic_Files_iOS27_App/core/adapters/open_clip_adapter.py)) — never falling back to degraded models or disabling NER/OCR.
   - Always match transcript keywords on strict regex word boundaries (`\b{kw}\b`) and lock compound nouns (`chainsaw`, `sign language`, `duct tape`, `blood spatter`, `shoeprint`, `palm print`). Never match `"silver chain"` to `chainsaw` or `"typewriter"` to `sign language`/`pager`.
   - Enforce `ActionLevelVetoEngine` against `case_dossier.json`: unless explicitly present in the episode's crime mechanism, **strictly veto** any `Video_Vu_An/` clip containing:
     - **Firearms**: `gun`, `guns`, `pistol`, `handgun`, `revolver`, `rifle`, `shotgun`, `sniper`, `bullet`, `cartridge`
     - **Bladed Weapons**: `knife`, `knives`, `stabbing`, `dagger`, `machete`
     - **Traffic Collisions**: `transport accident`, `accident scene`, `car crash`, `car accident`, `road accident`
     - **Clinical / Surgical / Horror / Romance**: `operating room`, `surgical`, `paranormal`, `psycho`, `spooky`, `lovers`
3. **Zero Intra-Episode Video Repeats Across Both `Tầng 2` (`Track V2`) and `Tầng 4` (`Track V4`)**:
   - **Track V2 (`tracks[1]`, `COLD_OPEN_CASE_VIDEO`)**: `duplicate_cold_open_clips == 0` (`max_occurrence == 1` across `[0.0s .. 150.0s]`) and `looped_cold_open_clips == 0` (zero `*_loop_*.mp4` files on `Tầng 2`).
   - **Track V4 (`tracks[3]`, `BROLL_VIDEO`)**: `duplicate_broll_clips == 0` (`max_occurrence == 1` across the entire episode, normalized by stripping `_loop_Xs.mp4` suffixes).
4. **Pacing & Witness Cutaway Guardrails (`>= 150.0s`)**:
   - **Witness Cutaways (`TALKING_HEAD_BACKDROP`)**: Strictly `2.0s–4.0s` uncovered windows on Track V1 (`Tầng 1`), separated by `>= 2.2s` of overlay coverage so two witness shots never merge into a `> 4.0s` gap.
   - **Zero `ORIGINAL_CASE_REVEAL` After `150.0s`**: After `02:30`, cover 100% of non-witness spans with `PUBLIC_CASE_IMAGE` (`Tầng 3`) or `BROLL_VIDEO` (`Tầng 4`, `1.0x` normal speed, `0` zoom keyframes).
   - **Sustained Holding**: Every overlay segment in Stage 3 (`>= 150.0s`) must be `>= 2.20s` (zero flash-cuts), and every overlay segment in Act 3 (`>= 750.0s`) must be `>= 3.80s` (`~4.4s` average).

---

## 2. One-Command CLI Workflow (`scripts/audit_and_match_broll_slots.py`)

Always run with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Audit Timeline Slot Manifests & CapCut Draft B-Roll Compliance
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-broll-footage-matcher\scripts\audit_and_match_broll_slots.py --episode S14E01 --audit
```
- Audits `episodes/<EPISODE_ID>/ho_so_tai_lieu/` slot manifests and the registered CapCut V4 draft in `CapCut_Drafts/`.
- Verifies `0` stock B-roll in `[0..150s]`, `0` banned weapon/accident/surgical/horror B-roll clips, `0` intra-episode `BROLL_VIDEO` repeats, `0` Stage 3 flash-cuts (`< 2.18s`), and `0` Act 3 micro-cuts (`< 3.78s`).

### Step 2: Auto-Repair Stage 2 Stock Leaks (`< 150.0s`) in Slot Manifests
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-broll-footage-matcher\scripts\audit_and_match_broll_slots.py --episode S14E03 --fix-stage2-stock --audit
```
- Converts any `BROLL_VIDEO` leaked into `[20.0s .. 150.0s]` into `ORIGINAL_CASE_REVEAL` (if `2.0s–3.2s`) or swaps in an unused `COLD_OPEN_CASE_VIDEO` clip, then syncs the updated manifest to `episodes/<EPISODE_ID>/ho_so_tai_lieu/`.
