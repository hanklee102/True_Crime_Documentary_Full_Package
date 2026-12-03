---
name: forensic-remotion-v5-winning-formula
description: >-
  Build, remediate, render, and verify standalone ~20-minute Forensic Files
  episodes in Remotion V5/V6 using the S14E05 + S13E01 Audience-Approved Winning
  Formula (>=55% motion video, 0 duplicate photos, 0 consecutive >=3 still-image
  runs, 2.5D Depth-Anything-V2 parallax, 0 intra-episode stock B-roll repeats +
  Top-6 OpenCLIP picker, chromatic continuity at brightness=1.0, 240-bin
  narrative tension pacing & sentence-snapped cuts, Gate-3-safe motivated
  micro-transitions, RapidOCR-verified witness chyrons, 5-cue Suno DSP audio
  with <120Hz sub-bass Act swells & max_delta <= 0.175, and 8/8 Gates PASS).
  Use whenever producing a new episode or upgrading an existing episode via
  forensic_brain_cli.py or remotion_v5_winning_formula_cli.py.
---

# Forensic Remotion V5 / V6 Winning Formula Skill (`S14E05 + S13E01 Showrunner Standard`)

## Overview

Distills the empirically verified **Reference Benchmarks** — **`S13E01` (*"Frozen Assets"*, Permanently Frozen V6.2 Gold Standard)**, **`S05E01` (1990s `4:3` SD V6.5 Gold Standard)**, and **`S14E05` (*"A Squire's Riches"*, Upgraded V6.5 via `_is_s14e05_locked_v5()`, Legacy V5 archived at `_archive_v5_baseline/`)** — into a repeatable, end-to-end production protocol (`scripts/forensic_brain_cli.py` + `scripts/remotion_v5_winning_formula_cli.py`) for producing standalone ~20-minute *Forensic Files* episodes (`episodes/<EPISODE_ID>/video_xuat/Forensic_Files_<EPISODE_ID>_Remotion_NVENC.mp4`).

Every V6.2 episode produced with this skill must simultaneously pass:
1. **All 18+ Empirical Audience Screening Room Checks** (`AudienceScreeningGate`, including `chyron_wcag_contrast`, `chyron_phrase_anchor_slack`, and Gate 7 `v62_visual_highlights_hygiene`).
2. **All 8 Quantitative Adversarial Gates + 10/10 V6 Showrunner Invariants** (`scripts/forensic_brain_cli.py audit --episode <EP> --strict-v6`).
3. **100% Ocular Proof-Sheet & 1-Click V6.2 Draft Jump Verification** (`read_file` on `Witness_Cutaway_Proof.jpg` & `3Stage_Storyboard_Proof.jpg`, plus `<EP>_PreRender_Draft_Player.html` right-sidebar `✎ Hiệu Ứng Thị Giác V6.2` 1-click timestamps).

---

## Dependencies

Reuse these installed workspace skills rather than reimplementing their domain logic:
- **`forensic-case-dossier-builder`**: Builds schema-compliant `case_dossier.json` (+ `.sha256`) and `ActionLevelVetoEngine` profiles.
- **`forensic-case-photo-harvester`**, **`forensic-portrait-hunter`**, **`forensic-portrait-enhancer`**: Harvests and validates `90–100` unique `1920x1080` real case photos across the 5 photo folders (`nan_nhan/`, `hung_thu/`, `boi_canh/`, `chung_cu_phap_y/`, `nhan_chung_dieu_tra/`).
- **`forensic-cold-open-extractor`**: Governs safe Cold Open boundaries and 4-tier `ActiveSpeakerDetectorAdapter` veto.
- **`forensic-audio-script-harmonizer`**: Governs Faster-Whisper transcript alignment and speaker role classification.
- **`forensic-suno-music-generator`** & **`forensic-uvr5-music-copyright-cleaner`**: Governs GPU `UVR5 Kim_Vocal_2.onnx` vocal stem isolation and 4-Act/5-Cue Suno score generation.
- **`remotion-editor`**: Governs `Remotion_Studio` (`http://127.0.0.1:3123`) composition schema and rendering.
- **`forensic-adversarial-auditor`**: Supreme Gatekeeper enforcing the 8 Quantitative Production Gates.

---

## The 10 Quantitative Invariants of the S14E05 Winning Formula

1. **Motion-Dominant Pacing (`>= 55%` Motion Video + Live Witnesses, `0` Still-Image Walls)**:
   - Total visual runtime must be **`>= 55%` motion video** (`COLD_OPEN_CASE_VIDEO` + `CASE_MOTION` (`DOSSIER_FRAME` video) + `BROLL_VIDEO` + live `Track V1` witness windows) and **`<= 45%` static photos**.
   - Interleave motion clips after every `1–2` still photos so **`consecutive_image_runs_ge_3 == 0`** across the entire 20-minute film (`0` still-image walls `> 12s`).
2. **Zero Duplicate Case Photos (`max_photo_uses == 1`, `0` Sequential Block Repeats)**:
   - Harvest `>= 95` distinct `1920x1080` authentic case photos and enforce `PHOTO_USAGE[fn] < 1` (`0` duplicate photos, `0` sequential photo block repeats).
