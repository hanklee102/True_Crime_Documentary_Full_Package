---
name: forensic-uvr5-music-copyright-cleaner
description: Strip copyrighted background music at YouTube Content ID timestamps or across full 2-hour episodes using GPU UVR5 (Kim_Vocal_2.onnx), mix Official YouTube Audio Library Constant Broadcast Beds (-11.5 dB below speech, std < 1.0 dB), or perform Full-Episode 4-Act Suno.com Score Replacement with 5-Defect DSP Mastering and Beat-Locked Frequency-Split Crossfading. Use when resolving YouTube music copyright claims, removing background music, or replacing episode music with YouTube Audio Library or Suno.com tracks.
---

# Forensic UVR5 Music Copyright Cleaner, Constant Broadcast Bed & 4-Act Suno Score Mixer

Resolve YouTube Content ID music claims or replace full-episode scores on *Forensic Files* and *On the Case with Paula Zahn* episodes by isolating clean dialogue on GPU (`Kim_Vocal_2.onnx`) and mixing either Official YouTube Audio Library beds or 4-Act Suno.com scores.

## Core Acoustic Invariants

1. **Official YouTube Audio Library Pool Only (`assets/youtube_audio_library/*.wav`)**:
   - Select replacement tracks exclusively from studio-recorded YouTube Audio Library WAVs (`No Attribution Required`) verified for steady dynamics (`std <= 6.0 dB`):
     - `yt_01_dark_walk_silent_partner.wav` (*Silent Partner — Dark Walk*, `F# Minor`)
     - `yt_02_sad_past_silent_partner.wav` (*Silent Partner — Sad Past*, `E Minor`)
     - `yt_03_a_quiet_thought_wayne_jones.wav` (*Wayne Jones — A Quiet Thought*, `D Minor`)
     - `yt_05_heartbeat_of_the_hood_doug_maxwell.wav` (*Doug Maxwell — Heartbeat of the Hood*, `D Minor`)
     - `yt_06_digital_ghosts_unicorn_heads.wav` (*Unicorn Heads — Digital Ghosts*, `C Minor`)
   - Exclude tracks with internal silence drops (`std > 6.0 dB`, e.g. `yt_04_on_the_tip_jingle_punks.wav` at `14.53 dB`) and never synthesize procedural DSP/sine tones.

2. **Constant Broadcast Bed (`-11.5 dB` Below Active Speech, `std < 1.0 dB`)**:
   - Match the original *Forensic Files* broadcast mix standard (`-36.17 dB` music RMS during dialogue, flat across speech pauses):
     - Pre-level the raw YouTube Audio Library loop with a `3.0s` sliding-window AGC (`target_rms = 0.08`, clamp `0.35x..2.80x`) computed via $O(N)$ cumulative sum (`_fast_moving_rms` with `np.cumsum`).
     - Apply a 3rd-order `2000 Hz` Butterworth low-pass filter so the `1–4 kHz` vocal presence band stays unobstructed.
     - Scale the bed to a constant `steady_bed_rms = active_vocal_rms * 0.266` (`-11.5 dB` below active speech, clamped to `[0.008, 0.022]`) with `0.8s` boundary fade-in/fade-out and zero syllable-level sidechain ducking.

3. **Persistent Vocal Stem Cache (`assets/youtube_audio_library/vocal_stems_cache/` & `assets/suno_audio_library/stems_cache/`)**:
   - Cache every UVR5-isolated vocal window or full episode stem (`<label>_vocals_full.wav` and `<label>_orig_music_full.wav`) so subsequent music bed swaps or gain adjustments complete in seconds without re-running ONNX GPU inference.

