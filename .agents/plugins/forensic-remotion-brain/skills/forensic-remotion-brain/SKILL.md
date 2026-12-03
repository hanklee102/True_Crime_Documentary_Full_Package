---
name: forensic-remotion-brain
description: >-
  Master AI Showrunner & Remotion V6.5 Closed-Loop Brain skill for producing,
  upgrading (upgrade-v6), auditing, and batch-drafting all 402 Forensic Files
  episodes (S01–S14, 4:3 SD or 16:9 HD, local or undownloaded) using the S13E01
  + S05E01 Gold-Standard Pre-Render Draft Formula (scripts/forensic_brain_cli.py
  & forensic-remotion-brain-mcp). Closed-loop Stage 0A auto-downloads missing
  broadcast MP4s (aria2c 8x HTTP Range across 397/402 EpisodeCatalog + yt-dlp
  fallback), trafilatura enriches whitelisted & anonymous_collective archival
  dossiers/portraits, PySceneDetect + RapidOCR title-card veto enforces
  single-shot hygiene, Stage 4 auto-tops-up weak Tầng 4 B-roll via live
  Storyblocks MCP + imagehash + OpenCLIP ViT-B-32 & Google SigLIP GPU indexing,
  and Stages 5–8 compile 2.5D Parallax + 0.0px RapidOCR Document Highlights +
  Dynamic OpenStreetMap Vector Case Maps + 48-Bin PCM_24 Waveforms + 0% Visual
  Episode-ID/Title Anonymity -> 18+ Audience + 8/8 Adversarial + 10/10 V6 Gates
  -> Interactive Pre-Render Draft (0 blind MP4 renders).
---

# Forensic Remotion V6.5 Closed-Loop Brain (`forensic-remotion-brain`)

Use this master skill whenever the user asks to **produce a new episode**, **upgrade an existing episode (`S13E02+`, `S14E01+`, `S01..S12`) to Remotion V6**, **audit an episode**, or **build batch Pre-Render Interactive Drafts** across *Forensic Files*.

Instead of manually stitching together 12+ separate scripts, run **`d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py`** (or call the 11 `forensic-remotion-brain-mcp` tools: `brain_episode_status`, `brain_audit_episode`, `brain_produce_episode`, `brain_upgrade_episode_v6`, `brain_batch_draft`, `brain_acquire_media`, `brain_batch_warehouse`, `brain_render_approved`, `brain_batch_render_approved`, `brain_assemble_marathon`, `brain_publish_check`).

---

## 1. Non-Negotiable Production & Safety Invariants

1. **Zero CapCut Mutation**:
   - `forensic_brain_cli.py` snapshots `CapCut_Drafts/` and `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\` before and after execution and asserts **0 byte/mtime modifications**. Never overwrite `Timelines/project.json`.
2. **Mandatory `<5s` Pre-Render Draft Gate (`0` Unapproved NVENC Renders)**:
   - `produce`, `upgrade-existing`, and `batch-draft` **always stop at Stage 8** (`<EP>_PreRender_Draft_Player.html`, `<EP>_PreRender_Witness_Cutaway_Proof.jpg`, `<EP>_PreRender_3Stage_Storyboard_Proof.jpg`, and `prerender_draft_manifest.json` containing the 16-char SHA-256 `approval_token`).
   - Always inspect the generated `.jpg` proof sheets via `read_file` and present `<EP>_PreRender_Draft_Player.html` + `http://localhost:3000/ForensicFiles-<EP>` to the user.
   - Only run `render-approved --episode <EP> --approve-draft <TOKEN>` **after** explicit user approval.
3. **Cross-Era Generalization (`S01..S14`, Seen & Unseen)**:
   - **`4:3` SD (`S01..S12`, `DAR < 1.55`)**: `scale = 1.3347458`, `transY = -0.0960452`, `objectFit = "contain"` (exact `1.335x` single zoom, `0%` `1.78x` double-zoom clipping).
   - **`16:9` Native HD (`S14`, `DAR >= 1.55` without pillarbox)**: `scale = 1.0`, `transX = 0.0`, `transY = 0.0`, `objectFit = "cover"`.
   - **`29.97fps` NTSC -> `30/1` CFR**: Automatically conforms `Forensic_Files_<EP>_TrackV1_Synced.mp4` (`timescale=15360`) and `100%` of overlay `.mp4/.mov` clips to browser-native `H.264 yuv420p`.
