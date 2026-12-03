---
description: Surgical AI UVR5 GPU vocal isolation (Kim_Vocal_2.onnx), Official YouTube Audio Library Constant Broadcast Bed (-11.5 dB, std < 1.0 dB), and Full-Episode 4-Act Suno.com Music Replacement & 5-Defect DSP Mastering standards.
trigger: model_decision
globs: "**/assets/youtube_audio_library/**|**/assets/suno_audio_library/**|**/scripts/*music*|**/scripts/*uvr5*|**/scripts/*suno*|**/core/services/*suno*"
---

# UVR5 Audio Cleaning & Constant Broadcast Bed Standards

Always enforce these audio mastering and copyright remediation invariants:

## Surgical AI UVR5 GPU Background Music Removal & YouTube Audio Library Constant Broadcast Bed
Refer to `scripts/detect_and_remove_music_uvr5.py`, `scripts/batch_replace_youtube_free_music.py` & `.agents/skills/forensic-uvr5-music-copyright-cleaner/SKILL.md`:
- **Vocal Isolation via GPU UVR5**:
  - Isolate dialogue on copyrighted music windows (`--manual-windows "mm:ss-mm:ss,..."`) using the 2-stage UVR5 GPU pipeline (`Kim_Vocal_2.onnx` via `onnxruntime-gpu`).
  - Persist isolated stems in `assets/youtube_audio_library/vocal_stems_cache/<video>_<start>_<end>_vocals.wav`.
- **YouTube Audio Library Pool**:
  - When replacing stripped music (`--replace-with-free-music`), draw studio-recorded tracks exclusively from the Official YouTube Audio Library pool (`assets/youtube_audio_library/*.wav`, No Attribution Required, `std <= 6.0 dB`).
  - Never use procedural DSP/code-generated tones or synthesized waveforms.
- **Constant Broadcast Bed Standard**:
  - Pre-level replacement audio with a `3.0s` $O(N)$ `np.cumsum` AGC leveler (`_fast_moving_rms`).
  - Low-pass filter replacement music at `2000 Hz`.
  - Hold a flat legacy YouTube Audio Library bed at `active_vocal_rms * 0.266` (`-11.5 dB` below active speech, `std < 1.0 dB`, `0.8s` boundary crossfades, zero fast syllable sidechain ducking; note V6.5 Suno 4-Act mastering below supersedes this at `-14.0 dB` with `std <= 0.85 dB`).
  - Remux directly into Track V1 (`volume = 1.0`, `0` separate audio tracks).

## Full-Episode 4-Act Suno.com Score Replacement & 5-Defect DSP Mastering
Refer to `scripts/suno_browser_generator.py`, `scripts/suno_envelope_replace_s14e01_2h.py`, `core/services/suno_dsp_remediation.py` & `.agents/skills/forensic-suno-music-generator/SKILL.md`:
- **Suno 4-Act Browser Generation, Short Share Links & Daily Limit Handover**:
  - Generate 1 episode (`Act 1..Act 4`, 8 variants) at a time on `https://suno.com/create?mode=CUSTOM` via GPM Chrome CDP, automatically extract all 8 short `https://suno.com/s/...` share links (`POST /a/api/share/link`) into 1-click Copy blocks, and pause for the user's `"đã tải"` confirmation before moving files from `C:\Users\hanh\Downloads` into `episodes/<EPISODE_ID>/suno_music/` and `assets/suno_audio_library/<EPISODE_ID>/`.
  - Detect `Create again in HH:MM:SS` (`DAILY_LIMIT`) vs `Create again in MM:SS` (`SHORT_COOLDOWN`). Whenever `DAILY_LIMIT` appears, immediately alert the user to switch GPM accounts; if fewer than 4 Acts were created before the limit hit, automatically resume the remaining Acts (`--only-acts`) on the new account.
- **Short-Slice First Protocol (`--test-slices` Before 2-Hour Render)**:
  - Never re-render a full 2-hour marathon video while debugging or tuning audio DSP. Always export short `14s–20s` defect slices (`DA_SUA_TH1..TH5B`) and `14s` transition showcase clips (`DOAN_CHUYEN_1..4` with the seam at `05.0s..08.5s`) in `assets/suno_audio_library/test_slices/da_sua_remediated/` (`_MusicOnly.wav`, `_FullMix.wav`, `.mp4`), verify `0.5s` metrics (`std < 0.75 dB`, `max_0.5s_jump <= 2.2 dB`, `LR_corr >= 0.85`), and await user approval before rendering the 2-hour master.