3. **100% Single-Shot Cold Open & Case Motion Extraction (`0` Internal Hard Cuts)**:
   - Scan `Forensic_Files_<EP>_TrackV1_Synced.mp4` for continuous single-shot intervals where adjacent frame `mean_diff <= 35.0` and `hist_corr >= 0.75`.
   - Extract `25–30` single-shot `COLD_OPEN_CASE_VIDEO` clips (`>= 2.85s`, `0` internal scene cuts) and `30–40` single-shot Stage-3 `CASE_MOTION` clips (`>= 4.40s`, `classification="DOSSIER_FRAME"` in `overlay_manifest.json`).
   - Visually inspect 100% of `START | MID | END` contact sheets via `read_file` to eliminate off-topic shots (e.g., marina sailboats, studio host leaks, or clipped quote banners).
4. **One-Way Fade-In Stage-1 Transitions (`0%` Track V1 3-Way Ghost Bleed)**:
   - In `Stage 1` (`0.0s–21.3s`), overlap adjacent overlays by `0.15s` (`transitionFrames = 4`) and fade **IN** only on the incoming upper clip while keeping the outgoing underlying clip at `opacity = 1.0`. Never simultaneously fade out the outgoing clip over `Track V1`. Set `transitionFrames = 0` for all slots with `startSec >= 20.5s`.
5. **Frame-Quantized, Word-Safe & Emotion-Aware Studio Witness Windows (`0` Syllable Splits, `max_witness_drought_sec <= 95s`)**:
   - Select **`2–4` Stage-2 (`20–150s`) + `22–30` Stage-3 (`>= 150s`)** uncovered `Track V1` witness talking-head windows (`[2.00s, 3.96s]` standard, or up to **`4.80s`** (`<= 4.85s` gate ceiling) when acoustic speech-emotion prosody flags `emotionHold: true`; `max_witness_drought_sec <= 95.0s` computed strictly from `prev_gap_end -> next_gap_start`, and `>= 45%` ground-truth witness recall; legacy frozen `S14E05` baseline `1` Stage-2 + `16` Stage-3).
   - Snap both `start_sec` and `end_sec` to exact `round(f / 30.0, 3)` frame boundaries at inter-word boundaries (`we_i <= cut <= ws_{i+1}` via Wav2Vec2 forced phoneme/word alignment + Faster-Whisper, allowing `0.00s` abutting words with `25ms` sub-frame tolerance while strictly forbidding mid-word splits `ws + 0.025 < cut < we - 0.025`, preferring punctuation/clause pauses), verified against YuNet (`face_detection_yunet_2023mar.onnx`) on `START | MID | END` frames (`0` pillarbox bars, `0` B-roll bleed frames).
6. **GroundingDINO + SAM2 Evidence Callouts, Focal-Aware Camera Zoom/Pan (`~1.50–1.95%/s`) & Document-Safe Framing**:
   - Re-extract any quote banner or courtroom/evidence text photo with `>= 300px` left/right safety margin so text is never clipped at frame edges.
   - Apply sinusoidal ease-in-out (`Easing.inOut(Easing.sin)`) alternating `zoom-in` / `zoom-out` (`zoomStart`/`zoomEnd` + overscan-safe `panXStart`/`panXEnd` & `panYStart`/`panYEnd` across all Ken Burns modes so camera pans never dead-clamp at frame `0` and never expose black borders), head-safe YuNet `focalOrigin` on portraits (`nan_nhan/`, `hung_thu/`), `GroundingDINO` + `SAM2` physical evidence callout reticles (`evidenceCallout: { cx, cy, w, h, label, confidence }` rendered inside the zooming `<Img>` container with **`100%` `brightness = 1.0` / `opacity = 1.0`** and `0%` full-frame scrim dimming, strictly excluded from portraits), and subtle brightness-neutral 35mm film grain (`filmGrainIntensity: 0.024`, `mixBlendMode: "overlay"`).
   - Score and filter `Tầng 4` stock B-roll via `OpenCLIP` (`ViT-B-32` 3-keyframe visual index in `assets/visual_index/openclip_broll_index.npz`) to eliminate anachronistic or visually mismatched clips while preserving `0` intra-episode repeats and `ActionLevelVetoEngine` vetoes.
   - For 4:3 SD broadcast episodes (`S01..S12`, `scale = 1.3347458`), `ForensicDocumentaryComposition.tsx` automatically switches `Track V1` `<OffthreadVideo>` to `objectFit: "contain"` so `scale(1.3347458)` produces an exact `1.335x` full-bleed single zoom (`0%` `1.78x` double-zoom forehead/chin clipping).
