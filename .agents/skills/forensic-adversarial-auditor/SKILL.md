---
name: forensic-adversarial-auditor
description: >-
  Supreme Gatekeeper skill for Subagent 5 (AdversarialAuditService) enforcing
  8 Quantitative Production Gates with Strict Binary Veto Authority across
  Provenance (pHash > 10, 0 PIL cards, >0-byte readable media), Conditional DAR
  Framing & Coupled Audio, 3-Stage Pacing & Witness Bounds, Semantic Action-Veto
  & Active Speaker Veto, Alternating Photo Zoom, CapCut v140.0.0 / Remotion V5
  Timeline Integrity, Canonical 9-Folder Quotas (2-Tier Case Motion), and
  YouTube Packaging + SHA-256 Cryptographic Seal. Use whenever auditing any
  CapCut or Remotion episode deliverable before final sign-off.
---

# Forensic Adversarial Auditor Skill (`Subagent 5 — Supreme Gatekeeper`)

Use this skill whenever Subagent 5 (`AdversarialAuditService`) needs to run the independent 8-Gate Adversarial Quality Audit on an episode deliverable (`episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/quality_audit_report.json` + `.sha256`) across either **CapCut V4** (`--engine capcut`) or **Remotion V5** (`--engine remotion`) and exercise **Strict Binary Veto Authority**.

## 1. The 8 Quantitative Production Gates (Strict Boolean AND)

$$\text{Verdict} = \bigwedge_{i=1}^{8} \text{Gate}_i$$

1. **Gate 1 — Provenance, Asset Integrity & Zero Cannibalization (`INV-1 / Rule 4`)**:
   - `0` cannibalized slots (`pHash Hamming distance > 10`, adaptive `<= 5` on `mean_lum < 32.0` nocturnal clips), `0` synthetic PIL text cards (`detect_synthetic_pil_card == False`), `0` `0-byte` or `unreadable_or_corrupt` image/video headers, `0` foreign landmark mismatches.
2. **Gate 2 — Conditional DAR Track V1 Framing & Coupled Audio (`INV-1 / Rule 1`)**:
   - Verifies physical `Track V1` video DAR on disk (`determine_master_framing_strategy`):
     - `4:3` SD source (`DAR < 1.55`): `scale = 1.3347458`, `transform_y = -0.0960452` (`objectFit = "contain"` in Remotion).
     - `16:9` HD source (`DAR >= 1.55`): `scale = 1.0`, `transform_x = 0.0, transform_y = 0.0` (`objectFit = "cover"` in Remotion).
   - Coupled single master audio stream, `v1_volume == 1.0`, `alpha / opacity == 1.0`.
3. **Gate 3 — 3-Stage Timeline Pacing & Witness Cutaway Bounds (`INV-3 / Rule 3`)**:
   - Stage 1 transitions strictly within `[0.0s, 20.5s]`, `0` transitions after `20.5s`.
   - `0%` generic stock (`Video_Vu_An/`) in `[0.0s, 150.0s]`.
   - Stage 3 (`>= 150.0s`) uncovered witness windows on `Track V1` strictly within `[1.95s, 4.05s]`, Act 3 (`>= 750.0s`) overlay hold `>= 3.78s`.
   - **Zero Non-Witness Leaks (`non_witness_leak_violations == 0`, `total_witness_cuts >= 15`)**: Computes exact uncovered intervals of `Track V1` (`[150.0s, duration] \ union(overlays)`) and vetoes any uncovered gap `> 0.08s` not backed by a verified witness window.
4. **Gate 4 — Semantic Alignment, Action-Level Veto & Active Speaker Veto (`INV-4 / Rule 4`)**:
   - `0` unauthorized weapon/collision/surgical/horror B-roll clips (`ActionLevelVetoEngine` across all primary & fallback tiers), `0` intra-episode `BROLL_VIDEO` repeats, `0` talking-head leaks on overlay tracks.
   - **Ground-Truth Frame Verification (`unsynced_faces == 0`)**: Extracts actual video frames from the master `.mp4` at the coupled source timestamp for every Stage 3 witness cutaway gap and verifies an active speaking face via `ActiveSpeakerDetectorAdapter` (including right-facing flipped profile detection and `±0.45s` neighborhood fallback).
5. **Gate 5 — Alternating Photo Zoom Dynamics (`INV-5 / Rule 5`)**:
   - `100%` of `PUBLIC_CASE_IMAGE` segments carry alternating zoom-in / zoom-out dynamics (`KFTypeScaleX/Y` in CapCut or sinusoidal `kenBurns` in Remotion), `0` zoom keyframes on video clips, `>= 14` distinct case photos (`max_uses == 1` in Remotion V5).
6. **Gate 6 — CapCut PC `v140.0.0` / Remotion V5–V6.2 Timeline Integrity & Brightness (`INV-2 / Rule 2 & 5`)**:
   - CapCut: All 4 project files present (`draft_content.json`, `draft_info.json`, `Timelines/project.json`, `draft_meta_info.json`), `new_version == "140.0.0"`, `4` video tracks (`Tầng 1..4`).
   - Remotion: Validated `public/timelines/<ep>.json` conforming to `ForensicTimelineSchema` (`opacity == 1.0`, `0` `sleep_graded` assets), plus `v62_highlights` verification (`[0..1]` `documentHighlights` bounds, `0%` VIDEO/portrait highlights, `parallaxIntensity <= 0.14` on highlighted documents, `0` `#W` witness-gap overlaps on non-chyron `textLayers` respecting `overrides[]`, `0` `"CRIME SCENE · CRIME SCENE"` placeholder maps, and valid finite 48-bin `waveformBins`, backward-compatible with frozen `S14E05`).
7. **Gate 7 — Canonical 9-Folder Episode Tree, Portrait Biometrics & 2-Tier Case Motion Quotas (`INV-7 / Rule 7`)**:
   - Populated canonical folders under `episodes/<EPISODE_ID>/`: `nan_nhan/ >= 2` real faces, `hung_thu/ >= 2` real faces, `boi_canh/ >= 6`, `chung_cu_phap_y/ >= 8`, `nhan_chung_dieu_tra/ >= 6`, and **2-Tier Case Motion Quota** (`cold_open/ >= 3` prologue clips and `cold_open/ + case_motion_broll/ >= 18` combined single-shot clips).
8. **Gate 8 — YouTube Competitor Packaging & Cryptographic Audit Seal (`INV-6 / Rule 6`)**:
   - Valid `youtube_packaging.json` (`@AmericanMonster-h7y` CTR Title, Line-1-repeated Description, 22 Tags), `1280x720` 3-badge thumbnail, and verified `quality_audit_report.json.sha256`.

---

## 2. One-Command CLI Workflow (`scripts/audit_episode_adversarial.py`)

Always run commands with the workspace `.venv` Python interpreter (`-X utf8`). Do **not** write ad-hoc scripts in `scratch/`:

### Step 1A: Audit a Remotion V5 Episode Deliverable (`--engine remotion`)
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-adversarial-auditor\scripts\audit_episode_adversarial.py" `
  --episode S14E05 --engine remotion
```

### Step 1B: Audit a CapCut PC V4 Draft Deliverable (`--engine capcut`)
```powershell
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-adversarial-auditor\scripts\audit_episode_adversarial.py" `
  --episode S14E01 --engine capcut
```
- Writes `episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/quality_audit_report.json` + `.sha256` and `episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/remediation_tickets.json`.
- Exits with code `0` if and only if all 8 gates return `PASS`.