- **Suno Cue Preparation & Beat-Locked Frequency-Split Crossfading**:
  - Audit all downloaded Suno tracks for singing/choir vocals and strip them via GPU UVR5 (`Kim_Vocal_2.onnx`).
  - Never chop Suno cues into `13.5s` sub-phrases or `2.0s` donor blocks (`0` jump-cuts), and never apply `np.roll` Haas phase shifts before crossfading. Trim quiet intros/outros (`[4.0s .. 56.0s]`) and apply a zero-phase `0.25s–0.30s` broadcast leveler (`2.2 Hz` lowpass) + stereo center coherence (`mid + 0.55 * side`) so cue `std < 0.35 dB`.
  - Snap loop steps to the `35–220 Hz` beat-envelope correlation peak (**Beat-Grid Auto-Snap**) and crossfade using a **2-Band Frequency-Split Crossfader at `180 Hz`** (`3.5s` equal-power cosine blend for `> 180 Hz` chords/pads + tight `0.40s` midpoint swap for `< 180 Hz` sub-bass/kick).
- **5-Defect Broadcast Mix Invariants**:
  - **Witness-Preserving VAD Gate (`apply_vocal_vad_gate`)**:
    - Suppress pause music bleed by `>= 24 dB` (`<= -50 dBFS`) while guaranteeing **0 frames of `> 3.0 dB` attenuation during active narrator or location witness speech** (`test_14_witness_speech_zero_syllable_pumping`).
    - Restrict cross-bleed subtraction (`is_bleed`) strictly to music-dominant frames (`(corr_vm > 0.25) & (m_rms > 1e-3) & (m_rms > 1.15 * rms)`).
    - Lock `raw_gate = 1.0` whenever vocal `rms > -43.0 dBFS` & `rms > 1.30 * m_rms` (or `600ms` phrase `rms_phrase > -41.0 dBFS` & `rms_phrase > 1.40 * m_rms_phrase`), and hold for `320ms–450ms` so deep-voiced male witnesses and quiet trailing syllables never drop out.
    - Immediately free intermediate `float64` cumulative-sum buffers (`del p, cs, cs_m, cs_vm, cs_sr`) inside `apply_vocal_vad_gate` to prevent `MemoryError` on 40-minute (`~53M` sample) stems.
    - Apply a `1.50s` sliding-window, `1.2 Hz` low-pass **Phrase-Level Witness Vocal Leveler** (`up to +5.3 dB` smooth lift toward the 75th-percentile narrator reference on short test slices `< 30s`, `LRA <= 4.0 LU`; on full `~20m` episodes disable redundant `1.30x` VAD boost per §4 below to maintain natural broadcast `LRA` in `[4.5, 9.5] LU`).
  - **Broadcast-True Scene Fader, Vocal-Pocket Carve, Transient Tamer & SFX Spectral Flatness Veto (`core/services/suno_dsp_remediation.py`)**:
    - **1. SFX Spectral Flatness + Tonality Crest + Sustain Veto (`extract_and_restore_sfx`)**:
      - Pass `vocals=vocals` to veto `"s"/"t"/"k"` speech sibilance and steady 4/4 drum loops.
      - Evaluate each candidate transient burst (`180–4000 Hz` `120ms` Hann FFT + `40–160ms` decay sustain ratio) and veto any burst where Wiener spectral flatness `< 0.18`, narrowband FFT peak-to-median tonality crest `> 22.0 dB`, or decay sustain ratio `> 0.45` (`0%` pitched piano/harp/synth stabs leaking from `orig_music`, while preserving broadband physical Foley such as gavel strikes and gunshots). Cap `sfx_layer` at `<= -16 dBFS` under active speech and `<= -22 dBFS` in pauses.
    - **2. Verified Zero-Clip Low-Spike Pad Cues + `800–3500 Hz` Vocal-Pocket Carve + `15ms` Transient Tamer**:
      - Draw canonical fallback cues (`assets/suno_audio_library/_canonical_slow_noir_5cue/`) and episode cues exclusivamente from verified zero-clip (`0` clipped samples), ultra-low-spike pad cues (`S14E11_Act1_v2`, `S14E07_Act2_v2`, `S14E07_Act3_v2`, `S14E12_Act3_v1`, `S14E07_Act4_v1`), auto-trimming sparse cue intros/outros until local `0.5s` RMS reaches within `-3.5 dB` of the active median.
      - Carve the `800–3500 Hz` human vocal-formant pocket (`weight = 0.14`, `-17 dB`) and roll off smoothly above `2100 Hz` (`> 92%` of bed energy `< 800 Hz`, `0` dynamic `Band 4` pause un-ducking swells on full episodes), and apply a fast `15ms`-attack / `180ms`-release `800–3500 Hz` transient tamer so `50ms / 2.0s` local crest never exceeds `+3.5..+4.0 dB` (`0` spikes `> +4.5 dB`).
    - **3. Bidirectional Slow Macro Leveler + Flat Static Broadcast Scene Fader (`constant_broadcast_bed_std_db <= 0.85 dB`)**:
      - Level multi-cue streams with a slow bidirectional macro RMS leveler (`0.65 Hz` zero-phase envelope, `±6.5 dB` range, `0` fast `0.80s` `g_b` surges, `0` artificial `env_mod` sine swells, and `0` `orig_music` `broad_gain` floor-saturation).
      - Hold a rock-steady static broadcast scene fader at **`-14.0 dB` (`0.1995x`) below active narrator RMS** with **`0.0 dB` inter-sentence pause pumping** (`std_db <= 0.85 dB`).
    - **4. Broadcast Scene-Boundary Fader Rides (Witnesses & Archival TV Commercials)**:
      - **Witness Cutaways (`witness_intervals`)**: Smoothly step the music bed fader down **`-3.8 dB` (`0.645x`, `1.2s` cosine ramp in/out)** across witness segments, and disable redundant `1.30x` VAD-internal phrase boosting on full episodes (`>= 30s`) while capping `rescue_quiet_vocal_phrases` at `1.32x` (`+2.4 dB`) to preserve natural broadcast dialogue `LRA >= 4.5 LU`.
      - **Diegetic Commercials (`commercial_intervals`)**: Fade both `cloned_bed` and `sfx_layer` **completely out to `-45.0 dB` (`0.0056x`)** starting `0.60s` before `cs_s`, hold at `-45.0 dB` throughout the commercial, and **fade back in over `3.20s` (`cosine` ramp)** after `ce_s` (`0%` murder music under upbeat commercials, `0` post-commercial rebound crashes).
  - **5-Cue Slow-Noir Score, Speech-First Linear Mastering & Zero-Bridge De-Esser (`scripts/master_episode_audio.py`)**:
    - Isolate dialogue via 2-pass polarity-inverted GPU UVR5 (`MDXNetVocalIsolator.isolate_file(..., denoise=True)`) and calibrate both `vocals` and `orig_music` by a single shared scalar (`vad_p90 -> -19.50 dBFS`) so `vocals / orig_music` SNR stays 100% invariant across quiet or hot raw broadcasts.
    - Prefer episode-specific clean slow-noir pad cues (`68–76 BPM`, `0` clipped samples, M/S `LR_corr >= 0.60`, `0` `>+4.5 dB` vocal-pocket spikes) or fall back to `assets/suno_audio_library/_canonical_slow_noir_5cue/`; snap Act crossfades + dynamic `< 180 Hz` sub-bass swaps to Faster-Whisper speech pauses (`_snap_sample_to_speech_pause`).
    - Protect 100% of Faster-Whisper word intervals (`-85ms..+145ms`, `gate >= 0.99`) inside `apply_vocal_vad_gate`, veto `orig_music`-dominant bleed and tame overly hot archival clips in `rescue_quiet_vocal_phrases`, fade bed completely out (`-45 dB` + `3.2s` cosine fade-in) during archival TV commercials, step bed down `-3.8 dB` across witness windows, and veto musical stabs/drum loops in `extract_and_restore_sfx`. Never inject `bridge_shimmer` or `orig_amb` into speech pauses (`0%` pause treble flashes, `0%` leaked TV score).
    - Enforce `|\Delta x| <= 0.175` via zero-phase `> 5.5 kHz` dynamic de-essing (`declick_audio_transients`, `0` straight-line bridges across speech sibilants), pre-condition crest factor (`6ms` lookahead soft-knee `-6.0 dBFS` ceiling) so FFmpeg Pass 2 `loudnorm` executes strictly in **`normalization_type = "linear"`** (`-14.50 LUFS`, `TP <= -2.70 dBTP`, `LRA >= 4.5 LU`, `0%` dynamic AGC pumping), keep `tailFadeFrames = 4` (`0.133s`) in `ForensicDocumentaryComposition.tsx` with `+0.18s` final-word release margin before the WAV outro fade (applying adaptive `decay_k = max(6.2, min(28.0, 7.5 / u_100))` when speech ends `< 0.25s` before EOF so final 100ms stays `< -72 dBFS` without clipping the last word), and mux 24-bit PCM directly to AAC (`mux_mastered_wav_into_mp4`).
