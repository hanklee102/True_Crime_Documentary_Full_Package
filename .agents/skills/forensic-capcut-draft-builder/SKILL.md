---
name: forensic-capcut-draft-builder
description: >-
  Assemble, export, and audit 4-layer CapCut PC v140.0.0 drafts (Tang 1..4,
  Conditional DAR V1 framing, coupled audio, 100% original brightness, Stage 1
  transitions, alternating ~2.0%/s photo zoom keyframes) and generate complete
  @AmericanMonster-h7y YouTube Competitor Packaging (CTR Title, Description, 22
  Tags, and 1280x720 3-badge Thumbnail) for Forensic Files episodes. Use
  whenever running Subagent 4 (CapCutCompositionService) or packaging an episode
  for YouTube.
---

# Forensic CapCut Draft Builder & YouTube Packager Skill (`Subagent 4`)

Use this skill whenever Subagent 4 (`CapCutCompositionService`) needs to build, register, or audit a CapCut PC `v140.0.0` (`version: 360000`) 4-layer draft and generate the `@AmericanMonster-h7y` YouTube competitor packaging (`youtube_packaging.json` + `1280x720` 3-badge thumbnail).

## 1. Core Production Rules & Quality Invariants

1. **4-Layer Provenance-Separated Track Architecture (`Tầng 1..4`) & Coupled Audio**:
   - **Tầng 1 (`Track V1`, `relative_index=0`)**: Trimmed master episode video (`intro_trim_sec .. target_duration_sec`) with Conditional DAR framing (`4:3` SD Zoom `1.3347458`, `Y=-0.0960452` vs `16:9` Native `1.0`, `X=0, Y=0`) and coupled broadcast audio (`volume=1.0`, `0` separate audio tracks).
   - **Tầng 2 (`Track V2`, `relative_index=1`)**: `COLD_OPEN_CASE_VIDEO` clips in `[0.0s .. 150.0s]`.
   - **Tầng 3 (`Track V3`, `relative_index=2`)**: `PUBLIC_CASE_IMAGE` real case photos (`0.0s .. End`) with alternating `~2.0%/s` Zoom In/Out keyframes (`KFTypeScaleX` + `KFTypeScaleY`, `uniform_scale.on = true`).
   - **Tầng 4 (`Track V4`, `relative_index=3`)**: `BROLL_VIDEO` semantic B-roll from `Video_Vu_An/` strictly in `[150.0s .. End]` (`0` zoom keyframes).
   - **Coupled Timeline Interlock (`Tầng 1` vs `Tầng 2..4`)**: Keep `Tầng 2..4` 100% open during every verified `witness_index.json` window (`2.0s–4.0s`) so the speaking witness on `Tầng 1` is unobstructed, and cover 100% of all non-witness intervals in `[150.0s .. End]` on `Tầng 2..4` (`0` uncovered leaks `> 0.08s`).
2. **100% Original Brightness & CapCut Registration Hygiene**:
   - Every segment across all 4 tracks keeps `alpha = 1.0`, `0` masks, and `0` `sleep_graded` assets.
   - Writes all 4 project files (`draft_content.json`, `draft_info.json`, `Timelines/project.json`, `draft_meta_info.json`), backs up `root_meta_info.json`, and prunes obsolete test drafts (`*_Updated`, `*_120s`).
3. **YouTube Competitor Packaging (`@AmericanMonster-h7y` Standard)**:
   - **Title Formula**: `Forensic Files 2026 FULL EPISODE 💀 [3–5 Word Case Hook] 🆘 True Crime Documentary`
   - **Description Formula**: Line 1 repeats the exact Title, followed by a 1-paragraph factual case summary and `#ForensicFiles #ForensicFiles2026 #TrueCrime #TrueCrimeDocumentary #ColdCaseFiles #CrimeDocumentary`.
   - **Tags (`22` Exact Tags, `449/500` chars)**: Matches the `@AmericanMonster-h7y` tag list.
   - **Thumbnail (`1280x720` Single-Portrait + 3-Badge Layout)**: Real portrait from `nan_nhan/`, `0%` bottom-right Gemini `✦` watermark, composited with `NEW` crimson brush, `2026` 3D gold balloon, and `FORENSIC | FILES` logo.

---

## 2. One-Command CLI Workflow (`scripts/build_and_export_capcut_draft.py`)

Always run commands with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Audit CapCut V4 Draft & Generate `@AmericanMonster-h7y` YouTube Packaging
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-capcut-draft-builder\scripts\build_and_export_capcut_draft.py --episode S14E01 --build-packaging --audit
```
- Audits the 4-layer CapCut `v140.0.0` draft in `CapCut_Drafts/`, generates `episodes/<EPISODE_ID>/ho_so_tai_lieu/youtube_packaging.json` and `episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/<ep>_youtube_thumbnail_1280x720.jpg`, and verifies 100% Rule 1, 2, 5, and 6 compliance.

### Step 2: Rebuild CapCut V4 Draft from Episode Slot Manifest
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-capcut-draft-builder\scripts\build_and_export_capcut_draft.py --episode S14E01 --rebuild-draft --build-packaging --audit
```

### Step 3: Manage & Auto-Route CapCut Exported Videos (`episodes/<EPISODE_ID>/video_xuat/`)
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\Forensic_Files_iOS27_App\scripts\capcut_export_watcher.py --once
```
- Synchronizes CapCut PC's `HKCU\Software\Bytedance\CapCut\Modules\Export\ExportPath` to `episodes/<ACTIVE_EPISODE>/video_xuat/`, routes all exported `.mp4` videos into `episodes/<EPISODE_ID>/video_xuat/Forensic_Files_<EPISODE_ID>_<Slug>_V4_Full16x9.mp4`, removes duplicate renders, and writes `export_manifest.json`.
- Run with `--watch` to keep a lightweight background daemon polling `.locked` in CapCut PC and auto-routing exported `.mp4` files in real time.
