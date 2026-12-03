---
description: Thirteen specialized CLI skills across Subagents 0..5, root-cause diagnosis first, cross-episode generalization, and dual-core namespace guardrails.
trigger: model_decision
globs: "**/.agents/skills/**"
---

# Subagent Skills Taxonomy & Diagnostic Protocols

Always enforce these architectural protocols when conducting subagent assignments, tool executions, or batch remediations:

## 8. Thirteen Specialized Subagent CLI Skills Across Subagents 0–5 (`.agents/skills/`)
Whenever acquiring upstream broadcast media, researching, harvesting, aligning audio/scripts, matching B-roll, building CapCut/Remotion drafts, or auditing episode deliverables, subagents **MUST** read and execute the bundled parameterized CLI scripts in the 13 specialized skills instead of writing ad-hoc scripts in `scratch/`:
- **Stage 0A / Upstream Closed-Loop Acquisition & Toolchain Diagnostics (`ClosedLoopAcquirerService` — Tự tải nguồn, Hồ sơ Web & Bù B-Roll)**:
  0. **`forensic-closed-loop-acquirer`** (`.agents/skills/forensic-closed-loop-acquirer/SKILL.md`, `scripts/verify_upstream_toolchain.py`, & `scripts/forensic_brain_cli.py acquire`):
     - Verifies and drives the 4-stage closed-loop upstream toolchain (`aria2c` 8x HTTP Range across `397/402` `EpisodeCatalog` + `yt-dlp` fallback for the `5` unhosted episodes, `trafilatura` whitelisted archival dossier/portrait enrichment, `PySceneDetect` `AdaptiveDetector` + 1990s cross-dissolve single-shot hygiene, and `Storyblocks MCP` + `imagehash` + `OpenCLIP ViT-B-32` + `Google SigLIP` GPU B-roll auto-top-up).
- **Subagent 1 (`CaseResearchService` — Hồ sơ & Ảnh thật vụ án)**:
  1. **`forensic-case-dossier-builder`** (`.agents/skills/forensic-case-dossier-builder/SKILL.md` & `scripts/build_and_verify_case_dossier.py`):
     - Builds, enriches, and audits `episodes/<EP>/ho_so_tai_lieu/case_dossier.json` (+ `.sha256`) with `0%` generic placeholders, `>= 5` `chronological_milestones`, and `negative_veto_profile` for `ActionLevelVetoEngine`.
  2. **`forensic-portrait-hunter`** (`.agents/skills/forensic-portrait-hunter/SKILL.md` & `scripts/hunt_and_verify_portraits.py`):
     - Hunts, extracts, crops to full-bleed `1920x1080` (`16:9`), and audits `>= 2–3` real human face portraits in `nan_nhan/` and `hung_thu/` from whitelisted archival portals + broadcast frame scanning (`pHash > 10`).
  3. **`forensic-portrait-enhancer`** (`.agents/skills/forensic-portrait-enhancer/SKILL.md` & `scripts/enhance_portraits_and_strip_wm.py`):
     - Audits and enhances portraits in `nan_nhan/` & `hung_thu/`, strips 100% of bottom-right Gemini `✦` watermarks via Telea inpainting, and renders `1280x720` `@AmericanMonster-h7y` 3-badge thumbnails.
  4. **`forensic-case-photo-harvester`** (`.agents/skills/forensic-case-photo-harvester/SKILL.md` & `scripts/audit_and_harvest_case_photos.py`):
     - Audits, deduplicates (MD5 + 64-bit pHash + `probe_*.jpg` cleanup), classifies `28–33` real `1920x1080` case photos across `boi_canh/` (`>= 6`), `chung_cu_phap_y/` (`>= 8`), `nhan_chung_dieu_tra/` (`>= 6`), `nan_nhan/` (`>= 2`), `hung_thu/` (`>= 2`), renders `_<ep>_case_assets_contact_sheet.jpg`, and syncs NTFS hardlinks.
- **Subagent 2 (`AudioScriptService` — Âm thanh, Lời thoại & Nhịp nhân chứng)**:
  5. **`forensic-audio-script-harmonizer`** (`.agents/skills/forensic-audio-script-harmonizer/SKILL.md` & `scripts/harmonize_audio_and_script.py`):
     - Probes stereo phase correlation & loudness (`audio_mastering_report.json`), verifies speech-pause alignment (`<= 0.35s`), classifies transcript/slots into 8 forensic speaker roles, and indexes Stage 3 (`>= 150.0s`) witness cutaway windows (`2.0s–4.0s`) into `witness_index.json`.
