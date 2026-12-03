---
description: CapCut V4 & Remotion V5/V6.2 4-layer (Tầng 1..4) timeline architecture, S14E05 + S13E01 Winning Formula retention rules, conditional DAR V1 framing, 3-stage visual pacing, V6.2 OCR highlights/maps/PCM_24 waveforms, and alternating ~2.0%/s photo zoom.
trigger: model_decision
globs: "**/CapCut_Drafts/**|**/Remotion_Studio/**|**/Forensic_Files_iOS27_App/core/**|**/scripts/*capcut*|**/scripts/*remotion*"
---

# CapCut V4 Timeline Architecture & Visual Pacing Invariants

Always enforce these production invariants when modifying the pipeline, timeline engine, or CapCut exporter in `Forensic_Files_iOS27_App/`:

## 1. Conditional DAR Track V1 Framing (`4:3` Zoom vs `16:9` Native Original) & Coupled Audio
- Trim Track V1 directly after the *Forensic Files* broadcast intro logo and before end credits (`52.60s..1266.08s` for `S11E27`; `36.00s..1234.00s` for `S14E02`).
- Inspect the source video Display Aspect Ratio (DAR) and pillarbox bars via `core/adapters/dar_framing_adapter.py` (`resolve_conditional_v1_framing`) before setting Track V1 transform coordinates inside the `1920x1080` (`16:9`) canvas:
  - **`4:3` SD Source (`DAR < 1.55`, e.g. `S11E27` `480x360`) or `16:9` with hardcoded black pillarbox bars**:
    - `scale_x = 1.3347458`, `scale_y = 1.3347458` (`Scale: 133%`, `Uniform scale: ON`)
    - `transform_x = 0.0`, `transform_y = -0.0960452` (`Position: X = 0, Y = -122`), `rotation = 0.0`, `alpha = 1.0`
    - Fills the `16:9` frame edge-to-edge and pulls the image down so the interviewee's name sits flush against the bottom border while cropping out the secondary subtitle line below.
  - **`16:9` Native HD Source (`DAR >= 1.55` without pillarbox, e.g. `S14E02` `1280x720`)**:
    - Keep **100% original native framing**: `scale_x = 1.0`, `scale_y = 1.0` (`Scale: 100%`), `transform_x = 0.0`, `transform_y = 0.0` (`Position: X = 0, Y = 0`), `rotation = 0.0`, `alpha = 1.0`. Never zoom `16:9` sources (prevents witness forehead clipping).
- Keep native broadcast audio 100% coupled inside Track V1 (`volume = 1.0`, `0` separate audio tracks).

## 2. 100% Original Brightness & 4-Layer Provenance-Separated Track Architecture (`Tầng 1..4`)
- Preserve **100% original brightness and color** (`alpha = 1.0`) across all tracks and assets.
- Do not apply darkening LUTs, Sleep Mode dimming, black pillarbox sidebars, rectangle feather masks, or vignette overlays.
- Emit **4 video tracks (`Tầng 1..4`)** and **0 audio tracks** so anyone inspecting the CapCut draft immediately sees the exact provenance of every visual segment:
  - **Tầng 1 (`Track V1`, `relative_index=0`)**: Video gốc đã cắt intro và outro (`intro_trim_sec .. target_duration_sec`), kèm âm thanh gốc (`volume = 1.0`).
  - **Tầng 2 (`Track V2`, `relative_index=1`)**: Footage/ảnh thật cắt từ chính video gốc trám lên 2 phút 30 giây đầu (`COLD_OPEN_CASE_VIDEO`, `[0.0s .. 150.0s]`).
  - **Tầng 3 (`Track V3`, `relative_index=2`)**: Footage/ảnh thật 100% của vụ án (`PUBLIC_CASE_IMAGE` / `DOSSIER_FRAME` thu thập bên ngoài, gắn Zoom In/Out keyframe `~2.0%/s` xuyên suốt từ `00:00` đến hết video).
  - **Tầng 4 (`Track V4`, `relative_index=3`)**: Footage/ảnh tương tự minh họa ngữ nghĩa (`BROLL_VIDEO` / `BROLL_IMAGE` từ kho `Video_Vu_An`, xuất hiện từ `02:30` đến hết video).
