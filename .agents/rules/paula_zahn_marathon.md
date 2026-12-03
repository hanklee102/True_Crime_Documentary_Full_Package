---
description: On the Case with Paula Zahn tail documentary production (Phương Án 1 Static Case Photo Loop, 100% OK.ru HDTV MP4 sources, YuNet + 6-vector facial embedding firewall, phonetic Faster-Whisper host purge, pure 2-pass EBU R128 TP=-2.7, and cryptographic anti-repeat marathon splicing).
trigger: model_decision
globs: "**/output_paula_zahn_tail/**|**/scripts/*paula_zahn*"
---

# On the Case with Paula Zahn Tail Production & Marathon Splicing

Always enforce these production invariants when producing, mastering, or concatenating *On the Case with Paula Zahn* tail videos:

## 10. *On the Case with Paula Zahn* Tail Production & Marathon Splicing (`.agents/skills/forensic-paula-zahn-marathon-builder/SKILL.md`)
- **100% Full Broadcast Video `.mp4` Sources (`0%` YouTube, `0%` Audio-Only `.mp3` Podcast RSS)**:
  - Ingest *On the Case with Paula Zahn* exclusively as full broadcast video `.mp4` files from original non-YouTube television archives (`OK.ru` raw broadcast HDTV/WEB-DL via `scripts/download_paula_zahn_sources.py` with `-f "hls-1080/hd/bestvideo+bestaudio/best" -S "res:1080,height,fps,tbr"` and `ffprobe` video+audio stream verification).
  - Never use audio-only `.mp3` Podcast RSS sources, ensuring every episode has an authentic broadcast video stream for extracting 8 case photos.
- **Phương Án 1 Static Case Photo Loop (`100%` Overlay, `0%` Broadcast Video Pass-Through)**:
  - Harvest 8 unique authentic archival case photos per episode (`scripts/harvest_paula_zahn_photos.py --force`, pairwise `dHash > 10`) formatted at `1920x1080` with darkened blurred sidebars (`Blurred Sidebars`) and the `FORENSIC | FILES` badge.
  - Enforce the YuNet ONNX + 6-vector Paula Zahn facial embedding firewall (`cosine < 0.55` at both `1.00x` and `1.08x` zoom across full unconstrained `cy`) so `0%` Paula Zahn host shots, `0%` studio talking heads, and `0%` lower-third chyrons ever enter the photo pool.
  - Render sub-pixel `float32` Ken Burns master loops (`cv2.warpAffine` + `cv2.INTER_CUBIC` + cosine crossfades, `-crf 22 -maxrate 3000k`) and multiplex via `ffmpeg -stream_loop -1 -c:v copy -movflags +faststart` (`700 MB – 1.1 GB` per ~40m MP4).
- **Phonetic ASR Host Purge & Pure 2-Pass EBU R128 (`TP=-2.7`)**:
  - Strictly use `Faster-Whisper large-v3-turbo` on CUDA GPU (`device="cuda", compute_type="float16", beam_size=5, word_timestamps=True, vad_filter=True`) in `scripts/trim_paula_zahn_asr.py`, `scripts/batch_trim_and_normalize_audio.py`, and `scripts/verify_paula_zahn_deliverables.py` (`0%` `base.en`/`small.en`/`tiny.en`).
  - Excise 100% of Paula Zahn opening/closing host monologues and ID network promos (`round(min(host_start - 0.5, prev_end + 0.1), 3)` + phonetic regex).
  - Normalize with pure 2-pass `loudnorm=I=-14.5:TP=-2.7:LRA=11` (no chained `alimiter`) so encoded AAC audio holds `-14.5 ± 0.5 LUFS` and `True Peak <= -1.50 dBTP`.
- **Cryptographic Anti-Repeat Marathon Splicing**:
  - Always use `build_paula_zahn_marathon.py` (`paula_zahn_usage_ledger.json`) to enforce Virgin Pool priority (`0` repeats across the first 10 marathons / 20 tail episodes).
  - Enforce unordered pair-permutation locks (`{A, B} == {B, A}`, `cooldown >= 3`) when concatenating behind *Forensic Files* episodes.
- **Full 41-Episode Suno DSP Remediation & 4-Target Sync (`scripts/suno_envelope_replace_marathon.py`)**:
  - Remediate all 20 Paula Zahn tail episodes (`S28E01..S28E09`, `S29E01..S29E11`) alongside all 21 Forensic Files episodes (`S14E01..S14E21`) into `assets/suno_audio_library/stems_cache/<EP>_suno_master_48k.mp4` (`-14.5 LUFS`, `True Peak <= -2.5 dBTP`), and synchronize standalone masters to `episodes/S14E*/video_xuat/` and `output_paula_zahn_tail/` before concatenating the 21 2-hour marathons (`WinError 32` 20-retry atomic rename + NTFS hardlinks).