- **Subagent 3 (`FootageMatchingService` — Cold Open, Khớp B-Roll & Khoa học Pháp y)**:
  6. **`forensic-cold-open-extractor`** (`.agents/skills/forensic-cold-open-extractor/SKILL.md` & `scripts/extract_and_audit_cold_open.py`):
     - Scans, extracts, and audits `18–30` clean `1920x1080` (`16:9`) `COLD_OPEN_CASE_VIDEO` clips (`Tầng 2`, `[00:00..02:30]`) from Zone A (`<= 24.5s`) and Zone B (`>= intro_trim_sec`), enforcing 4-tier `ActiveSpeakerDetectorAdapter` veto and zero lower-third/subtitle text.
  7. **`forensic-broll-footage-matcher`** (`.agents/skills/forensic-broll-footage-matcher/SKILL.md` & `scripts/audit_and_match_broll_slots.py`):
     - Matches, repairs, and audits semantic `BROLL_VIDEO` (`Tầng 4`, `>= 150.0s`) and slot manifests (`0%` generic stock in `[00:00..02:30]`, Atomic Compound Noun Lock, `ActionLevelVetoEngine`, `0` intra-episode B-roll repeats, Stage 3 hold `>= 2.2s`, Act 3 hold `>= 3.8s`).
  8. **`forensic-domain-visual-harmonizer`** (`.agents/skills/forensic-domain-visual-harmonizer/SKILL.md` & `scripts/harmonize_visual_domain.py`):
     - Disambiguates polysemous forensic nouns (`tissue`, `plant`, `bank`, `cast`), audits cross-track `pHash` uniqueness across `Tầng 2..4`, and verifies `alpha == 1.0` (`visual_harmony_report.json`).
  9. **`forensic-specialized-science-resolver`** (`.agents/skills/forensic-specialized-science-resolver/SKILL.md` & `scripts/resolve_specialized_science_assets.py`):
     - Maps and audits `case_dossier.json` evidence items across the 6 specialized forensic science disciplines against `episodes/<EP>/chung_cu_phap_y/` (`>= 8` real `1920x1080` exhibits).
- **Subagent 4 (`CapCutCompositionService` — Dựng Draft CapCut V4 & Đóng gói YouTube)**:
  10. **`forensic-capcut-draft-builder`** (`.agents/skills/forensic-capcut-draft-builder/SKILL.md` & `scripts/build_and_export_capcut_draft.py`):
      - Builds, exports, and audits 4-layer CapCut PC `v140.0.0` drafts (`Tầng 1..4`) and generates complete `@AmericanMonster-h7y` YouTube Competitor Packaging (`youtube_packaging.json` + `1280x720` 3-badge thumbnail).
- **Subagent 5 (`AdversarialAuditService` — Kiểm định Đối kháng 8 Cổng & Binary Veto)**:
  11. **`forensic-adversarial-auditor`** (`.agents/skills/forensic-adversarial-auditor/SKILL.md` & `scripts/audit_episode_adversarial.py`):
      - Supreme Gatekeeper enforcing all 8 Quantitative Production Gates with Strict Binary Veto Authority, writing `quality_audit_report.json` + `.sha256`, `extended_8gate_audit_report.json`, and `remediation_tickets.json`.
  12. **`forensic-remotion-v5-winning-formula` & `forensic-remotion-brain` (`v6.5.0`)** (`.agents/skills/forensic-remotion-v5-winning-formula/SKILL.md`, `.agents/plugins/forensic-remotion-brain/skills/forensic-remotion-brain/SKILL.md`, & `scripts/forensic_brain_cli.py`):
      - End-to-end **Cross-Era Gold-Standard Reference (`S14E05` V5 Frozen + `S13E01` & `S05E01` V6.5 Gold-Standard Pre-Render Drafts)** orchestration (`>= 55%` motion video, `0` duplicate photos, `0` consecutive `>= 3` still runs, `100%` `PySceneDetect` + dissolve + `RapidOCR` title-card-vetoed single-shot Cold Open & Case Motion clips, `0` witness syllable splits, 2.5D `Depth-Anything-V2` parallax, `OpenCLIP + Google SigLIP` Top-6 picker & Storyblocks MCP auto-top-up, single-plane `0.0px` rotated-quad `RapidOCR` `documentHighlights` with `YuNet` portrait veto, dynamic OpenStreetMap vector `crime-scene-map` (`osm_case_map_builder.py`), `0%` on-screen episode-ID/brand/broadcast-title leaks, 48-bin `soundfile` `PCM_24` `forensic-waveform`, 5-cue Suno Sub-Bass DSP audio, `upgrade-v6` clean refresh, `<25ms` `probe_upstream_toolchain()`, and `Audience + 8/8 Adversarial + 10/10 V6` verification).