- Crop and scale all `4:3` / `3:4` real case photos and case video clips on overlay tracks (`Tầng 2..4`) to full-bleed `1920x1080` (`16:9`) with upper-focal priority (`y0 = 0.21 * (h - new_h)`).

## 3. Three-Stage Timeline Structure (`[00:00–00:20]` → `[00:20–02:30]` → `[02:30–End]`)
- **Stage 1 (`00:00 – 00:20` / `0.0s – 20.0s`, Beat-Synced Hook)**:
  - Cut on opening audio beats (`2.0s – 2.8s` per cut).
  - Attach native CapCut transitions (`叠化` Dissolve, `亮点模糊` Blur Dissolve, `闪黑` Dip to Black `0.35s`, and `渐显` Fade In `0.30s` after witness cuts) **ONLY inside `[0.0s, 20.0s]`**. Attach `0` transitions after `20.0s`.
  - Use 100% authentic case footage (`COLD_OPEN_CASE_VIDEO`) and real case photos (`PUBLIC_CASE_IMAGE`), keeping short `2.0s – 4.0s` witness interview clips intact on Track V1.
- **Stage 2 (`00:20 – 02:30` / `20.0s – 150.0s`, 100% Real-Case Opening)**:
  - Use **100% real-case visuals** (`COLD_OPEN_CASE_VIDEO` + `PUBLIC_CASE_IMAGE` + short `2.0s – 4.0s` witness interviews + `2.2s – 3.0s` `ORIGINAL_CASE_REVEAL` windows). Use `0%` generic stock `Video_Vu_An` before `150.0s`.
- **Stage 3 (`02:30 – End` / `150.0s – End`, Body)**:
  - **Ground-Truth Active Witness Scanner (0% Blind Mathematical Grid)**: Never generate witness cutaway windows using a mathematical formula (`67.0s + i * 41.5s`) or text-only heuristics. Every Stage 3 witness window (`2.0s – 4.0s`, separated by `>= 2.2s`) MUST be scanned from the actual broadcast video frames at `raw_source_t = timeline_t + intro_trim_sec` via `AudioScriptService.scan_ground_truth_witness_intervals` and verified by `ActiveSpeakerDetectorAdapter` (`total_witness_cuts >= 15`).
  - **Coupled Timeline Interlock (100% Open on Witness / 100% Covered Outside Witness)**:
    1. Inside every verified `witness_index.json` window, overlay tracks (`Tầng 2..4`) MUST have `0` segments so `Tầng 1` (coupled broadcast witness interview) is 100% unobstructed.
    2. Outside verified `witness_index.json` windows in `[150.0s .. End]`, overlay tracks (`Tầng 2..4`) MUST cover 100% of the timeline (`0` uncovered gaps `> 0.08s`, `non_witness_leak_violations == 0`, `unsynced_faces == 0`). Never allow unverified `WITNESS_CUTAWAY` or `ORIGINAL_CASE_REVEAL` gaps after `150.0s`.
  - **Act 3 Sustained Holding (`>= 750.0s`)**: Hold every B-roll/photo sub-chunk for **`>= 3.8s`** (`~4.4s` average) in Act 3 (`core/adapters/librosa_beat_adapter.py`) to avoid rapid cutting fatigue during forensic wrap-up and verdict scenes.

## 5. Alternating Photo Zoom (`~2.0%/s`) & CapCut Registration Hygiene
- Attach alternating **Zoom In** (`1.00 -> 1.08..1.12`) and **Zoom Out** (`1.08..1.12 -> 1.00`) keyframes (`KFTypeScaleX` + `KFTypeScaleY`, `~2.0%/sec`) to every `PUBLIC_CASE_IMAGE` segment on Track V2. Video segments carry `0` zoom keyframes.
- Always build drafts via `pyCapCut` (`core/pycapcut_draft_builder.py`) upgraded to CapCut PC `v140.0.0` (`new_version: "140.0.0"`, `version: 360000`), write all 4 project files (`draft_content.json`, `draft_info.json`, `Timelines/project.json`, `draft_meta_info.json`), prune obsolete/test drafts (including `*_Updated` and `*_120s`) from `root_meta_info.json`, and verify with `tests/test_7_defects_remediation_suite.py`, `scripts/verify_ep1_deliverable.py`, and `scripts/verify_s14e02_deliverable.py`.