7. **Period-Accurate (1990s–2000s) No-Actor Storyblocks B-Roll, Idiom Guard & Safe Trim Clamping**:
   - Strictly ban anachronistic 2020s tech stock (modern OLED smartphones, luxury hotel RFID smartcards, modern MacBooks) and fake actor reenactments.
   - Mask figurative crime idioms (`"web of lies"`, `"smoking gun"`, `"in cold blood"`, `"shot in the dark"`) via `SpacyEntityChunkerAdapter` and keep `ActionLevelVetoEngine` active across **all** fallback B-roll tiers.
   - Pre-filter every Storyblocks clip with `ProvenanceAuditor.audit_clip_against_downloads(..., threshold=10)` (with adaptive low-key nocturnal `threshold=5` for `mean_lum < 32`), normalize oversized/4K clips to `1920x1080 30fps h264_nvenc`, and conform `100%` of `.mp4`/`.mov` B-roll & Case Motion clips (including HEVC `hev1`/`hvc1`, ProRes, or `yuv422p10le` downloads) to browser-native **`H.264 High/Main yuv420p` (`+faststart`)** via `scripts/conform_broll_browser_h264.py --episode <EP>` (served by `:3123` with `ETag`, `Cache-Control: no-cache`, `.mov -> video/mp4`, and `?cf=h264v1` cache-busting so Chromium `<video>` never renders black frames in `localhost:3000` or `<EP>_PreRender_Draft_Player.html`).
   - Clamp `trimBeforeSec` strictly via `max(0.0, phys_dur - req_dur - 0.033)` so `trimBeforeSec + slot_dur <= phys_dur` (`0` `<OffthreadVideo>` end-of-clip freezes).
8. **Zod-Validated Broadcast Vector TextLayers & Whisper-Anchored Forensic HUD Cards (`0` PIL Card Conflicts)**:
   - Populate `10–14` React/CSS vector `textLayers` in `Remotion_Studio/public/timelines/<ep>.json` strictly conforming to `TextLayerSchema` (`text`, `subtext`, `badge`, `lines`, `stylePreset`, `position`, `enabled: true`) and validated via `validate_timeline_json()` against `Remotion_Studio/src/schema.ts`.
   - Anchor dynamic dossier HUDs/lower-thirds (`case_name`, `jurisdiction`, `date_of_incident`, `victim`, `suspect`, `key_evidence`, `investigators`) to Faster-Whisper keyword mentions, shift outside witness reveal windows, and alternate `top-right` / `top-left` HUD placement (`synthetic_cards_detected == 0` in Gate 1).
9. **5-Cue Slow-Noir Suno DSP Mastering, Broadcast-True Scene Fader, Linear Loudnorm & Zero-Bridge De-Esser**:
   - Master `audio_mastered_isolated_vocals.wav` via `scripts/master_episode_audio.py --episode <EP> --mode suno_4act`:
     - **GPU Denoised UVR5 & Shared Stem Calibration**: Isolate dialogue with `MDXNetVocalIsolator.isolate_file(..., denoise=True)` and normalize both `vocals` and `orig_music` by a single shared scalar (`vad_p90 -> -19.50 dBFS`) so downstream gates are 100% invariant to raw broadcast loudness.
     - **5-Cue Verified Zero-Clip Low-Spike Pad Score (`68–76 BPM`, `0` Clips) & Auto-Trimmed Pause-Snapped Seams**: Use verified zero-clip pad cues (`LR_corr >= 0.60`, `0` clipped samples, fallback `assets/suno_audio_library/_canonical_slow_noir_5cue/`), auto-trim sparse cue intros/outros (`-3.5 dB` threshold), split Act 3 into `Act 3a (v1)` + `Act 3b (v2)`, and snap Act crossfades + dynamic `< 180 Hz` sub-bass swaps to Faster-Whisper speech pauses (`_snap_sample_to_speech_pause`).
     - **4-Pillar Broadcast-True Scene Fader (`std_db <= 0.85 dB`, `>92%` Energy `<800 Hz`, `0` Piano Shocks)**:
       1. *SFX Spectral Flatness + Tonality Crest + Sustain Veto*: Reject pitched piano/harp/synth bursts in `extract_and_restore_sfx` (`180–4000 Hz` flatness `< 0.18`, FFT crest `> 22 dB`, or decay sustain `> 0.45`) and cap `sfx_layer` (`<= -16 dBFS` under speech, `<= -22 dBFS` in pauses).
       2. *Vocal-Pocket Carve & Transient Tamer*: Carve `800–3500 Hz` (`-17 dB`) and roll off `> 2100 Hz` (`> 92%` bed energy `< 800 Hz`, `0` Band-4 pause swells), plus fast `15ms`-attack / `180ms`-release `800–3500 Hz` transient tamer (`0` spikes `> +4.5 dB`).
       3. *Slow Bidirectional Leveler + Flat Scene Fader*: Level cues with a slow `0.65 Hz` bidirectional macro leveler and hold a static `-14.0 dB` scene fader below active narrator RMS (`0.0 dB` pause pumping, `constant_broadcast_bed_std_db <= 0.85 dB`).
       4. *Broadcast Scene-Boundary Rides*: Step music bed down **`-3.8 dB` (`1.2s` cosine ramp)** across `witness_intervals`, and fade `cloned_bed` + `sfx_layer` **completely out to `-45.0 dB`** (`0.60s` pre-fade, **`3.20s` cosine fade-in** after `ce_s`) during `commercial_intervals` (`0%` murder score under commercials, `0` post-ad rebound crashes).
     - **Zero-Phase Dynamic De-Esser, Pure Linear EBU R128 (`LRA >= 4.5 LU`) & Word-Safe Fades**: Enforce `|\Delta x| <= 0.175` via zero-phase `> 5.5 kHz` dynamic de-essing (`0` straight-line sibilant bridges), cap `rescue_quiet_vocal_phrases` (`<= 1.32x`) without redundant VAD phrase boosting on full episodes so natural dialogue `LRA >= 4.5 LU`, pre-condition crest factor (`6ms` lookahead `-6.0 dBFS` ceiling) so FFmpeg Pass 2 executes strictly in **`normalization_type = "linear"`** (`-14.50 LUFS`, `TP <= -2.70 dBTP`, `0%` dynamic AGC pumping), keep `tailFadeFrames = 4` (`0.133s`) in `ForensicDocumentaryComposition.tsx`, start WAV outro fade at `last_word_end + 0.18s` (`final_100ms_rms < -75 dBFS`), and mux 24-bit PCM directly to AAC (`mux_mastered_wav_into_mp4`).