4. **Hardware Priority & Zero Desktop Lag (`AGENTS.md` Rule #7 & #9)**:
   - Runs under `d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8` with `BELOW_NORMAL_PRIORITY_CLASS` (`0x00004000`), `torch.set_num_threads(2)`, `cv2.setNumThreads(2)`, CUDA `float16` (`Faster-Whisper large-v3-turbo`, `OpenCLIP ViT-B-32`, `GroundingDINO`, `SAM2`, `Depth-Anything-V2-Small-hf`, `wav2vec2` + `superb-er`), and DirectML (`RapidOCR(det_use_dml=True, cls_use_dml=True, rec_use_dml=True)`). Zero degraded fallback models.

---

## 2. The V6 AI Showrunner Stack (Stages 1 -> 8)

`scripts/forensic_brain_cli.py` orchestrates an 8-stage pre-render DAG (+ opt-in Stage 9 render):

1. **Stage 1 — Legal Dossier & Negative Veto Profile (`dossier`)**:
   - Scaffolds the canonical 9+2 episode folders under `episodes/<EP>/` (`EpisodePathResolver.ensure_episode_structure`) and builds/audits `ho_so_tai_lieu/case_dossier.json` (`+ .sha256`, `>= 5` `chronological_milestones`, `negative_veto_profile`, `0%` generic placeholders).
2. **Stage 2 — Biometric Portraits, Real Case Photos & Competitor Packaging (`photos_packaging`)**:
   - Verifies `nan_nhan/` (`>= 2` YuNet faces), `hung_thu/` (`>= 2` YuNet faces), `boi_canh/` (`>= 6`), `chung_cu_phap_y/` (`>= 8` across the 6 forensic disciplines), `nhan_chung_dieu_tra/` (`>= 6`), strips bottom-right Gemini `✦` watermarks, enforces `0` synthetic PIL cards & `max_photo_uses == 1`, and ensures `youtube_packaging.json` + `1280x720` 3-badge thumbnail.
3. **Stage 3 — `30/1` CFR `TrackV1_Synced.mp4` & Single-Shot Case Video Scan (`v1_single_shots`)**:
   - Verifies `cold_open/` (`>= 2.85s` single-shot) + `case_motion_broll/` (`>= 4.40s` single-shot, `0` internal scene cuts where `mean_diff > 35.0` & `hist_corr < 0.75`, combined `>= 18` clips) and conforms `100%` of overlay clips to browser `H.264 yuv420p` (`conform_broll_browser_h264.py`).
4. **Stage 4 — V6 Computer Vision, 2.5D Depth Mattes & Chromatic Continuity (`v6_vision_depth`)**:
   - **`Depth-Anything-V2-Small-hf` (`core/services/depth_parallax_grounder.py`)**: Generates cached `960x540` lossless RGBA depth PNGs (`episodes/<EP>/ho_so_tai_lieu/depth_maps/<stem>_depth.png`) with 3-class optical geometry:
     - *3D Crime Scenes & Exhibits*: Fuses `Depth-Anything-V2` + `SAM2` foreground masks (`parallaxIntensity = 0.34..0.42`, `enableMicroDof = true`, `reticlePlane` locked to `"foreground"` or `"background"` for `0.0px` reticle slip).
     - *Human Portraits (`nan_nhan/`, `hung_thu/`)*: Uniform YuNet head+torso planar foreground (`parallaxIntensity = 0.24`, `enableMicroDof = false`, `0` callouts, `0%` facial nose/eye distortion).
     - *Flat Documents, Ledgers & Signs*: Auto-damps `parallaxIntensity = 0.06`, `enableMicroDof = false` so printed text stays razor-sharp.
   - **Zero-Repeat `OpenCLIP` (`v1.1`) + Top-6 NLE Alternatives (`core/services/openclip_visual_matcher.py`)**: Enforces **`max_uses == 1` (`0` intra-episode `Tầng 4` stock repeats)** across the 730-video index, vetoes pitch-black clips (`mean_luma < 20`), boosts kinetic motion (`motion_flow_px_s >= 1.2`) adjacent to `Tầng 3` stills, and writes `ho_so_tai_lieu/openclip_slot_alternatives.json` (Top-6 `H.264 yuv420p` candidates per `Tầng 4` slot).
   - **Gate-Safe Chromatic Continuity (`core/services/chromatic_continuity_harmonizer.py`)**: Emits bounded per-slot `colorGrade: { contrast, saturate, sepia, hueRotateDeg }` anchored to `Track V1` broadcast witness colorimetry (`~5,200K`, `S ≈ 0.31`) while hard-locking **`brightness = 1.0` and `opacity = 1.0`** (`0` `sleep_graded`).
5. **Stage 5 — V6 Narrative Tension Pacing, `RapidOCR` Chyrons & Micro-Transitions (`v6_pacing_timeline`)**:
   - **Sentence/Clause-Snapped Variable Tension Pacer (`core/services/narrative_tension_pacer.py`)**: Emits `240`-bin `narrativeTensionCurve` (`[0..1]`), keeps `#W01..#Wnn` witness windows 100% locked (`wav2vec2` 10ms CTC + `superb/wav2vec2-base-superb-er` `emotionHold` up to `4.65s`), replaces robotic `linspace` holds with tension-accelerated cuts (`r(tension, slot_dur) <= -0.45`, Act 3 `>= 3.85s`), and snaps internal `Tầng 2/3/4` cuts to Whisper sentence/clause/word pauses (`1/30s` frame grid).
   - **Gate-3-Safe Motivated Micro-Transitions**: Keeps `transitionFrames = 0` for all `startSec > 20.0` (100% Gate-3 compliant) while populating `transitionPreset` (`"evidence-flashbulb"` 4f, `"crime-shutter"` 3f with base `opacity = 1.0`, and `"act-optical-dissolve"` 6f over `+0.20s` overlapping underlying clip -> `0%` `Track V1` ghost bleed).
   - **Kinetic HUDs & `RapidOCR` Witness Chyrons (`core/services/rapidocr_chyron_auditor.py`)**: Adds `act-chapter-stamp` (`Act I–IV`) + `evidence-chain-badge` typewriter HUDs, and scans bottom-`42%` witness frames via DirectML `RapidOCR` to emit `witness-chyron` (`ocrVerifiedClean: true`) **only** when `hasBakedChyron == false` and (`isFirstAppearance` or `secondsSinceLastIdentified >= 210s`) — `0%` double-stacked lower-thirds.
   - Validates `<ep>.json` against `Remotion_Studio/src/schema.ts` (`validate_timeline_json()`) and syncs `registered_timelines.json` (`0` `Remotion_Studio/public/media/` files).
6. **Stage 6 — V6 `UVR5` + 5-Cue Suno Sub-Bass Score Mastering (`v6_audio_master`)**:
   - Isolates clean dialogue via GPU `UVR5 Kim_Vocal_2.onnx`, mixes the 5-cue slow-noir Suno score with 4th-order `120 Hz` low-passed (`>48 dB/oct` above `140 Hz`, `0` pitched notes) Act-break risers + `54 Hz` damped `lub-dub` forensic breakthrough pulses (`constant_broadcast_bed_std_db <= 0.85 dB`), `-0.48s` witness pre-duck (`-3.8 dB`) + micro `J/L-cut` breath cushions, `-45 dB` commercial mutes, `-14.50 LUFS` linear EBU R128 (`TP <= -2.7 dBTP`, `|\Delta x| <= 0.175`), and losslessly muxes (`-c:v copy`, `timescale=15360`) into `Forensic_Files_<EP>_TrackV1_Synced.mp4`.
7. **Stage 7 — Dual Supreme Gatekeeper (`dual_gate_audit`)**:
   - Requires simultaneous `PASS` on **18+ Audience Screening Room Checks**, **8/8 Remotion Adversarial Gates** (`scripts/audit_episode_adversarial.py --episode <EP> --engine remotion`), and **10 V6 Showrunner Invariants**.
8. **Stage 8 — `<5s` Interactive CapCut-Style Pre-Render Draft (`prerender_draft` — Default Stop)**:
   - Emits `<EP>_PreRender_Draft_Player.html` (4-layer CapCut dock, `2,400`-bar Audio Waveform + overlaid **Narrative Tension Curve**, **1-Click Top-6 `OpenCLIP` B-Roll Picker** via `POST /api/timelines/:compositionId/swap-slot`, **Non-Destructive Override Studio (`overrides[]`)** via `POST/DELETE /api/timelines/:compositionId/overrides` with automatic `approval_token` refresh, `[` / `]` cut-boundary jump with `SEEK_INSIDE_FRAME = +0.001s` frame-boundary epsilon, `1/30s` drag-to-trim handles, 2.5D parallax & micro-transition preview), 2 `.jpg` proof sheets, and `prerender_draft_manifest.json` (`approval_token`).

---

## 2.1 Remotion V6.2 Gold-Standard Architecture (`S13E01` Benchmark — 5 Hardened Pillars)

1. **Composition, Motion Polish & Dual Reference Benchmarks (`S14E05` V5 + `S13E01` V6.2 Gold Standard)**:
   - **`S13E01` & `S05E01` (`<EP>_PreRender_Draft_Player.html`)** are the **Canonical V6.5 Gold-Standard Pre-Render Draft Benchmarks** (`10/10` V6, `8/8` Gates, `Audience PASS`); `S14E05` is upgraded to V6.5 (`_is_s14e05_locked_v5()` checks `v6_visual_hygiene_manifest.json` `version >= 2`, with its historical V5 baseline archived at `episodes/S14E05/ho_so_tai_lieu/_archive_v5_baseline/`).
   - **Zero-Re-render Frame Isolation**: `useCurrentFrame()` is strictly isolated inside `React.memo` leaf components (`FilmGrainLayer` shifting a cached `256x256` symmetric PNG grain tile with `0` animated `<feTurbulence>`, `OutroCurtainLayer`, and conditional `DebugHudLayer`).
   - **Media & Sequence Lock**: Keep `<OffthreadVideo>` across all video tracks (never swap to `@remotion/media` `<Video>` without empirical RTX 2060 verification), use `<Series.Sequence premountFor={15}>` (omitting `layout="none"` on overlays so `zIndex` stacks cleanly; keeping `layout="none"` on Track V1), perceptual exponential zoom `z0 * (z1 / z0)^ease`, `fitChyronText` + `useForensicFontsReady`, `4f` HUD line staggers, and SVG elbow leader callouts on `ForensicEvidenceReticle`.
   - **AGPL-3.0 Open-Source Firewall**: Zero `@remotion/Captioning`, `@remotion/lambda`, or commercial Cloud imports in workspace packages.
2. **WCAG 2.1 AA Chyron Legibility & Phrase-Anchor Timing Slack (`core/services/rapidocr_chyron_auditor.py` & `audience_screening_gate.py`)**:
   - Every enabled HUD/chyron pill enforces **WCAG 2.1 AA contrast (`>= 4.5:1`)** over worst-case bright `#FFFFFF` (`255,255,255`) documents (`backgroundColor: "rgba(8, 14, 26, 0.92)"`, rose badge `#FDA4AF`, slate subtext `#CBD5E1`) while strictly preserving **`brightness == 1.0` and `opacity == 1.0` (`0%` full-frame darkening scrims)**.
   - Enabled `witness-chyron` layers are verified against uncovered `Track V1` witness cutaways and Whisper transcript segments within **`[-0.20s, +1.80s]`** phrase-anchor slack (`chyron_wcag_contrast` & `chyron_phrase_anchor_slack` hard Audience Gates).
3. **FFmpeg Contract v2.0, Bidirectional `apad+atrim` Clamp, Direct CLI `sys.path` Safety & Marathon Signature**:
   - **Direct CLI Root Injection**: Every `scripts/*.py` CLI entrypoint (`forensic_brain_cli.py`, `compile_remotion_timeline.py`, `render_remotion_episode.py`) injects `PKG_ROOT` into `sys.path[0]` at module import time with zero silent `try/except: pass` swallowing around `audio_fingerprint`, `v1_fingerprint`, or Zod checks, and conforms browser videos *before* `verify_prerender_draft_gate`.
   - **`scripts/render_remotion_episode.py`**: Enforces zero `--crf` (preserving Windows RTX 2060 `h264_nvenc`), runs subprocesses under `BELOW_NORMAL_PRIORITY_CLASS`, clamps audio bidirectionally via `-af apad=whole_dur=...,atrim=0:...,asetpts=PTS-STARTPTS` (`-c:v copy -video_track_timescale 15360`, `|t_a - t_v| <= 0.033s`, `start_time == 0.0`), writes `SIZE:MTIME_NS` `output_identity_seal` (`schema_version: "2.0.0"`), and runs `<0.8s` `scan_rendered_mp4_content_sanity` (dropouts, frozen video, silent audio).
   - **`audit_episode_adversarial.py`**: Byte-identical across `scripts/` and `.agents/skills/forensic-adversarial-auditor/scripts/` via depth-agnostic `_discover_workspace_root()`, attaching `ffmpeg_contract_v2` and `v62_highlights` to `extended_8gate_audit_report.json`.
   - **`scripts/generate_2hour_marathon.py`**: Verifies full `probe_stream_signature` (`h264`, `yuv420p`, `1:1` SAR, `1920x1080`, `30/1` CFR, `timescale=15360`, `aac` `48kHz` stereo, `|t_a - t_v| <= 0.05s`) across all episode segments and bridge bumpers before `-f concat -c copy`.
4. **V6.2 Naked-Eye Forensic Visual Highlights, `0.0px` TSX↔HTML5 Optical Parity & `PCM_24` Live Hygiene (`core/services/forensic_visual_highlights_v62.py`)**:
   - **Active End-to-End Wiring + 1-Click Jump Navigator**: Wired across `produce`, `upgrade-existing`, `batch-draft`, and standalone `build_visual_ai_enhancements.py --apply-to-timeline`, and surfaced in `<EP>_PreRender_Draft_Player.html`'s right-hand **1-Click Visual Highlights Jump Panel (`✎ Hiệu Ứng Thị Giác V6.2`)** with exact `[MM:SS.xx]` timestamps so reviewers verify every highlight/map/waveform in 1 click.
   - **Single-Plane `0.0px` `documentHighlights` & TSX↔HTML5 Parity**: DirectML `RapidOCR` scans rotated text boxes on flat white/cream archival documents (`parallaxIntensity = 0.06`, `enableMicroDof = false`, `0%` `YuNet`/folder portraits). Both `ForensicDocumentaryComposition.tsx` and `prerender_draft_engine.py` gate dual-plane 2.5D off (`!hasDocHighlights`), isolate `slotColorFilter` (`isolation: "isolate"`) to `<Img>` so `mixBlendMode: "multiply"` yellow marker ink + `#F43F5E` underlines + white WCAG badges stay untinted, share 1:1 perceptual exponential Ken Burns + `focalOrigin` + `overscan` + `4:3 SD` `contain` `transY`-clamped kinematics, cap overlays `< 1100`, and elevate `TextOverlayItem` to `zIndex: 1200..1218`.
   - **Multi-Schema `S01..S14` Dynamic OpenStreetMap Vector `crime-scene-map`, `24-bit PCM_24` `forensic-waveform` & Live `:3123` Hygiene**: `core/services/osm_case_map_builder.py` (345+ offline city lookup + Nominatim/Overpass road/waterway vector geometry cached in `ho_so_tai_lieu/geospatial_map_cache.json` + SHA-256 coordinate-seeded 5-archetype fallback + Dijkstra road routing) populates bespoke `roadPaths`, `waterPaths`, `secondaryPaths`, `routePath`, `originXY`, `destXY`, and `perimeterRadius` (`v62-map-01-scene` perimeter vs `v62-map-02-route` corridor, `0` hardcoded `"ROCK RIVER"` or `S13E01` SVG paths on non-`S13E01` episodes, collision-free `0.0px` TSX↔HTML5 pill clamping); `soundfile.SoundFile` (Python) and Node RIFF `PCM_24` parser (`:3123`) extract/re-sync 48-bin real WAV RMS `waveformBins` post-`master-audio` and post-shift; `compute_merged_witness_gaps` 3-tier solver guarantees `0` `#W` overlaps; and `:3123` `swap-slot` / `updateOverlaySlot` auto-strips stale `documentHighlights`/`evidenceCallout`/`depthMapSrc`/`focalOrigin`/`colorGrade`.
5. **V6.4 4-Stage Closed-Loop Upstream Media Acquisition, Archival Enrichment, Dissolve Hygiene & `OpenCLIP + SigLIP` Reranking (`core/services/closed_loop_acquirer.py`, `archival_web_extractor.py`, `scene_boundary_detector.py`, `openclip_visual_matcher.py`)**:
   - **Auto-Fetch Missing Episode Source (Stage 0A)**: Whenever an episode (`S01..S14`, 402-episode `EpisodeCatalog`) is not yet in `Forensic_Files_iOS27_App/downloads/`, `ensure_raw_episode_downloaded` resolves `.venv\Scripts\aria2c.exe` (`-x 8 -s 8` HTTP `206` multi-connection download across `397/402` Internet Archive MP4s, MD5/SHA1 + `ffprobe >= 600s` check) with Tier-2 `yt-dlp` broadcast full-episode fallback (`1020..1860s` strict duration/title filter covering the `5` unhosted catalog episodes). `status` reports `"CATALOG_AUTO_DOWNLOADABLE"` (`<3ms`) plus `<25ms` `toolchain_capabilities` (`aria2c`, `yt_dlp`, `pyscenedetect`, `trafilatura`, `imagehash`, `siglip_index_ready`, `storyblocks_bridge_present`).
   - **Whitelisted Archival Web Enrichment (`archival_web_extractor.py`)**: `trafilatura` + `imagehash` deterministically extracts real case timelines, court citations, and verified `1920x1080` portraits from whitelisted public domains (`forensicfilesnow.com`, `justia.com`, `courtlistener.com`, `murderpedia.org`, `findagrave.com`, `thecinemaholic.com`, `wikipedia.org`, `wikimedia.org`) with `0%` CAPTCHA/bot-gate bypass and clean offline fallback.
   - **Single-Shot Scene & 1990s Cross-Dissolve Gate (`scene_boundary_detector.py`)**: Combines `PySceneDetect` (`AdaptiveDetector` + `ContentDetector` + `ThresholdDetector`) with a sliding-window HSV/edge gradual cross-dissolve slope detector (`0.35s..1.10s`) so 1990s `S01..S06` `4:3 SD` dissolves, hard cuts, and black flashes never leak into `cold_open/` or `case_motion_broll/`.
   - **Smart Storyblocks MCP Auto-Top-Up + `Google SigLIP` Precision Reranker (Stage 4)**: Inside `scripts/build_visual_ai_enhancements.py`, weak `Tầng 4` stock slots (`post_pos < 0.225` or `post_net < 0.175`) trigger `auto_topup_storyblocks_broll_for_episode`: masks true-crime idioms, strips dossier proper nouns, queries Storyblocks MCP, deduplicates via `SBV-*` + `imagehash` (`phash` + `dhash` Hamming `<= 6`) + `ProvenanceAuditor`, pre-ranks and blends `OpenCLIP ViT-B-32` + cached `Google SigLIP` (`siglip_broll_index.npz`, `<1.0s` warm reload) with polite RTX 2060 6GB `torch.cuda.empty_cache()` stage handoffs, conforms via `h264_nvenc -preset p4` (`1920x1080 30fps yuv420p -an +faststart`), and logs to `Video_Vu_An/storyblocks_auto_topup_ledger.json`.
6. **V6.5 Zero-Leak Visual Anonymity, Anonymous-Victim Normalization & `1990s 4:3 SD` Cross-Era Hardening (`S05E01` Verified)**:
   - **100% Visual Episode Anonymity (`zero_onscreen_episode_id_and_title_leak`)**: Scrubs and binary-vetoes any episode code (`S05E01`, `Season 5`, `Episode 1`), show brand (`Forensic Files`, `Medical Detectives`), broadcast episode title (`Badge of Deceit`), or `S13E01`-specific callouts (`ZULLO SHOWROOM`, `LOVES PARK PD`, `ROCK RIVER`) across all `textLayers`, `evidenceCallout.label`, `documentHighlights[*].label`, and HTML5 `#stageWrap`.
   - **`RapidOCR` Multi-Line Broadcast Title/Credit Frame Veto (`episode_v6_bootstrap.py`)**: Rejects any candidate still or motion clip containing `FORENSIC FILES`, `MEDICAL DETECTIVES`, `PRODUCED BY`, `MEDSTAR`, `FILMRISE`, `COURT TV`, `TRUTV`, `HLN`, or the episode's `broadcast_episode_title`.
   - **Anonymous/Collective Victim Dossiers & `S01..S06` SD Edge Cases**: Normalizes surviving/unnamed victim cases via `victim_display_mode: "anonymous_collective"` (`"Confidential Case Subjects"`, `"State v. <Perpetrator>"`, preserving city-level `jurisdiction` without polluting `person_tokens`), handles extended `S01..S06` theme-intro dip clusters (`<= 75s`), verifies Stage-2 silhouette survivors while vetoing paper composite sketches/newspaper photos from `#W`, and computes rotated-quad perpendicular `line_h` on tilted paper documents.
7. **V6.5 Turbo + Visually Lossless `High@L4.0` VBR `CQ 18` & Overnight Batch Orchestrator (`scripts/render_remotion_episode.py` & `batch-render-approved`)**:
   - **Visually Lossless `CQ 18` (`FORENSIC_NVENC_CQ18="1"`, default `--quality-mode cq18`)**: `remotion.config.ts` sets `jpegQuality(95)` and injects `h264_nvenc -preset p4 -tune hq -profile:v high -level:v 4.0 -rc vbr -cq 18 -b:v 0 -maxrate 15M -bufsize 30M -spatial-aq 1 -video_track_timescale 15360` (with explicit `--quality-mode abr` / `--video-bitrate` fallback).
   - **Zero-Loophole Safety Locks (`#A1..#A4`)**: Track V1 occlusion culling (`2`-frame pad, `disableV1Culling` override), 6GB RTX 2060 VRAM Guard (`--turbo` -> `concurrency=6, offthread=4`; clamps `>6` to `6` unless `--allow-high-concurrency`), `--rspack` `%TEMP%` pre-bundling (`~4.7s` vs `21s` Webpack), `C:` NVMe `%TEMP%\forensic_render_staging\` intermediate output (`>=4 GiB` `D:` guard, cross-drive `WinError 17`-safe moves, `try...finally` zero-leak cleanup), scoped `--muted` + `{"skipInternalAudio":true}` ONLY when `frames is None and mastered_audio.is_file()`, `5%` milestone log throttling, and `render_verification_report.json` v2.1 (`video_profile`, `video_level`, `quality_mode`, `effective_fps`, marathon `stream_parity`).
   - **Overnight `batch-render-approved` & Unified Fail-Fast NVENC Gate**: Validates ALL explicit `EP=16_hex_token` pairs in `<2s` BEFORE starting Episode #1 (failing fast in `<1s` on any bad/missing token), builds ONE shared `--rspack` bundle on `C:` NVMe, and renders strictly sequentially (`1` episode at a time) inside `CapCutAndMediaInvarianceGuard`. Both `render_remotion_episode.py` and `render-approved` fail-fast (exit != `0`) whenever `render_verification_report.json` reports `status != "PASS"`, preserve active `vocalIsolationSegments` when present, and block/delegate full-episode `remotion_render_video` calls through the same cryptographic approval gate.
8. **V6.5 Closed-Loop Knowledge, Runtime Guards & Stage 9B/10 Hardening (`tests/test_remotion_nvenc_wiring_invariants.py`)**:
   - **Zero Abandoned Adapters & Suno Auto-Invalidation**: `core/adapters/forensic_noun_disambiguator.py` is actively wired into `core/services/openclip_visual_matcher.py` (6 polysemous nouns veto + route cues), `core/adapters/speaker_classifier_adapter.py` drives 8-role witness classification in `core/services/episode_v6_bootstrap.py` (zero `idx_w % 3` modulo stubs), `Forensic_Files_iOS27_App/core/adapters/librosa_beat_adapter.py` snaps Stage-1 (`0..20s`) cuts to audio HPSS percussive beats, and `can_reuse_warm_v6_audio()` automatically invalidates cached fallback audio whenever `>= 4` bespoke `suno_music/*.wav` tracks arrive.
   - **GPU/Episode Mutex Lockfiles, Watchdog Timeouts & Atomic JSON**: `core/services/workflow_runtime_guards.py` provides cross-process atomic lockfiles (`gpu_nvenc_render.lock`, `episode_<EP>.lock`, `marathon_ledger.lock`) with live-PID stale-lock recovery, subprocess watchdog timeouts (`exit 124` + `terminate_process_tree`), and crash-safe `atomic_write_json` across timelines, progress files, reports, and the Paula Zahn ledger.
   - **Fail-Fast Stage 2/3, Post-Swap Depth Backfill, First-Pass Gavel Sync & Stage 9B/10 Gate**: `forensic_brain_cli.py` enforces fail-fast checks on Stage 2 & `stage3_single_shot_scan`, Step 4.97b backfills 2.5D depth on swapped stills, `master_episode_audio.py` scans gavel clips directly on Stage 6, `--remux-audio-only` refuses to overwrite active `vocalIsolationSegments`, `assemble-marathon` enforces ledger `.sha256` + Virgin Pool anti-repeat + `render_verification_report PASS` (blocking `TrackV1_Synced.mp4`) and syncs exact 2H chapters into `youtube_packaging.json`, and `publish-check` verifies end-to-end YouTube upload readiness (`0% "FULL EPISODE"`, `<= 98` UTF-16 units, 22 tags `<= 500` chars, 1280x720 thumbnail).

---

## 3. Single-Command CLI Cookbook (`scripts/forensic_brain_cli.py`)

Always invoke with the workspace `.venv` Python (`-X utf8`):

```powershell
# 1. Check readiness matrix across all S01..S14 episodes & downloads (<1s, 0% GPU)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  status --all

# 2. Produce any brand-new or existing episode end-to-end (Stages 1..8 -> stops at Pre-Render Draft!)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  produce --episode S05E02

# 3. Clean V6.5 refresh/upgrade for an already-harvested episode (strips stale layers/callouts, rebuilds dynamic OSM maps, 0% CapCut touch)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  upgrade-v6 --episode S05E01

# 4. Strict V6 Showrunner + 18-Check Audience + 8-Gate Adversarial Audit
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  audit --episode S13E01 --strict-v6

# 5. Sequential GPU-polite multi-episode Pre-Render Draft batch (0 full NVENC renders!)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  batch-draft --range S13E02..S13E05 --continue-on-error

# 5b. Full-season V6.5 warehouse upgrade stopping at Stage 8 (pass --skip-audio-remaster on visual remediation reruns after 48kHz WAV verification; audit pairwise-unique mapMeta SVG routes across the season before requesting Stage-9 approval)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  batch-warehouse --seasons 14 --exclude "S14E99,S99E09" --continue-on-error

# 6. ONLY AFTER EXPLICIT USER APPROVAL OF PRE-RENDER DRAFT: Standalone ~20m GPU NVENC Render (V6.5 Turbo + CQ 18)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  render-approved --episode S13E01 --approve-draft <16_char_approval_token> --turbo

# 7. Overnight Sequential Multi-Episode Render (<2s fail-fast approval gate + 1 shared Rspack bundle)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  batch-render-approved --approve-map S13E01=<tok1>,S13E02=<tok2> --turbo --skip-existing-verified

# 8. Stage 9B Zero-Reencode 2-Hour Marathon Assembly (Virgin Pool auto-allocation + 2H chapters sync)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  assemble-marathon --episodes S13E01,S13E02 --tails AUTO --dry-run --json

# 9. Stage 10 Zero-GPU Pre-Upload Readiness Gate (Standalone or --marathon)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py" `
  publish-check --episode S13E01 --json
```

---

## 4. Underlying Specialist Skill Delegation (For Surgical Stage Fixes Only)

When a specific stage reports a remediation ticket in `brain_pipeline_run_report.json` or `remediation_tickets.json`, consult the corresponding workspace skill in `d:\True_Crime_Documentary_Full_Package\.agents\skills\`:
- **Stage 0A & Upstream Toolchain Diagnostics (Episode Download, Archival Scrape, Dissolve Gate, Storyblocks + SigLIP)**: `forensic-closed-loop-acquirer` (`scripts/verify_upstream_toolchain.py --json`)
- **Stage 1–2 (Dossier & Photos)**: `forensic-case-dossier-builder`, `forensic-portrait-hunter`, `forensic-portrait-enhancer`, `forensic-case-photo-harvester`, `forensic-specialized-science-resolver`
- **Stage 3 (Cold Open & Audio/Script)**: `forensic-cold-open-extractor`, `forensic-audio-script-harmonizer`, `forensic-broll-footage-matcher`, `forensic-domain-visual-harmonizer`
- **Stage 4–6 (V6 Timeline, Suno & Live Studio NLE)**: `forensic-remotion-v5-winning-formula`, `remotion-editor`, `forensic-uvr5-music-copyright-cleaner`, `forensic-suno-music-generator`
- **Stage 7 (Supreme Gatekeeper)**: `forensic-adversarial-auditor`