## 6. Remotion V5 Winning Formula & 7-Weakness Prevention Guardrails
- **Hook-to-Crime-Scene Immediate Splice (0% Boring Act 1 Lecture)**: After the `15s–20s` Teaser Hook, cut out generic introductory background lectures and splice directly into the crime scene / 911 discovery using an `80ms` zero-crossing cosine crossfade (`boundary_step < 0.005`).
- **Dual-Layer Witness Cutaway Guarantee & Transparent Stage 1 Crossfades**:
  - Keep overlay container `backgroundColor: "transparent"` in `Remotion_Studio/src/ForensicDocumentaryComposition.tsx` so Stage 1 (`0.0s–20.0s`) `transitionFrames` crossfade cleanly over Track V1 without dipping to black. Set `transitionFrames = 0` for all slots with `startSec >= 20.0`.
  - Resolve Track V1 source videos to `Forensic_Files_iOS27_App/downloads/`, forbid `np.zeros` black-frame fallbacks (use fail-fast `RuntimeError`), and extract explicit `witness_cutaway_01..03.mp4` overlays for early witness windows (`2.0s–4.0s`) to guarantee `0` black frames on `FFmpeg blackdetect`.
- **Timestamp-Modulo B-Roll Sampling & 100% No-Actor Storyblocks B-Roll**:
  - Sample B-roll video frames using `src_time_sec = out_time_sec % src_dur_sec` (never sequential `cap.read()`) to prevent 25% speed-up on `23.976/25 fps` clips.
  - Ban fake actor/office stock clips (`cleaning-computer-keyboard`, `detectives-team-reviews-documents`, `police-detective-throws-file`). Harvest cinematic no-actor macro/atmospheric B-roll via `scripts/storyblocks_cli_helper.py` and place Storyblocks B-roll strictly at `startSec >= 150.0s`.
- **Forensic Explanatory HUD Overlays (`Tầng 4`) & Folder Biometric Hygiene**:
  - Render 10–14 React/CSS vector `textLayers` (`1` `chapter-title`, `7–9` `forensic-lower-third`, and `3–4` multi-line `forensic-hud` cards at `zIndex: 50–55` in `Remotion_Studio/src/ForensicDocumentaryComposition.tsx`) so Gate 1 reports `synthetic_cards_detected == 0`.
  - Store archival newspaper headlines and exterior/memorial photos without human faces in `boi_canh/` (never in `nan_nhan/` or `hung_thu/`, which require >= 1 YuNet-verified human face per file).
