---
name: forensic-cold-open-extractor
description: >-
  Scan, extract, crop to full-bleed 1920x1080 (16:9), and audit 22-33 authentic
  case video clips (COLD_OPEN_CASE_VIDEO, >= 2.45s physical duration, 0 looped
  clips, max_uses=1, 0 internal cuts or 1990s cross-dissolves) in
  episodes/<EPISODE_ID>/cold_open/ for the first 2m30s [00:00-02:30]. Enforces
  safe zone boundaries (raw_end <= 24.5s or raw_start >= intro_trim_sec),
  PySceneDetect + ForensicDissolveSlopeV1 single-shot verification,
  4-Tier ActiveSpeakerDetectorAdapter veto, center 911 quote-banner veto, and
  multi-feature HSV + RGB L1 + dHash deduplication.
  Use whenever extracting or auditing Cold Open case clips.
---

# Forensic Cold Open & Case Video Extractor Skill (`cold_open/` — `[00:00..02:30]`)

Use this skill whenever a subagent needs to extract, sanitize, or audit the `22–33` authentic case video clips (`COLD_OPEN_CASE_VIDEO`, `Tầng 2`) in `episodes/<EPISODE_ID>/cold_open/` that cover the first 2 minutes 30 seconds (`[0.0s .. 150.0s]`).

## 1. Core Production Rules (Distilled from `S14E01..S14E21`)

1. **Why `22–33` Distinct Non-Looped Case Video Clips (`>= 2.45s` Each) Are Required**:
   - In Stage 1 (`00:00–00:20`) and Stage 2 (`00:20–02:30`), `0%` generic stock `Video_Vu_An` is allowed. Every non-witness video slot in the first `150.0s` must be filled with authentic case clips (`COLD_OPEN_CASE_VIDEO`) or real case photos (`PUBLIC_CASE_IMAGE`).
   - Every extracted `.mp4` clip MUST have a physical duration of **`2.45s – 2.50s`** (`>= slot_duration`) so `capcut_draft_exporter.py` never loops a short clip via `ffmpeg -stream_loop` (`*_loop_5s.mp4`).
   - Extract `>= N` unique clips matching 100% of `COLD_OPEN_CASE_VIDEO` slots in `*_v2_overlay_manifest.json` (`22–33` clips/episode, `max_uses = 1`). Never wrap around slot assignments with modulo (`index % 18`).
2. **Two Sanctioned Extraction Zones (Zero Title Card / Intro Theme Leak)**:
   - **Zone A — Pre-Title Prologue (`7.0s <= raw_end_sec <= 24.5s`)**: Clean case shots before the episode title card (`<= 24.5s` on Season 14 HD).
   - **Zone B — Clean Post-Logo Case B-Roll (`raw_start_sec >= intro_trim_sec`)**: Pure crime scene exteriors, police cruisers, forensic lab work, evidence close-ups, or silent dramatic re-enactments from after the opening logo (`>= 43.6s` on S14E02, `>= 42.776s` on S14E03, `>= 44.2s` on S14E01).
   - **Strictly Forbidden Zone (`24.5s < t < intro_trim_sec`)**: Never extract any clip from the episode title card or *Forensic Files* opening theme sequence.
3. **6-Layer Visual Sanitization, Single-Shot & Deduplication Gate**:
   - **Gate 1 — 4-Tier Active Speaker Veto ([`ActiveSpeakerDetectorAdapter`](file:///d:/True_Crime_Documentary_Full_Package/Forensic_Files_iOS27_App/core/adapters/active_speaker_adapter.py))**: Reject any clip where `is_active_speaker == True` (`face_area_ratio > 0.035`, mouth optical flow, or MAR variance). Zero talking-head witness or narrator shots may leak onto Track V2 (`Tầng 2`).
   - **Gate 2 — Zero Subtitles, Lower-Third Banners & Center 911 Quote Banners**: Reject any window with burned-in yellow subtitles/lower-thirds (`y = 0.78 .. 0.94`) or center-screen horizontal 911 quote banners (`y = 0.35 .. 0.68`, `_has_quote_banner_or_text`: center vertical stroke gradient `strip_gx > 34.0`, wing horizontal border `top_edge > 55.0`, ratio `> 3.6`).
   - **Gate 3 — Neural/Adaptive Single-Shot & Zero 1990s Cross-Dissolve Gate ([`scene_boundary_detector.py`](file:///d:/True_Crime_Documentary_Full_Package/core/services/scene_boundary_detector.py))**: Every extracted clip MUST pass `verify_clip_is_clean_single_shot(mp4)` (`is_single_shot == True`: `0` hard cuts via `PySceneDetect` `AdaptiveDetector` + `ContentDetector`, `0` slow `0.35s..1.10s` archival broadcast dissolves via `ForensicDissolveSlopeV1` HSV/edge-turnover/ghost-blend detector, and `0` black-dips or flashbulb spikes via `ThresholdDetector`). Smooth Ken Burns zooms and camera pans pass with `0` false positives via template NCC motion registration.
   - **Gate 4 — Full-Bleed `1920x1080` (`16:9`) & 100% Original Brightness**: Crop `4:3` or pillarboxed frames to edge-to-edge `1920x1080` (`left_strip_mean >= 10.0`, `right_strip_mean >= 10.0`) with upper-focal priority (`y0 = 0.21`), encode at `29.97fps` / `30fps` H.264 (`h264_nvenc -preset p4`, `pix_fmt=yuv420p`), and keep `100%` original brightness.
   - **Gate 5 — Multi-Feature Visual Deduplication & Temporal Separation (`>= 24.0s–28.0s`)**: Enforce `dHash` (full + center crop), `HSV [16, 16]` histogram correlation (`< 0.88`), `8x8 RGB L1` patch distance, and `>= 24.0s–28.0s` raw timestamp separation so repeated camera angles of the same room/house/object are never selected twice.
   - **Gate 6 — Canonical Manifest & Dual-Location Sync**: Write `cold_open_clips_v4_full16x9_manifest.json`, update `ho_so_tai_lieu/*_v2_overlay_manifest.json`, and sync to both `CapCut_Drafts/` and `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\` (CapCut workflows only; `0%` CapCut mutation on Remotion V6 builds).

---

## 2. One-Command CLI Workflow (`scripts/extract_and_audit_cold_open.py`)

Always run with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Audit Existing `cold_open/` Clips & Render Midpoint Visual Grid
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-cold-open-extractor\scripts\extract_and_audit_cold_open.py --episode S14E01 --audit --contact-grid
```
- Verifies all `.mp4` clips in `episodes/<EPISODE_ID>/cold_open/` and `cold_open_clips_v4_full16x9_manifest.json`.
- Checks safe timestamp zones (`raw_end <= 24.5` or `raw_start >= intro_trim`), `1920x1080` geometry, pillarbox strips, and `ActiveSpeakerDetectorAdapter`.
- Renders `episodes/<EPISODE_ID>/thanh_pham_kiem_dinh/_<ep>_cold_open_audit_grid.jpg`. **Always inspect this grid with `read_file`** to confirm zero talking heads and zero burned-in subtitles.

### Step 2: Scan Episode Video for New Clean Candidate Case Windows
If an episode needs more clean clips to reach `18–30` clips:
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-cold-open-extractor\scripts\extract_and_audit_cold_open.py --episode S14E01 --scan-candidates --intro-trim 44.2
```
- Scans Zone A (`7.0s..24.5s`) and Zone B (`>= intro_trim`), filters out active speakers and lower-third banners, and outputs `_<ep>_cold_open_candidates_grid.jpg` + JSON candidate windows.