10. **Zero-GPU `<5s` CapCut-Style Pre-Render Interactive Draft ("Bản Nháp Trước Khi Render") & Hard Cryptographic Approval Gate**:
    - **Classic CapCut V4 4-Layer NLE Layout & Pre-Mastered Broadcast Audio Parity (`Remotion Studio :3000` + `<EP>_PreRender_Draft_Player.html`)**:
      - Enforce strict CapCut V4 provenance `trackIndex` (`2` = `[00:00–02:30]` Cold Open videos, `3` = `100%` still case photos, `4` = `[02:30–End]` B-Roll/motion videos) and pack every layer into a single horizontal `<Series>` track row (`Text / HUD` -> `Tầng 4` -> `Tầng 3` -> `Tầng 2` -> `Tầng 1` continuous bottom V1+coupled-audio bar; `0` staircase rows, `0` separate `Track A0` rows), with chronological Stage-1 `zIndex` so incoming `Tầng 2` Cold Open cuts fade IN cleanly above outgoing `Tầng 3` photos.
      - **100% Pre-Mastered Audio Before Draft Playback (`0%` Double-Playback)**: Both `http://localhost:3000/ForensicFiles-<EP>` (launched via `Open_Remotion_Studio.cmd <EP>`) and `<EP>_PreRender_Draft_Player.html` play the already-mastered `audio_mastered_isolated_vocals.wav` (`UVR5` isolated vocals + 5-cue Suno score, `-14.5 LUFS`). On `Tầng 1`, `<OffthreadVideo>` enforces `muted={Boolean(mainTrack.audioSrc)}` alongside `volume={0}` so `Track V1`'s embedded AAC track never double-plays against `<Audio src={mainTrack.audioSrc}>`; post-render `mux_mastered_wav_into_mp4()` performs a lossless `-c:v copy` mux of that exact 24-bit WAV into single-generation `320k` AAC (`timescale=15360`).
      - **Live Interactive NLE Trim, 2,400-Bar Audio Waveform & 1-Click Approval Controls**:
        - Drag IN/OUT edges (`ew-resize`, `1/30s` frame snap) on any `Tầng 2/3/4` clip or `Tầng 1` `#W` witness block directly in `<EP>_PreRender_Draft_Player.html` (`POST /api/timelines/ForensicFiles-<EP>/trim-edge`), writing immediately to `Remotion_Studio/public/timelines/<ep>.json` so `localhost:3000` hot-reloads in real time.
        - Inspect the `2,400`-bar `Audio Waveform` track beneath `Tầng 1` (`GET /api/timelines/ForensicFiles-<EP>/waveform?bins=2400`, cyan dialogue peaks, amber `-3.8 dB` witness ducking bands, rose `♥ EMO` `emotionHold` highlights) and click **`Làm Mới Token Sau Khi Kéo Sửa`** (`POST /api/draft/<EP>/rebuild`) or **`Duyệt & Copy Lệnh Render MP4`** to mint/copy the fresh SHA-256 `approval_token` CLI command. Inspect/carve witness windows via `remotion_witness_gaps` and reload `:3123` cleanly via `controlStudioAndApi({ action: "restart_api" })`.
    - **Strictly Forbid Blind GPU Rendering**: Never invoke full-episode NVENC rendering (`npx remotion render` / `scripts/render_remotion_episode.py`) until `build-prerender-draft` has generated and passed all 4 zero-GPU draft artifacts in `episodes/<EP>/thanh_pham_kiem_dinh/`:
      1. `<EP>_PreRender_Draft_Player.html` (CapCut V4 4-layer NLE bottom dock with `Fit..20x` + `Ctrl+Wheel` zoom, timecode ruler, Stage-1 chronological `zIndex`, direct `#W01..#Wnn` witness face seek (`+0.20s` inside window + auto-zoom), `[X]` X-Ray Track V1 mode, `http://localhost:3000/ForensicFiles-<EP>` link, and automatic `file:///D:/...` offline disk fallback),
      2. `<EP>_PreRender_Witness_Cutaway_Proof.jpg` (`START | MID | END` YuNet + pillarbox proof sheet of 100% open witness gaps),
      3. `<EP>_PreRender_3Stage_Storyboard_Proof.jpg` (24-tile Stage 1/2/3 framing & sidebar proof sheet), and
      4. `prerender_draft_manifest.json` (`witness_gate_passed == true`, `timeline_sha256`, `audio_fingerprint`, `v1_fingerprint`, and 16-char `approval_token`).
    - Pre-flight check all media files (`> 0` bytes, zero `Remotion_Studio/public/media/` bloat hardlinks, streaming directly via `api_server.mjs` `:3123`) and automatically conform any `29.97` NTSC `Track V1` source to exact `30/1` CFR via `ensure_conformed_30fps_v1_track()`.
    - Only after human/verifier inspection and approval of the Pre-Render Draft, render standalone ~20-minute master via `scripts/render_remotion_episode.py --episode-id <EP> --concurrency 2 --force --approve-draft <approval_token>` (`--gl=angle --hardware-acceleration=if-possible --concurrency=2 --offthreadvideo-video-threads=2 --for-seamless-aac-concatenation`, `NODE_OPTIONS=--max-old-space-size=6144`, `BELOW_NORMAL_PRIORITY_CLASS`, `-avoid_negative_ts make_zero -fflags +genpts`, `timescale=15360`, `|t_a - t_v| <= 0.033s`).
    - When packaging classic 1996–2011 episodes for YouTube, frame metadata around **Authentic Restored HD Classic / Case Mystery** rather than misleading `"NEW 2026"` claims if viewer trust on classic reruns is prioritized.