## 9. Root-Cause Diagnosis First Before Multi-Episode Draft Remediation
- When a defect is reported across multiple episodes or drafts (e.g., repeated intro clips, green/blue canvas exposure, audio glitches), **do not patch individual CapCut draft files ad-hoc first**.
- Always trace and diagnose the root cause across the upstream extraction, manifest generation, exporter, and audit scripts first, explain the exact mechanism to the user, upgrade the pipeline/auditor scripts so the bug cannot recur, and then batch-remediate and verify all affected episodes.

## 10. Maximum Quality & Accuracy First — Zero Degraded Fallback Models
- **Quality & Accuracy Over Speed**: Across all operations, scripts, and subagents, always prioritize maximum accuracy and output quality over execution speed. Never trade accuracy for throughput.
- **Proactive Hardware & Top-Tier Model Selection**: Always inspect native GPU capabilities (`nvidia-smi`, `ctranslate2.get_cuda_device_count()`, `onnxruntime.get_available_providers()`) upfront—never assume GPU is unavailable just because a CPU build of PyTorch is installed. Proactively use and recommend the highest-accuracy models supported by the hardware (`Faster-Whisper large-v3-turbo` on CUDA `float16` with `beam_size=5, word_timestamps=True, vad_filter=True`, `BAAI/bge-small-en-v1.5`, `RapidOCR`, `spaCy en_core_web_sm` with full NER, `YuNet + SFace`).
- **Strict Prohibition of Degraded/Fallback Models**: Never download, keep in `~/.cache/huggingface/hub`, or write `try/except` fallback branches to smaller/degraded models (`tiny`, `tiny.en`, `base`, `base.en`, `small`, `small.en`, `medium.en`) or silent heuristic downgrades. If a top-tier model fails to load, raise an explicit error and fix the environment rather than silently falling back to a lower-quality model.

## 11. Cross-Episode Skill Generalization & Dual-`core/` Python Namespace Guardrails
- **Zero Single-Episode Overfitting When Packaging Skills (`S14E05` V5 + `S13E01` & `S05E01` V6.5)**: Whenever distilling a reference episode into a reusable skill or CLI, explicitly parameterize and test across broadcast eras:
  1. `4:3` SD (`S01..S12`, `scale = 1.3347458`, `objectFit = "contain"`, `transY`-clamped `16:9` contain DAR crop, `S01..S06` intro dip-cluster `<= 75s`, Stage-2 backlit survivors vs vetoed paper composite sketches) vs `16:9` HD (`S14`, `scale = 1.0`, `objectFit = "cover"`).
  2. `29.97fps` (`30000/1001`) NTSC broadcast sources vs `30.000fps` (`30/1`) Remotion compositions (auto-conform to `30/1` CFR before minting `approval_token`).
  3. Multi-schema & `anonymous_collective` `case_dossier.json` (`Confidential Case Subjects`, `State v. <Perpetrator>`, city-level `osm_case_map_builder.py` Nominatim/Overpass vector `roadPaths`/`waterPaths`/`routePath`) + strict `0%` on-screen episode-ID/brand/broadcast-title or `S13E01` landmark (`ROCK RIVER`, `ZULLO SHOWROOM`) leaks.
  4. `24-bit PCM_24` WAV audio safety via `soundfile.SoundFile` (never `scipy.io.wavfile.read`), plus strict Node ESM Zod validation (`ForensicTimelineSchema.parse()`) verifying `enabled: true` and valid `stylePreset` across all `textLayers`.
  5. Direct CLI `sys.path[0]` repo-root injection (`if str(PKG_ROOT) not in sys.path: sys.path.insert(0, str(PKG_ROOT))`) at the top of every `scripts/*.py` CLI entrypoint.
- **Dual-`core/` Package Namespace & Static Source Hygiene Guardrail**: Both `<repo>/core/` and `<repo>/Forensic_Files_iOS27_App/core/` share the top-level package name `core`. Any script, test, **or sibling `<repo>/core/services/*.py` helper** that may run after `Forensic_Files_iOS27_App` is bound in `sys.modules["core"]` MUST resolve `<repo>/core/services/<mod>.py` via a `sys.modules`-cached `importlib.util.spec_from_file_location` loader, and MUST NOT wrap gate/veto imports in silent `except Exception: return False`. Never introduce the literal token `cv2.flip` inside `core/services/episode_v6_bootstrap.py` (`test_zero_cv2_flip_in_episode_v6_bootstrap`); use `np.ascontiguousarray(tile[:, ::-1, :])` strictly for read-only mirror-clone hashing.
