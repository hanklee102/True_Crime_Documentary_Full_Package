---
name: forensic-portrait-enhancer
description: >-
  Verify broadcast-authentic Victim & Suspect portraits against episode MP4 &
  Whisper transcripts, strip bottom-right AI star watermarks (✦), generate and
  composite 1280x720 V4 Mobile-Bold AI-8K documentary thumbnails across 4 case
  archetypes, and enforce YuNet + SFace >= 0.363 biometric likeness. Use
  whenever auditing portraits, cleaning watermarks, or producing/verifying
  YouTube thumbnails for Forensic Files episodes (S01..S14).
---

# Forensic Portrait Verifier & V4 Mobile-Bold AI-8K Thumbnail Skill

Use this skill whenever auditing `nan_nhan/` & `hung_thu/` portraits, stripping bottom-right AI/Gemini watermarks (`✦`), or generating and verifying `1280x720` **V4 Mobile-Bold AI-8K** YouTube thumbnails across `S01..S14`.

## 1. Core Quality & Biometric Invariants

1. **Real Human Portrait Quotas (`>= 2` in `nan_nhan/`, `>= 2` in `hung_thu/`)**:
   - Every portrait in `nan_nhan/` and `hung_thu/` must be a `1920x1080` real human photograph (`0%` gravestones, cemeteries, or prison exteriors) with bottom-right `✦` watermark score `== 0.0`.
2. **Broadcast Video Identity Verification (Eliminate Web-Scrape & Witness Contamination)**:
   - Never trust `nan_nhan/` or `hung_thu/` blindly when names are common or aliases appear in the cold open (e.g., fake alias `"Jack Wilson"` vs. real killer *Mark Eskridge* in `S13E21`).
   - Verify reference portraits against the episode's broadcast `.mp4` (`Forensic_Files_iOS27_App/downloads/*Season XX*Episode YY*.mp4` or `TrackV1_Synced.mp4`) and `*_whisper_transcript.json` arrest/conviction segments (`witness_index.json` excluded). Harvest solo, open-eyed, frontal broadcast mugshots/portraits whenever `ref_in_video < 0.35`.
3. **V4 Mobile-Bold AI-8K Thumbnail Standard (`SFace >= 0.363`)**:
   - Rotate across the 4 case-driven 35mm documentary archetypes (`corkboard`, `split`, `lab_frame`, `dusk_scene`) matched to the episode's primary forensic clue, with `mean_luma >= 78`, `0%` black voids, `48%–65%` Suspect face height, `45–50px` glyph-ink-centered crimson hook pill, top-right `2026` gold badge, and `0.83x` bottom-left `FORENSIC | FILES` logo.

---

## 2. Four-Step Production Workflow

### Step 1: Pre-Flight Broadcast Source Audit & Watermark Cleanup
Verify portrait quotas, strip watermarks, and check `hung_thu/` against the broadcast `.mp4` before calling `image-generator`:
```powershell
.\.venv\Scripts\python.exe -X utf8 d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-enhancer\scripts\enhance_portraits_and_strip_wm.py --episode S12E01 --strip-watermark --audit
.\.venv\Scripts\python.exe -X utf8 d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-enhancer\scripts\render_ai8k_v4_thumbnail.py --episodes S12E01..S12E30 --audit-sources
```
- For any episode reporting `WARN_SCRAPE_MISMATCH` (`ref_in_video < 0.35`), extract the frontal arrest/conviction mugshot directly from the episode `.mp4` at the Whisper transcript conviction timestamp (`witness_index.json` windows excluded) and crop tightly around the target face.

### Step 2: Anti-Drift 4-Archetype Prompting (`image-generator`)
For each episode, build a text-free `16:9` prompt specifying:
- Both verified reference paths (`read_file` both first and pass both in `ImagePaths`).
- Explicit **gender (`FEMALE`/`MALE`), race/skin tone, hair style, eyeglasses, and facial hair** of both Victim and Suspect so `image-generator` preserves 1:1 documentary identity without inventing features or smoothing skin.
- Natural 35mm courtroom/interrogation/dusk lighting (avoid heavy neon red/blue skin tinting), forensic prop elevated at `y = 22%..54%`, Suspect chest-up close-up at `x = 56%..81%, y = 8%..64%`, and top-right `[79%..100%, 0%..24%]` clear bokeh.

### Step 3: Batch Orchestration (`run_workflow` `<= 4` Waves + `schedule` Quota Recovery)
- Run `image-generator` via `run_workflow` in waves of **`<= 4` concurrent agents** (`parallel(wave, safe_gen)`) with incremental JSON checkpointing after each episode.
- If `gemini-3.1-flash-image` returns `429 RESOURCE_EXHAUSTED` with a rolling reset timestamp, preserve completed checkpoints and schedule a one-shot `schedule` timer `~90s` past the reset timestamp to finish remaining waves (never silently downgrade models).

### Step 4: V4 Mobile-Bold Compositing, Proof Sheet & `SFace` Biometric Gate
Composite the clean AI base images, sync `thanh_pham_kiem_dinh/`, `ho_so_tai_lieu/` & `youtube_packaging.json` (`ai_8k_bespoke_cinematic_v4_mobile_bold`), export the season proof sheet, and enforce `SFace >= 0.363`:
```powershell
.\.venv\Scripts\python.exe -X utf8 d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-portrait-enhancer\scripts\render_ai8k_v4_thumbnail.py --episodes S12E01..S12E30 --base-dir <AI_BASE_DIR> --composite --verify-sface --proof-sheet episodes/_batch_reports/S12_Thumbnails_AI8K_Proof.jpg
```
- Visually inspect the generated proof sheet via `read_file` (`0` cropped/occluded faces, `0` square pasted boxes, `0%` `✦` watermark) and re-generate any episode that reports `FAIL_DRIFT` (`best_sim < 0.363`) using a tighter frontal reference crop.