---

## Remotion V6 Showrunner Upgrades & Unified Brain Orchestrator (`forensic-remotion-brain`)

Every V6 episode builds strictly on top of all 10 S14E05 invariants above while adding the **10 Remotion V6 Showrunner Upgrades** enforced by `scripts/forensic_brain_cli.py`:
1. **2.5D Dual-Plane Depth Parallax (`Depth-Anything-V2-Small-hf`, CUDA `float16`)**: Generates `960x540` RGBA depth mattes in `episodes/<EP>/ho_so_tai_lieu/depth_maps/<photo_stem>_depth.png` across 3 classes (`parallaxIntensity = 0.34..0.42` + `SAM2` foreground union on 3D exhibits, `0.24` YuNet planar head/torso on portraits, `0.06` tilt-drift on flat court documents so text never shears) and binds `reticlePlane: "foreground"` to the `1.28x` foreground layer (`0.0px` reticle drift).
2. **Zero Intra-Episode Stock B-Roll Repeats (`OpenCLIP` v1.1, `max_uses == 1`)**: Eliminates duplicate external Storyblocks/stock clips across `Tầng 4`, vetoes underexposed footage (`mean_luma < 20`), and boosts kinetic motion adjacent to still photos.
3. **1-Click Top-6 `OpenCLIP` Slot Alternatives (`openclip_slot_alternatives.json`)**: Pre-computes 6 `H.264 yuv420p` semantic alternatives per `Tầng 4` slot for instant 1-click swapping in `<EP>_PreRender_Draft_Player.html` (`POST /api/timelines/:id/swap-slot` / `remotion_swap_broll_slot`).
4. **Chromatic Continuity Harmonizer (`100%` `brightness = 1.0` Locked)**: Computes per-slot `colorGrade: { contrast, saturate, sepia, hueRotateDeg }` to eliminate jarring warm/cold/desaturated jumps across archival photos, broadcast clips, and stock B-roll while keeping `brightness == 1.0` and `opacity == 1.0` (`0` `sleep_graded` assets).
5. **240-Bin Narrative Tension Pacing & Sentence/Clause-Snapped Cuts**: Computes `narrativeTensionCurve` (`240` normalized bins in `[0..1]`, `r(tension, slot_dur) <= -0.45`, Act 3 holds `>= 3.85s`) and snaps internal `Tầng 2/3/4` cuts to Faster-Whisper sentence/clause/word pauses while keeping `#W01..#Wnn` locked.
6. **Gate-3-Safe Motivated Micro-Transitions (`transitionPreset`, `0%` Track V1 Ghost Bleed)**: Keeps legacy `transitionFrames == 0` for all `startSec > 20.0s` while applying internal `transitionPreset` (`"evidence-flashbulb"`, `"crime-shutter"`, `"act-optical-dissolve"`) at `opacity = 1.0`.
7. **Kinetic Act Chapter Stamps, Evidence Chain Badges & V6.2 Visual Highlights (`forensic_visual_highlights_v62.py`)**: Emits vector `act-chapter-stamp` (`ACT I..IV`), `evidence-chain-badge`, multi-schema `case_dossier.json` + Whisper-anchored `crime-scene-map` (`mapMeta` with dynamic `corridorLabel` & 50-state coordinates), and 48-bin `soundfile` `PCM_24`-safe real WAV RMS `forensic-waveform` (`waveformBins`, auto-refreshed post-`master-audio` and post-shift) in `textLayers`, plus DirectML `RapidOCR` `documentHighlights` (`mixBlendMode: "multiply"`, `parallaxIntensity <= 0.06`, `0%` portraits, `targetType: "highlight"` in Override Studio) on flat paper-document `Tầng 3` `IMAGE` slots (`0.0px` Ken Burns `focalOrigin` slip, `0` `#W` overlaps, 1-click jump & nudge bar in `<EP>_PreRender_Draft_Player.html`).
8. **DirectML `RapidOCR` Witness Chyron Rescue (`0%` Double-Stacked Chyrons)**: Scans bottom-42% of every witness window with `RapidOCR(det_use_dml=True, cls_use_dml=True, rec_use_dml=True)` (`hasBakedChyron`), emitting vector `witness-chyron` (`ocrVerifiedClean: true`) only when no broadcast chyron is baked in (e.g., rescuing `Sgt. Dave Jacobson` at `W08` in `S13E01`).
9. **Sub-Bass Act Risers (`< 120 Hz`) & Forensic Breakthrough Pulses (`54 Hz`)**: Injects 4th-order `120 Hz` low-passed (`>48 dB/oct` above `140 Hz`, `0` pitched notes) sub-bass Act swells, `54 Hz` `lub-dub` breakthrough pulses, and `-0.48s` witness pre-ducks while preserving `constant_broadcast_bed_std_db <= 0.85 dB`, `-14.50 LUFS` linear, and `|\Delta x| <= 0.175`.
10. **Single-Command Orchestration via `scripts/forensic_brain_cli.py` (`forensic-remotion-brain` Plugin)**:
    - Single command for unseen or existing episodes (`0` full MP4 renders, `0%` `CapCut_Drafts` touch):
      - `.\.venv\Scripts\python.exe -X utf8 scripts/forensic_brain_cli.py status --all`
      - `.\.venv\Scripts\python.exe -X utf8 scripts/forensic_brain_cli.py produce --episode S13E02`
      - `.\.venv\Scripts\python.exe -X utf8 scripts/forensic_brain_cli.py upgrade-existing --episode S13E02`
      - `.\.venv\Scripts\python.exe -X utf8 scripts/forensic_brain_cli.py batch-draft --range S13E02..S13E05`
      - `.\.venv\Scripts\python.exe -X utf8 scripts/forensic_brain_cli.py audit --episode S13E01 --strict-v6`
      - `.\.venv\Scripts\python.exe -X utf8 scripts/forensic_brain_cli.py render-approved --episode S13E01 --approve-draft <approval_token>`

