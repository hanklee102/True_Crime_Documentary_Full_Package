---
name: forensic-domain-visual-harmonizer
description: >-
  Disambiguate polysemous forensic nouns (tissue, plant, bank, cast, cell,
  prints), audit cross-track and cross-act perceptual hash (pHash) collisions
  across Tang 2..4, enforce 100% original brightness (alpha=1.0, 0 sleep_graded),
  and verify camera motion & visual continuity in visual_harmony_report.json for
  Forensic Files episodes. Use whenever auditing or harmonizing Subagent 3
  visual matching across tracks.
---

# Forensic Domain Visual Harmonizer Skill (`Subagent 3` — `Tầng 2..4`)

Use this skill whenever Subagent 3 (`FootageMatchingService`) needs to disambiguate polysemous transcript terms, verify cross-track/cross-act visual diversity (`pHash >= 10`), and audit luminance/motion harmony across `Tầng 2`, `Tầng 3`, and `Tầng 4`.

## 1. Core Production Rules & Quality Invariants

1. **Contextual Polysemy Disambiguation**:
   - Resolves ambiguous English nouns using surrounding forensic sentence context before matching against `Video_Vu_An/`:
     - `"tissue"` + (`autopsy`, `skin`, `dna`, `sample`, `microscope`, `blood`) -> `HISTOLOGY_BIOLOGICAL_TISSUE` (bans household paper facial tissue).
     - `"plant"` + (`manufacturing`, `factory`, `shift`, `worker`, `industrial`) -> `INDUSTRIAL_FACILITY` vs (`botany`, `pollen`, `leaf`, `root`, `seed`) -> `BOTANICAL_TRACE`.
     - `"bank"` + (`river`, `creek`, `water`, `bridge`, `mud`) -> `RIVERBANK_SHORELINE` vs (`account`, `check`, `teller`, `deposit`, `atm`) -> `FINANCIAL_INSTITUTION`.
     - `"cast"` + (`dental`, `bitemark`, `plaster`, `impression`, `tire`, `shoe`) -> `FORENSIC_IMPRESSION_CAST`.
     - `"cell"` + (`dna`, `nucleus`, `blood`, `epithelial`, `white`) -> `MICROSCOPIC_CELL` vs (`prison`, `jail`, `inmate`, `bunk`) -> `CORRECTIONAL_CELL` vs (`tower`, `phone`, `call`, `ping`) -> `CELLULAR_TELECOM`.
2. **Cross-Track & Cross-Act Visual Uniqueness (`Tầng 2..4`)**:
   - `Tầng 2` (`COLD_OPEN_CASE_VIDEO`): `max_uses == 1` inside `[0.0s..150.0s]`.
   - `Tầng 3` (`PUBLIC_CASE_IMAGE`): `>= 14` distinct photos used on timeline, `max_uses <= 2` per photo, pairwise `pHash Hamming distance >= 8` between distinct case photos.
   - `Tầng 4` (`BROLL_VIDEO`): `0` clips in `[0.0s..150.0s]`, `max_uses == 1` in `[150.0s..End]`.
3. **100% Original Brightness & Zero Darkening LUTs**:
   - Every segment across `Tầng 1..4` must keep `alpha == 1.0`, `0` `sleep_graded` paths, and `mean_luminance >= 20.0`.

---

## 2. One-Command CLI Workflow (`scripts/harmonize_visual_domain.py`)

Always run commands with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Audit Cross-Track Harmony, Polysemy Guard, & pHash Uniqueness
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-domain-visual-harmonizer\scripts\harmonize_visual_domain.py --episode S14E01 --audit
```
- Writes `episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/visual_harmony_report.json` and verifies zero polysemy mismatches, zero cross-track repeat violations, and 100% original brightness.