- **S14E05 Audience-Approved Remotion V5 Winning Formula (`.agents/skills/forensic-remotion-v5-winning-formula/SKILL.md`)**:
  - **Motion-Dominant Pacing & Zero Photo Repeats**: Maintain `>= 55%` motion video runtime (`COLD_OPEN_CASE_VIDEO` + `CASE_MOTION` (`DOSSIER_FRAME` video) + `BROLL_VIDEO` + live `Track V1` witnesses), `0` duplicate photos (`max_photo_uses == 1` across `>= 95` unique photos), and `0` runs of `>= 3` consecutive still images (`consecutive_image_runs_ge_3 == 0`). Keep Stage-3 slot targets around `5.48s–5.60s` (`~224` overlays) and `5.20s` in the final minute (`>= 1120s`).
  - **100% Single-Shot Video Clips & Safe Trim Clamping**: Every `COLD_OPEN_CASE_VIDEO` (`>= 2.85s`) and `CASE_MOTION` (`>= 4.40s`) clip MUST be verified single-shot (`0` internal scene cuts where `mean_diff > 35.0` & `hist_corr < 0.75`). Clamp Storyblocks second-use `trimBeforeSec` strictly via `min(max(0.0, clip_dur - slot_dur - 0.08), max(2.8, clip_dur * 0.50))` so `trimBeforeSec + slot_dur <= clip_dur` (`0` `<OffthreadVideo>` end-of-clip freezes).
  - **One-Way Fade-In Stage-1 Transitions, Balanced Witness Density & Drought Cap (`<= 95s`)**: In `OverlayClipItem`, fade IN only (`[0, transitionFrames] -> [0, 1]`) over `0.15s` (`transitionFrames = 4`) while the outgoing clip stays at `opacity = 1.0` (`0%` Track V1 3-way ghost bleed). Open **`2–4` Stage-2 (`20–150s`) + `22–30` Stage-3 (`>= 150s`, floor `>= 18`)** witness talking-head windows (`[2.00s, 3.96s]`, `max_witness_drought_sec <= 95.0s` from `prev_gap_end -> next_gap_start`, `>= 45%` ground-truth witness recall; legacy frozen `S14E05` baseline `1 + 16`), snapping cuts to `round(f / 30.0, 3)` at inter-word boundaries (`we_i <= cut <= ws_{i+1}`, `0` mid-word splits `ws + 0.025 < cut < we - 0.025`) and verifying `START | MID | END` frames with YuNet (`0` pillarbox sidebars).
  - **Document-Safe Framing & Period-Accurate (1990s–2000s) B-Roll**: Keep `>= 300px` left/right safety margin on quote/document stills (`1.45–1.55%/s` zoom, `±18px` lateral pan on `boi_canh/`, `"center 28%"` focal origin on portraits). Ban anachronistic 2020s tech stock (modern OLED smartphones, luxury hotel RFID keycards, modern MacBooks).
  - **Sinusoidal Ken Burns, Neutral 35mm PNG Grain & Single-Zoom 4:3 SD Framing**: Interpolate photo zoom and 2-axis pan (`panX`/`panY`) with `Easing.inOut(Easing.sin)` and render brightness-neutral cached `256x256` symmetric PNG film grain (`mixBlendMode: "overlay"`, `filmGrainIntensity = 0.024`, `0` animated SVG `<feTurbulence>`, preserving `100%` original brightness `opacity = 1.0`). On `Track V1` `<OffthreadVideo>`, use `objectFit: (mainTrack.scale ?? 1.0) > 1.05 ? "contain" : "cover"` so `4:3` SD episodes (`scale = 1.3347458`) apply an exact `1.335x` single zoom instead of `1.78x` double zoom.
  - **Mandatory `<5s` Zero-GPU Pre-Render Draft Gate (`S13E01 + S05E01` V6.5 Gold Standard), Zero Visual Episode-ID Leaks & Dynamic OSM Case Maps**: Never store media hardlinks in `Remotion_Studio/public/media/`; stream canonical `media/episodes/<EP>/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav` & `TrackV1_Synced.mp4` via `api_server.mjs` (`:3123`) alongside dynamic `registered_timelines.json` + `getStaticFiles()` discovery in `Remotion_Studio/src/Root.tsx` (`:3000`). Model every V6.5 episode on **`S13E01_PreRender_Draft_Player.html` & `S05E01_PreRender_Draft_Player.html`** (`0%` on-screen `SxxExx`/brand/broadcast-title or cross-episode `ZULLO SHOWROOM` leaks via `zero_onscreen_episode_id_and_title_leak` + `RapidOCR` broadcast title-card frame veto, `0.0px` TSX↔HTML5 optical parity, single-plane `!hasDocHighlights` + `isolation: "isolate"` rotated-quad `RapidOCR` `documentHighlights` with `0%` YuNet portraits, dynamic OpenStreetMap Nominatim/Overpass vector `crime-scene-map` via `osm_case_map_builder.py` enforcing `dynamic_case_map_geometry_ok`, post-WAV-synced 48-bin `soundfile` `PCM_24` `forensic-waveform`, `zIndex: 1200..1218` HUDs with `0` `#W` overlaps, and 1-click right-sidebar Jump Panel). Validate `<ep>.json` via `validate_timeline_json()`, generate and inspect the `<5s` Zero-GPU Pre-Render Draft (`build-prerender-draft` -> `<EP>_PreRender_Draft_Player.html` + 2 `.jpg` proof sheets + `prerender_draft_manifest.json`), and strictly require `--approve-draft <approval_token>` in `scripts/render_remotion_episode.py` before full-episode GPU NVENC rendering (`timescale=15360`, `validate_stream_parity()`).