---

## Quick Start (Low-Level Stepwise CLI)

Run all commands using the workspace `.venv` Python interpreter:

```powershell
# 1. Scan & verify pure single-shot Cold Open + Case Motion candidates
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-remotion-v5-winning-formula\scripts\remotion_v5_winning_formula_cli.py" `
  scan-single-shots --episode S14E05 --output "episodes/S14E05/thanh_pham_kiem_dinh/single_shot_scan.json"

# 2. Verify word-safe, studio-only witness cutaway windows (0 syllable splits)
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-remotion-v5-winning-formula\scripts\remotion_v5_winning_formula_cli.py" `
  verify-witness-windows --episode S14E05 --output "episodes/S14E05/ho_so_tai_lieu/witness_index_verified.json"

# 3. Master 5-cue Suno audio with de-click, witness rescue & clean outro fade
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-remotion-v5-winning-formula\scripts\remotion_v5_winning_formula_cli.py" `
  master-audio --episode S14E05 --output "episodes/S14E05/thanh_pham_kiem_dinh/audio_mastering_report.json"

# 4. Compile Remotion V5 timeline, couple UVR5+Suno audio & generate 12 dossier HUDs
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-remotion-v5-winning-formula\scripts\remotion_v5_winning_formula_cli.py" `
  build-v5-timeline --episode S14E05 --output "Remotion_Studio/public/timelines/s14e05.json"

# 5. Run full 13-Defect Audience Screening Room + 8-Gate Adversarial Audit
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-remotion-v5-winning-formula\scripts\remotion_v5_winning_formula_cli.py" `
  audit-audience-13 --episode S13E01 --output "episodes/S13E01/thanh_pham_kiem_dinh/audience_13_audit_report.json"

# 6. Build Mandatory <5s Zero-GPU Pre-Render Interactive Draft ("Bản Nháp Trước Khi Render") — STOP & INSPECT BEFORE RENDER!
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-remotion-v5-winning-formula\scripts\remotion_v5_winning_formula_cli.py" `
  build-prerender-draft --episode-id S13E01

# 7. ONLY AFTER USER APPROVES THE PRE-RENDER DRAFT: Execute GPU NVENC render with cryptographic approval_token
& "d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe" -X utf8 `
  "d:\True_Crime_Documentary_Full_Package\scripts\render_remotion_episode.py" `
  --episode-id S13E01 --concurrency 2 --force --approve-draft <approval_token>