4. **4-Act Suno.com Score Replacement & 5-Defect DSP Mastering (`core/services/suno_dsp_remediation.py`)**:
   - **Short-Slice First Protocol (`--test-slices`)**: Never render a full 2-hour video while tuning DSP or crossfades. Always export and inspect the `14s–20s` slices (`DA_SUA_TH1..TH5B` and `DOAN_CHUYEN_1..4` in `assets/suno_audio_library/test_slices/da_sua_remediated/`) first.
   - **Cue Mastering (`std < 0.35 dB`, `0` block splices)**: Strip any singing/choir vocals from Suno MP3s via UVR5, trim quiet intros/outros (`[4.0s .. 56.0s]`), enforce stereo center coherence (`mid + 0.55 * side`, `LR_corr >= 0.50`, no `np.roll` Haas shifts), and level with a `0.25s–0.30s` zero-phase broadcast leveler (`2.2 Hz` lowpass).
   - **Beat-Grid Auto-Snap & `180 Hz` Frequency-Split Crossfader**: Snap loop steps to the `35–220 Hz` beat-envelope correlation peak (`beat_r >= 0.80`) and crossfade with a `3.5s` equal-power cosine blend above `180 Hz` + a tight `0.40s` midpoint swap below `180 Hz` so two kick drums or basslines never overlap or phase-cancel.
   - **5-Defect Remediation**:
     1. *Pause Bleed & Witness Speech Protection*: `apply_vocal_vad_gate` suppresses non-speech music bleed by `>= 24 dB` (`<= -50 dBFS`) while enforcing `is_bleed` music-dominance (`m_rms > 1.15 * rms`), `-43.0 dBFS` SNR speech lock (`rms > 1.30 * m_rms` or `600ms` phrase `rms_phrase > -41.0 dBFS` & `rms_phrase > 1.40 * m_rms_phrase`), `float64` buffer deallocation (`del cs, cs_m, cs_vm, cs_sr`), and a `1.50s` / `1.2 Hz` **Phrase-Level Witness Vocal Leveler** (`up to +5.3 dB` smooth boost toward the narrator P75 reference).
     2. *Envelope Slew, Tonal Stability & Speaker-Adaptive Ducking*: Unified broadband phrase envelope (`2.5s–4.5s`) + `apply_envelope_slew_limiter` (`<= 2.70 dB / 180ms`) + speaker-adaptive `max_under_speech` (`local_speech_env * 0.224` so music always sits `-12.6..-13.0 dB` below softer witnesses).
     3. *Loop Decorrelation*: Boundary-tapered orthogonal Fourier expression curves ($\pm 1.4\text{ dB}$, $W_k(0)=W_k(1)=1.0$, cycle correlation $\le 0.70$, single continuous act when `len(cues) == 1`).
     4. *Dynamic Band 4 Air (`2–16 kHz`)*: `synthesize_dynamic_band4_air` with `600ms` hold + `2.5 Hz` lowpass so treble opens in true pauses without flashing during `0.4s` breaths.
     5. *Scene SFX Sibilance Veto*: Pass `vocals=vocals` to `extract_and_restore_sfx` to veto `"s"/"t"/"k"` speech consonants and keep `sfx_layer` separate from `MusicOnly.wav`.
   - **Batch 41-Episode Marathon Remediation, Cache Hygiene & 4-Target Sync (`scripts/suno_envelope_replace_marathon.py`)**:
     - Include all 41 constituent episodes (`S14E01..S14E21` + `S28E01..S28E09` + `S29E01..S29E11`) in `target_episodes` with `ThreadPoolExecutor(max_workers=2)`. Whenever `core/services/suno_dsp_remediation.py` is updated, delete stale `*_suno_mixed_full.wav` and `*_suno_master_48k.mp4` files while **strictly preserving** all 82 `*_vocals_full.wav` and `*_orig_music_full.wav` UVR5 stem caches.
     - Synchronize completed `*_suno_master_48k.mp4` files across all 4 targets (`stems_cache/`, `episodes/S14E*/video_xuat/`, `output_paula_zahn_tail/`, and `output_marathon_2h/` + `thanh_pham_kiem_dinh/` NTFS hardlinks) with a 20-attempt `1.0s` Windows `WinError 32` retry loop on `.tmp.mp4` renames.

---

## Execution Steps

### Step 1: Parse Content ID Windows & Run Surgical UVR5 Replacement

Convert all YouTube Studio claim ranges (`[mm:ss — mm:ss]`) into comma-separated `--manual-windows` and execute `scripts/detect_and_remove_music_uvr5.py` with `--pad-sec 2.0 --replace-with-free-music --in-place`:

```powershell
.\.venv\Scripts\python.exe scripts\detect_and_remove_music_uvr5.py `
  --input "episodes\<EPISODE_ID>\video_xuat\<VIDEO_FILENAME>.mp4" `
  --manual-windows "01:36-03:05,16:25-17:02,17:10-17:27" `
  --pad-sec 2.0 `
  --replace-with-free-music `
  --in-place
```

- For batch processing or instant re-leveling across multiple episodes using cached vocal stems, update the target list in `scripts/batch_replace_youtube_free_music.py` and run:
  ```powershell
  .\.venv\Scripts\python.exe scripts\batch_replace_youtube_free_music.py
  ```

**Completion Criterion**: Command exits `0`, writes `<video>_uvr5_music_report.json`, and remuxes the cleaned `192k AAC` audio stream into the `.mp4` container (`-c:v copy`).

### Step 2: Verify Constant Broadcast Bed Stability & Ledger Integrity

1. Inspect `<video>_uvr5_music_report.json` (or `batch_16_videos_summary.json`) and verify:
   - Every claimed `[start, end]` window is covered (`padded_windows_sec`).
   - Replacement bed source is an official `yt_0*.wav` file from `assets/youtube_audio_library/`.
   - Bed level standard deviation across 1-second chunks is `std <= 1.0 dB`.
2. If the modified video resides in `output_paula_zahn_tail/`, recompute its SHA-256 hash and update `output_paula_zahn_tail/paula_zahn_usage_ledger.json` and `paula_zahn_usage_ledger.json.sha256` so `forensic-paula-zahn-marathon-builder` maintains cryptographic ledger parity.

**Completion Criterion**: All claimed windows report `std <= 1.0 dB` with zero clipping (`max_sample <= 0.98`), and any affected usage ledger `.sha256` matches on disk.

### Step 3: Full-Episode 4-Act Suno.com Score Replacement & Short-Slice Verification

1. **Export and Verify Short Test & Transition Slices First (`< 35s`)**:
   ```powershell
   .\.venv\Scripts\python.exe scripts\suno_envelope_replace_s14e01_2h.py --test-slices
   .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_*suno*.py"
   ```
   - Verify all 46 unit/fuzzer tests pass and all `DA_SUA_*_MusicOnly.wav` and `DOAN_CHUYEN_*_MusicOnly.wav` slices in `assets/suno_audio_library/test_slices/da_sua_remediated/` achieve `std < 0.75 dB`, `max_0.5s_jump <= 2.2 dB`, and `min_LR_corr >= 0.85`.
2. **Render Full 2-Hour Master Only After Slice Approval**:
   ```powershell
   .\.venv\Scripts\python.exe scripts\suno_envelope_replace_s14e01_2h.py
   ```

**Completion Criterion**: Full 2-hour MP4 (`output_marathon_2h/Forensic_Files_S14E01_Purebread_V4_Full16x9.mp4`) and its canonical NTFS hardlink are muxed at `-14.5 LUFS` (`48000 Hz` stereo AAC) with under-speech median gap `-12.5 dB` (`P95 gap -11.5 dB`).
