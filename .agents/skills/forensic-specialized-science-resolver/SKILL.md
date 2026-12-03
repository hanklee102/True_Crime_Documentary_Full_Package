---
name: forensic-specialized-science-resolver
description: >-
  Map, resolve, and audit specialized forensic science evidence slots across the
  6 core forensic disciplines (Odontology/Impressions, DNA/Electrophoresis,
  Toxicology/GC-MS, Trace/Fibers/Toolmarks, Chemiluminescence/Blood Spatter, and
  Questioned Documents/Digital/Acoustic) against episodes/<EPISODE_ID>/chung_cu_phap_y/
  (>= 8 verified 1920x1080 exhibits). Use whenever resolving or auditing
  specialized forensic exhibits in Subagent 3.
---

# Forensic Specialized Science Resolver Skill (`Subagent 3` — `chung_cu_phap_y/`)

Use this skill whenever Subagent 3 (`FootageMatchingService`) needs to resolve or audit specialized forensic science evidence slots across the 6 technical disciplines and verify that `episodes/<EPISODE_ID>/chung_cu_phap_y/` (`>= 8` files) covers every forensic breakthrough listed in `case_dossier.json`.

## 1. The 6 Core Forensic Science Disciplines

1. **`FORENSIC_ODONTOLOGY_IMPRESSION`**:
   - Bitemark overlays, dental stone casts, palatal rugae, latent palm/fingerprints, bare footprint / footwear ridge impressions (e.g., hamburger bun impression, Ron Smith latent print exam).
2. **`DNA_SEROLOGY_ELECTROPHORESIS`**:
   - PCR amplification, STR capillary electrophoresis, autoradiographs, paternity/kinship banding, bone marrow / bloodstain / swab DNA profiling.
3. **`TOXICOLOGY_GCMS_SPECTROMETRY`**:
   - Gas chromatography–mass spectrometry (`GC-MS`), carbon monoxide (`CO`) / carboxyhemoglobin saturation, soot inhalation, poison/drug assays.
4. **`TRACE_FIBERS_TAPES_TOOLMARKS`**:
   - Duct tape scrim fabric match, chainsaw wood-chip/kerf striation, broken metal fracture match (frying pan collar), utility knife/claw hammer toolmarks, carpet fibers, ballistic rifling striations.
5. **`CHEMILUMINESCENCE_BLOOD_SPATTER`**:
   - Luminol / BlueStar darkroom chemiluminescence, cast-off blood spatter geometry, sink/bathtub cleanup luminescence.
6. **`QUESTIONED_DOCUMENTS_DIGITAL_ACOUSTIC`**:
   - ESDA indented writing, TTY/pager telecommunications records, wiretap microcassette acoustic analysis, CCTV/hard-drive recovery.

---

## 2. One-Command CLI Workflow (`scripts/resolve_specialized_science_assets.py`)

Always run commands with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Resolve & Audit Specialized Forensic Exhibits (`chung_cu_phap_y/`)
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-specialized-science-resolver\scripts\resolve_specialized_science_assets.py --episode S14E01 --audit
```
- Maps `case_dossier.json` (`key_evidence`) to the 6 forensic science disciplines, verifies `>= 8` real `1920x1080` forensic exhibits in `episodes/<EPISODE_ID>/chung_cu_phap_y/`, and writes `episodes/<EPISODE_ID>/ho_so_tai_lieu/specialized_science_resolution_report.json`.
