---
name: forensic-audio-script-harmonizer
description: >-
  Audit, align, and harmonize episode transcripts (*_whisper_transcript.json),
  3-stage visual scripts (visual_script.json), stereo phase & broadcast loudness
  diagnostics (audio_mastering_report.json), 8-role speaker classification, and
  Stage 3 witness cutaway windows (witness_index.json, 2.0s-4.0s) for Forensic
  Files episodes. Use whenever running Subagent 2 (AudioScriptService) or
  auditing audio, transcript alignment, and witness cutaways.
---

# Forensic Audio & Script Harmonizer Skill (`Subagent 2` — `ho_so_tai_lieu/`)

Use this skill whenever Subagent 2 (`AudioScriptService`) needs to audit or harmonize the episode's Whisper ASR transcript, 3-stage visual script (`visual_script.json`), broadcast stereo/loudness diagnostics (`audio_mastering_report.json`), and Stage 3 witness cutaway index (`witness_index.json`).

## 1. Core Production Rules & Quality Invariants

1. **Coupled Broadcast Audio & Stereo Phase Integrity**:
   - Native broadcast audio remains 100% coupled inside `Track V1` (`volume = 1.0`, `0` separate audio tracks).
   - Verifies stereo channel correlation ($r_{\text{stereo}} \ge -0.5$) so mono mobile playback never suffers phase cancellation, and measures integrated loudness (`LUFS`) and peak level (`dBFS`).
2. **Zero Synthetic Transcript Fallback & Speech-Pause Alignment**:
   - Strictly forbids synthetic fallback transcript sentences (`0.0%` match against generic placeholder templates).
   - When a cached transcript ends early (`< target_duration_sec - 45.0s`), recover the full episode transcript via singleton CUDA GPU Faster-Whisper (`WhisperModel("large-v3-turbo", device="cuda", compute_type="float16", language="en", beam_size=5, word_timestamps=True, vad_filter=True, vad_parameters={"min_silence_duration_ms": 350})`). Never fall back to smaller degraded models (`base.en`, `tiny.en`, `small.en`).
   - Every cutaway boundary in `visual_script.json` must align with natural speech pauses (`speech_pause_delta_sec <= 0.35s`).
3. **8-Role Forensic Speaker Diarization & Narrative Taxonomy**:
   - Classifies every transcript/timeline slot into one of 8 forensic roles:
     1. `NARRATOR_VOICEOVER` (Peter Thomas narration)
     2. `LAY_WITNESS` (family member, friend, neighbor, coworker)
     3. `FIRST_RESPONDER_POLICE` (patrol officer, crime scene tech, 911 operator)
     4. `HOMICIDE_DETECTIVE` (lead detective, state investigator)
     5. `FORENSIC_SCIENTIST_EXAMINER` (DNA, latent print, ballistics, trace analyst)
     6. `MEDICAL_EXAMINER_PATHOLOGIST` (coroner, forensic pathologist, odontologist)
     7. `PROSECUTOR_DEFENSE_COUNSEL` (prosecutor, state's attorney, judge)
     8. `ARCHIVAL_COURT_SUSPECT` (suspect interrogation, courtroom testimony)
4. **Stage 3 Witness Cutaway Window Indexing (`2.0s–4.0s`)**:
   - Scans the source broadcast video directly at `raw_source_t = timeline_t + intro_trim_sec` (`AudioScriptService.scan_ground_truth_witness_intervals` + `ActiveSpeakerDetectorAdapter`) to index `>= 15` (typically `40–85`) authentic Stage 3 witness talking-head windows (`[2.0s, 4.0s]`, separated by `>= 2.2s`).
   - Strictly forbids blind mathematical grid formulas (`67.0s + i * 41.5s`) or unverified transcript-only cutaway windows.

---

## 2. One-Command CLI Workflow (`scripts/harmonize_audio_and_script.py`)

Always run commands with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc scripts in `scratch/`:

### Step 1: Harmonize & Audit Transcript, Audio Diagnostics, and Witness Index
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-audio-script-harmonizer\scripts\harmonize_audio_and_script.py --episode S14E01 --harmonize --audit
```
- Generates/updates `audio_mastering_report.json` and `witness_index.json` inside `episodes/<EPISODE_ID>/ho_so_tai_lieu/` and audits transcript alignment and Stage 3 witness windows.