```

---

## Utility Scripts (`scripts/remotion_v5_winning_formula_cli.py`)

- **`scan-single-shots --episode <EP> --output <path>`**:
  Scans `Forensic_Files_<EP>_TrackV1_Synced.mp4` for continuous single-shot intervals (`0` internal cuts, `0` active speakers, `0` center quote banners) and writes candidate metadata + `START|MID|END` contact sheets for ocular verification.
- **`verify-witness-windows --episode <EP> --output <path>`**:
  Snaps candidate witness windows to exact `f / 30.0` Faster-Whisper word-pause boundaries (`0` mid-word syllable splits), verifies `0` narrator-over-witness overlaps and `0` internal cuts, and writes verified windows + `START|MID|END` contact sheets.
- **`master-audio --episode <EP> --output <path>`**:
  Executes `scripts/master_episode_audio.py --episode <EP> --mode suno_4act` (auto-isolating vocals via GPU `UVR5 Kim_Vocal_2.onnx` if not cached, falling back cleanly to the verified 5-cue Suno library if `episodes/<EP>/suno_music/` is not populated yet, and dynamically clamping the outro fade to `last_word_end_sec`) and verifies `max_sample_delta <= 0.175`, `sample_0 == 0.0`, `final_100ms_rms_db < -65.0`, and `-14.5 LUFS ± 1.0`.
- **`build-v5-timeline --episode <EP> --output <path>`**:
  Compiles `Remotion_Studio/public/timelines/<ep>.json`, couples `mainTrack.audioSrc = "media/episodes/<EP>/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav"`, syncs `Remotion_Studio/src/registered_timelines.json` (`0` `public/media/` bloat hardlinks), enforces `transitionFrames = 4` in Stage 1, snaps witness boundaries to `f / 30.0` (including `0.00s` abutting Whisper words), and dynamically populates `12` episode-specific vector `textLayers` from `episodes/<EP>/ho_so_tai_lieu/case_dossier.json`.
- **`build-prerender-draft --episode-id <EP> [--output-dir <dir>]`**:
  Generates `<EP>_PreRender_Draft_Player.html`, `<EP>_PreRender_Witness_Cutaway_Proof.jpg`, `<EP>_PreRender_3Stage_Storyboard_Proof.jpg`, and `prerender_draft_manifest.json` in `<5s` (`0%` GPU encode), enforcing YuNet face verification across `START|MID|END` of every open witness gap, `0` pillarbox sidebars, `stage2 >= 2`, `stage3 >= 18`, `max_witness_drought_sec <= 95.0s`, and `>= 45%` ground-truth witness recall before minting `approval_token`.
- **`run-full-pipeline --episode <EP> [--render --approve-draft <token>] --output <path>`**:
  Executes `master-audio` → `build-v5-timeline` → `audit-audience-13` → `build-prerender-draft` (and optional standalone GPU NVENC render ONLY when `--approve-draft <token>` is explicitly supplied).
- **`audit-audience-13 --episode <EP> --output <path>`**:
  Audits the compiled `Remotion_Studio/public/timelines/<ep>.json`, `audio_mastered_isolated_vocals.wav`, and rendered `Forensic_Files_<EP>_Remotion_NVENC.mp4` against all 13 Audience Screening Room invariants + `scripts/audit_episode_adversarial.py --episode <EP> --engine remotion` (`8/8 Gates`), and extracts a 16-frame post-render proof sheet for `read_file` inspection.

---

## Common Mistakes

1. **Shrinking Stage-3 slot duration below `5.3s` across the entire body**:
   - *Symptom*: Total overlay count jumps above `245`, exhausting the Storyblocks & Case Motion pools around minute `15:00` and creating a `30–48s` wall of consecutive still photos in Act 4.
   - *Fix*: Keep Stage-3 slot targets around `5.48s–5.60s` (`~224` total overlays), reserving `5.20s` slots only for the final minute (`>= 1120s`).
2. **Clamping Storyblocks second-use `trimBeforeSec` with `max(5.5, min(...))`**:
   - *Symptom*: When `clip_dur - slot_dur < 5.5s`, the outer `max(5.5, ...)` overrides the upper bound and causes `<OffthreadVideo>` to freeze on the last frame.
   - *Fix*: Always make `max_trim = max(0.0, clip_dur - slot_dur - 0.08)` the **outer** upper bound (`min(max_trim, max(2.8, clip_dur * 0.50))`).
3. **Stacking `<Audio>` tail fade (`>= 45` frames) on top of the mastered WAV outro fade or overwriting speech sibilants with linear bridges**:
   - *Symptom*: Final spoken words (`"in finding the truth."` / `"mystery."`) get attenuated mid-word, and `'s'` consonants sound lisped due to `d²x == 0` straight-line bridges (`span <= 24`).
   - *Fix*: Keep `tailFadeFrames = 4` (`0.133s` anti-click guard) in `ForensicDocumentaryComposition.tsx`, start the WAV fade strictly after `last_word_end + 0.18s`, and use zero-phase `> 5.5 kHz` dynamic de-essing (`0` straight-line bridges on speech).
4. **Calling `scipy.io.wavfile.read` on `audio_mastered_isolated_vocals.wav` (`24-bit PCM_24`) or skipping post-`master-audio` / post-shift waveform refresh**:
   - *Symptom*: `scipy` raises `ValueError` on 3-byte `PCM_24` WAV samples, silently degrading `forensic-waveform` cards to fake `math.sin` bars or leaving stale audio slices after witness-gap shifts.
   - *Fix*: Always extract strided 48-bin RMS windows via `soundfile.SoundFile` (`extract_waveform_bins_batch` / `refresh_v62_waveform_bins_from_wav`) and re-run after `master-audio` and after any `#W` shift.
5. **Allowing highlighted flat documents (`documentHighlights.length > 0`) into dual-plane 2.5D parallax or unisolated `sepia` filters**:
   - *Symptom*: `parallaxIntensity = 0.06 > 0.02` splits paper text across two planes, shearing yellow OCR marker strokes off the printed lines and tinting white WCAG HUD badges brown.
   - *Fix*: Gate `hasDepthParallax` off whenever `documentHighlights.length > 0`, apply `isolation: "isolate"` + `slotColorFilter` strictly on `<Img>`, share 1:1 perceptual exponential Ken Burns + `focalOrigin` + `overscan` math between TSX and `prerender_draft_engine.py`, and keep `TextOverlayItem` at `zIndex: 1200..1218` above `< 1100` overlays.
