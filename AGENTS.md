# True Crime Documentary CapCut V4 Production Rules

## Master Invariants & Core Prohibitions
Always enforce these fundamental invariants across all operations in this workspace:
1. **Never Overwrite `Timelines/project.json`**: It MUST remain the Multi-Timeline container index `{"config": ..., "main_timeline_id": ..., "timelines": [...]}`. Never replace it with `draft_content.json`.
2. **0% Audio-Only RSS Sources**: *On the Case with Paula Zahn* sources must be 100% full broadcast video `.mp4` from OK.ru (0% YouTube, 0% MP3).
3. **100% Real Photographs & 0% Synthetic Cards**: Every case image must be a real photograph (`0` PIL text cards).
4. **100% Original Brightness & 4-Layer Separation**: Alpha = 1.0 across all tracks. Emit 4 video tracks (`Tầng 1..4`) and 0 audio tracks.
5. **0% Generic Stock in [00:00–02:30]**: First 2m30s must feature 100% authentic case visuals (`COLD_OPEN_CASE_VIDEO` + `PUBLIC_CASE_IMAGE`).
6. **Binary Veto Authority**: All deliverables must pass all 8 Quantitative Production Gates in `scripts/audit_episode_adversarial.py` before final release.
7. **Maximum Quality & Accuracy Over Speed (0% Degraded Fallback Models)**: Always prioritize maximum accuracy and quality over execution speed across all tasks. Strictly use top-tier models (`Faster-Whisper large-v3-turbo` on CUDA `float16` with `beam_size=5, word_timestamps=True, vad_filter=True`, `BAAI/bge-small-en-v1.5` neural embeddings, `RapidOCR`, `spaCy en_core_web_sm` with full NER, `YuNet + SFace` biometric verification). Never keep or fall back to smaller/degraded models (`tiny`, `base.en`, `small.en`, `medium.en`) or silent heuristic downgrades.
8. **Standalone ~20-Minute Episode Renders Only (0% Single-Pass 2-Hour Renders)**: Never render a 2-hour marathon video in a single encoding pass. Always render each *Forensic Files* episode as an independent ~20-minute standalone master (`episodes/<EPISODE_ID>/video_xuat/Forensic_Files_<EPISODE_ID>_Remotion_NVENC.mp4`, `timescale=15360`, single continuous audio stream), and assemble 2-hour marathons exclusively via zero-reencode FFmpeg stream copy (`scripts/generate_2hour_marathon.py`).
9. **100% GPU Hardware Priority & Zero Desktop CPU Lag**: Prioritize GPU (`NVIDIA GeForce RTX 2060`) across all pipeline stages and prevent CPU saturation:
   - Video encoding MUST use `-c:v h264_nvenc -preset p4` (never `libx264`).
   - Remotion CLI MUST pass `--gl=angle --hardware-acceleration=if-possible --concurrency=2 --offthreadvideo-video-threads=2` and run with `BELOW_NORMAL_PRIORITY_CLASS` (`0x00004000`).
   - Faster-Whisper ASR MUST check `ctranslate2.get_cuda_device_count() > 0` to run on CUDA `float16` (`cpu_threads=2`).
   - RapidOCR MUST initialize with `RapidOCR(det_use_dml=True, cls_use_dml=True, rec_use_dml=True)` (`DmlExecutionProvider`), and PyTorch/OpenCV helpers MUST cap `torch.set_num_threads(2)` and `cv2.setNumThreads(2)`.
10. **100% Visual Episode Anonymity & Zero Cross-Episode Template Leaks**: Viewers must NEVER be able to identify which episode code (`S05E01`, `Season 5`, `Episode 1`), original broadcast brand (`Forensic Files`, `Medical Detectives`), or broadcast episode title (`Badge of Deceit`) is playing through any visual card, HUD, stamp, map, waveform, callout, highlight, or harvested broadcast title/credit frame (`zero_onscreen_episode_id_and_title_leak`). Every non-`S13E01` episode MUST render case-accurate dynamic geospatial vector maps (`dynamic_case_map_geometry_ok`) with `0` `S13E01` landmarks (`Rock River`, `Loves Park`, `Zullo Showroom`).

## Domain Rules & Progressive Disclosure Index
Detailed technical implementations are modularized under `.agents/rules/` and automatically loaded on demand:
- **`capcut_v4_timeline.md`**: Tracks V1..V4 layout, Conditional DAR framing, 3-stage pacing, alternating ~2.0%/s zoom.
- **`semantic_provenance_guardrails.md`**: Compound noun locks, ActionLevelVetoEngine, Safe Cold Open (<=24.5s), active speaker detector.
- **`youtube_competitor_packaging.md`**: High-CTR title formula, 1280x720 3-badge thumbnail, description, 22 competitor tags.
- **`uvr5_audio_broadcast_bed.md`**: UVR5 GPU vocal isolation (Kim_Vocal_2.onnx) & Constant Broadcast Bed (-11.5 dB, std < 1.0 dB).
- **`paula_zahn_marathon.md`**: Paula Zahn tail production, Ken Burns float32 loops, Virgin Pool anti-repeat ledger.
- **`episode_folder_taxonomy.md`**: Canonical 9-folder structure, minimum asset quotas, NTFS hardlinks.
- **`subagent_skills_taxonomy.md`**: 13 CLI skills across Subagents 0..5, root-cause diagnosis first, cross-episode generalization & dual-core namespace guardrails.
