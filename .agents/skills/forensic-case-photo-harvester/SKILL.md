---
name: forensic-case-photo-harvester
description: >-
  Harvest, deduplicate (MD5 + pHash), validate (1920x1080 16:9 full-bleed, 0%
  PIL text cards, 0% pillarbox bars, pHash > 10), classify into the 5 photo
  subfolders (nan_nhan, hung_thu, boi_canh, chung_cu_phap_y,
  nhan_chung_dieu_tra), and generate visual contact sheets for Forensic Files
  episodes. Use whenever auditing, cleaning, or harvesting episode case photos.
---

# Forensic Case Photo Harvester Skill (`boi_canh/`, `chung_cu_phap_y/`, `nhan_chung_dieu_tra/`)

Use this skill whenever a subagent needs to harvest, deduplicate, audit, or classify the `28–33` real case photographs (`PUBLIC_CASE_IMAGE`, `Tầng 3`) for an episode under `episodes/<EPISODE_ID>/`.

## 1. Core Production Rules (Distilled from `S14E01`, `S14E02`, `S14E03`)

1. **Quota & Subfolder Distribution (`28–33` Distinct `1920x1080` Photos)**:
   - Every episode must have **`28–33` unique real photographs** distributed across the 5 photo subfolders:
     - `nan_nhan/` (`>= 2–3` real victim face portraits)
     - `hung_thu/` (`>= 2–3` real suspect mugshot/face portraits)
     - `boi_canh/` (`>= 6` crime scene, house exterior, vehicle, bridge, city skyline, or landmark photos)
     - `chung_cu_phap_y/` (`>= 8` physical evidence, DNA autoradiograph, latent fingerprint/palm print, footwear impression, weapon/tool mark, or microscopy photos)
     - `nhan_chung_dieu_tra/` (`>= 6` police cruiser, interrogation room, forensic scientist, county courthouse, state supreme court, or press/dispatch photos)
2. **Strict Visual & Provenance Guardrails**:
   - **100% Real Photographs (`kind: "photo"`)**: `0%` synthetic PIL text cards (`detect_synthetic_pil_card == False`), `0%` vector diagrams/maps/clipart.
   - **Full-Bleed `1920x1080` (`16:9`) & 100% Original Brightness**: Crop with upper-focal priority (`y0 = 0.21 * (h - new_h)`), Lanczos4 upscale, `left_strip_mean >= 8.0` and `right_strip_mean >= 8.0` (zero black pillarbox sidebars), `mean_luminance in [25, 235]`, `sigma_color >= 6.0`.
   - **Multi-Word Query Preservation**: When querying Wikimedia Commons API, always keep full multi-word search phrases (`"Iowa State Penitentiary Fort Madison"`, `"Scanning electron microscope laboratory"`). Never split failed multi-word queries into single-word tokens.
   - **Zero Duplicate & Zero Stale Cache Drift**:
     - Purge debug/probe leftovers (`probe_*.jpg`) and prevent duplicate subjects (e.g., two nearly identical hamburger bun or footprint photos with `pHash distance <= 6`).
     - Synchronize NTFS hardlinks (`st_ino` parity) across `broll_cache/public_case_photos_<ep>/`, `broll_cache/<ep>/case_photos/`, and `episodes/<EPISODE_ID>/<subfolder>/`.
3. **Alternating `~2.0%/s` Zoom Keyframes on Timeline (`Tầng 3`)**:
   - Every `PUBLIC_CASE_IMAGE` placed on Track V3 (`tracks[2]`) gets alternating **Zoom In** (`1.00 -> 1.08..1.12`, anchored at `(0,0)` at start) and **Zoom Out** (`1.08..1.12 -> 1.00`, anchored at `(0,0)` at end) keyframes (`KFTypeScaleX` + `KFTypeScaleY`), hold duration `3.5s–6.0s`, and `max_uses <= 2` (`1` preferred).

---

## 2. One-Command CLI Workflow (`scripts/audit_and_harvest_case_photos.py`)

Always run with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Audit All 5 Photo Subfolders, Detect Duplicates & Generate Labeled Contact Sheet
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-case-photo-harvester\scripts\audit_and_harvest_case_photos.py --episode S14E01 --audit --contact-sheet
```
- Audits all `.jpg` files in `nan_nhan/`, `hung_thu/`, `boi_canh/`, `chung_cu_phap_y/`, and `nhan_chung_dieu_tra/`.
- Checks subfolder quotas, `1920x1080` dimensions, pillarbox strips, PIL card detector, `pHash > 10` against broadcast keyframes, intra-episode MD5/pHash duplicates, and NTFS hardlink `st_ino` parity.
- Renders `episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/_<ep>_case_assets_contact_sheet.jpg` and **requires the subagent to view it with `read_file`**.

### Step 2: Purge Stale/Probe Files & Synchronize Canonical NTFS Hardlinks
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-case-photo-harvester\scripts\audit_and_harvest_case_photos.py --episode S14E01 --purge-stale --sync --contact-sheet
```
- Removes any `probe_*.jpg` or orphan files not in the episode's `case_manifest.json`, re-classifies via `EpisodePathResolver.classify_case_photo`, and hardlinks (`os.link`) every verified photo into its canonical subfolder under `episodes/<EPISODE_ID>/`.