6. **Leaving stale `documentHighlights`/`depthMapSrc`/`focalOrigin` after `Swap Slot` or cloning `S13E01` map SVG paths & callout badges**:
   - *Symptom*: Swapping a document photo to a crime-scene photo or video leaves floating yellow marker strokes from the old image; non-`S13E01` maps render `S13E01`'s Rock River curve (`M 148 -4 C 138 34...`) or `evidenceCallout.label` leaks `"CRIME SCENE · ZULLO SHOWROOM"` / `"LOVES PARK PD"`.
   - *Fix*: Strip `documentHighlights`, `evidenceCallout`, `depthMapSrc`, `focalOrigin`, and `colorGrade` automatically on `src`/`VIDEO` changes in `core_editor.mjs`, generate bespoke SVG vector `roadPaths`/`waterPaths`/`routePath`/`originXY`/`destXY` via `core/services/osm_case_map_builder.py` (`dynamic_case_map_geometry_ok`), and scrub `EXHIBIT_BADGE_MAP` `S13E01` tokens in `sanitize_evidence_callout_label`.
7. **Omitting `PKG_ROOT` `sys.path[0]` injection in `scripts/*.py` CLI entrypoints**:
   - *Symptom*: Direct execution (`python scripts/forensic_brain_cli.py ...`) sets `sys.path[0] = scripts/`, causing `from scripts....` to fail with `ModuleNotFoundError` or silently skip fingerprint checks inside `try/except`.
   - *Fix*: Inject `if str(PKG_ROOT) not in sys.path: sys.path.insert(0, str(PKG_ROOT))` at the top of every `scripts/*.py` CLI entrypoint and never swallow `ImportError` with `pass`.
8. **Leaking Episode IDs (`S05E01`), Broadcast Brands (`Forensic Files`), or Episode Titles (`Badge of Deceit`) into Visual Cards or Harvested Frames**:
   - *Symptom*: Viewers immediately identify which episode is playing from `txt_ep_title`, `act-chapter-stamp`, `txt_hud_02.lines`, or a harvested broadcast title/credit frame.
   - *Fix*: Enforce `sanitize_onscreen_timeline_anonymity` + binary veto `zero_onscreen_episode_id_and_title_leak` across all `textLayers`, `evidenceCallout.label`, and `documentHighlights[*].label`, and run `_frame_has_broadcast_title_or_credit_banner` (`RapidOCR` multi-line veto) during still/motion harvesting.
9. **Treating Collective/Anonymous Victim Descriptions (`"Surviving Victims in Lafayette, Louisiana"`) as Person Names**:
   - *Symptom*: `"lafayette"` and `"louisiana"` get added to `person_tokens`, blocking city-level geocoding and emitting truncated `"SURVIVING VICTIMS IN"` or `"LOUISIANA CASE"`.
   - *Fix*: Normalize anonymous-victim dossiers via `victim_display_mode: "anonymous_collective"` (`"Confidential Case Subjects"`, `"State v. <Perpetrator>"`), extract `jurisdiction` from raw dossier strings before person-filtering, and strip parentheticals/prepositional phrases in `_extract_dossier_people`.
10. **Computing Axis-Aligned `bh` on Rotated Paper Booklets or Dropping Unassigned Pre-Pacer Slots**:
   - *Symptom*: Tilted paper exhibits fail `bh <= 0.14` and produce `0` `documentHighlights`, while dropping unassigned slots in `_curate_pre_pacer_authentic_timeline` opens uncovered `> 4.0s` gaps.
   - *Fix*: Compute rotated-quad perpendicular height `line_h` + `left_mid_y` in `forensic_visual_highlights_v62.py` and never drop timeline slots during pre-pacer curation.
11. **Validating witness faces or overlay borders with `cv2.VideoCapture` + `INTER_LINEAR` instead of Stage-8 `PyAV 384x216` / `448x252 INTER_AREA` parity**:
   - *Symptom*: Dark silhouettes (e.g., pine trees at sunset) score false-positive `0.80` in Step 4.9 then fail Stage-8 `prerender_draft_engine` (`PyAV` `frame.reformat(384, 216)`), while subtle `blurred_sidebar` wings slip past harvesting.
   - *Fix*: Gate every `#W` candidate in Step 4.9 (`_check_gap_yunet_parity_ok`) via `prerender_draft_engine._extract_witness_triplets_fast` (`>= 0.52`/`0.74`) + Stage-3 (`>= 150s`) `verify_witness_reveal_window(min_face_area_ratio=0.020)`, and run `448x252 INTER_AREA` `detect_overlay_border_defect` during Stage 0..3 harvesting.
12. **Leaving `< 2.15s` witness separations, `< 150.0s` stock shifts, or uncarvable `4.0–6.5s` Act-3 witness droughts**:
   - *Symptom*: Post-pacer timing leaves adjacent `#W` windows `< 2.15s` apart, nudges `/video_vu_an/` clips below `150.0s`, or stalls drought carving (`> 95s`) when Act-3 slots (`4.0–6.5s`) cannot be trimmed individually above `min_hold_req = 4.05s`.
   - *Fix*: Enforce `>= 2.25s` witness separation merger (Step `4.9f`), clamp `/video_vu_an/` `startSec >= 150.0s` (Step `4.9g`), fall back to 3-overlay interior collapse (`[kx-1, kx, kx+1]`) inside `_run_drought_carver()`, and inspect `[1, 0, 2]` swaps in Step `4.97`.
