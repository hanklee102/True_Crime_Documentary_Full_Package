# Test Infrastructure & Strategy: 2-Hour True Crime Documentary Automated Pipeline

**Document Version**: 1.0.0-PROD  
**Target Platform**: Windows 11 Host, NVIDIA GeForce RTX 2060 GPU, Python 3.11 / 3.14, Node.js v26.13  
**Target Repository**: `d:\True_Crime_Documentary_Full_Package`  
**Governing Standards**: `docs/architecture_2hour_documentary_pipeline.md`, `PROJECT.md`, `audit_episode_adversarial.py` (8 Production Gates)

---

## 1. Architectural Overview & Test Philosophy

The automated 2-Hour True Crime Documentary Pipeline replaces legacy desktop GUI operations (CapCut PC) with a fully headless, code-first video production workflow based on **Remotion 4.0 + FFmpeg NVENC**.

The test infrastructure is designed following an **opaque-box 4-tier methodology**:
1. **Tier 1: Feature Coverage (Isolation)**: Verifies every feature from `PROJECT.md § Feature Inventory` in isolation against its interface contracts, data models, and CLI arguments.
2. **Tier 2: Boundary & Corner Cases**: Stresses boundary limits (e.g. 33.3ms duration drift tolerance, UTF-8 BOM demuxer traps, missing asset error cascades, loudness violations, and forbidden `--crf` flags).
3. **Tier 3: Cross-Feature Combinations**: Evaluates integrated behaviors across multiple components (e.g. Manifest compiler output synchronized with MCP inspection targets, mastered audio coupled with composition timing, and stream parity across Remotion, bridge bumpers, and Paula Zahn loops).
4. **Tier 4: Real-World Marathon Scenarios**: Validates end-to-end marathon timeline math (7,080s to 7,260s), FFMETADATA chapter mark generation, Virgin Pool anti-repeat ledger compliance, and the complete 8-Gate Adversarial Quality Certification.

---

## 2. Test Execution & Runner Commands

### Running the Full Suite
```bash
python -m pytest tests/test_2hour_marathon_pipeline.py -v
```

### Running Specific Tiers
```bash
# Tier 1: Feature Coverage
python -m pytest tests/test_2hour_marathon_pipeline.py -k "TestTier1FeatureCoverage" -v

# Tier 2: Boundary & Corner Cases
python -m pytest tests/test_2hour_marathon_pipeline.py -k "TestTier2BoundaryAndCornerCases" -v

# Tier 3: Cross-Feature Combinations
python -m pytest tests/test_2hour_marathon_pipeline.py -k "TestTier3CrossFeatureCombinations" -v

# Tier 4: Real-World Marathon Scenarios
python -m pytest tests/test_2hour_marathon_pipeline.py -k "TestTier4RealWorldMarathonScenarios" -v
```

---

## 3. Feature Coverage Mapping Matrix

| Feature ID | Feature Name | Test Name | Verification Focus |
|:---|:---|:---|:---|
| **F1** | Remotion Studio Core Mounting | `test_feature01_remotion_studio_core_mounting` | `MEDIA_BUCKETS.episodes` mounted in `core_editor.mjs` |
| **F2** | MCP Server stdio Proxy Fix | `test_feature02_mcp_server_stdio_proxy_contract` | HTTP proxy to `:3123` preventing bundler stdout leaks |
| **F3** | Remotion Schema Alignment | `test_feature03_remotion_schema_alignment_contract` | `MainTrackSchema` accepts `audioSrc`, `transX`, `transY` |
| **F4** | Universal Manifest Compiler | `test_feature04_universal_manifest_compiler_contract` | Microsecond translation, 4-track z-layering, Ken Burns zoom rates |
| **F5** | Teaser Hook 25s Restoration | `test_feature05_teaser_hook_25s_restoration_contract` | 3-tier engine, exact 25.0s structure & continuous intervals |
| **F6** | Unified Audio Mastering DSP | `test_feature06_unified_audio_mastering_dsp_contract` | EBU R128 (-14.5 LUFS, TP <= -2.5 dBTP), slew limiter (2.70 dB/180ms) |
| **F7** | Audio Mastering Output & Diagnostics | `test_feature07_audio_mastering_output_and_diagnostics` | 48kHz 24-bit stereo WAV, `audio_mastering_report.json` schema |
| **F8** | Automated MCP Frame Inspection Client | `test_feature08_automated_mcp_frame_inspection_client` | Target timestamps `[5.0, 15.0, 45.0, 120.0, 430.0s]`, preview contract |
| **F9** | Remotion Timeline Audit Adapter | `test_feature09_remotion_timeline_audit_adapter` | Remotion timeline JSON evaluated against Gates 2, 3, 5, 6 |
| **F10** | Headless GPU NVENC Renderer | `test_feature10_headless_nvenc_renderer_parameters` | `--codec=h264`, `--hardware-acceleration=if-possible`, rejection of `--crf` |
| **F11** | Standalone S14E05 Video Output | `test_feature11_standalone_video_output_contract` | 1080p, 30fps, timescale 15360, High@L4.0, AAC 48k stereo @ 192kbps |
| **F12** | Dynamic Bridge Bumper Generator | `test_feature12_dynamic_bridge_bumper_generator` | 5.0s duration, 40->120Hz sub-bass riser, active hook overlap |
| **F13** | 2-Hour Marathon Stream-Copy Assembler | `test_feature13_marathon_stream_copy_assembler` | Concat demuxer with `-avoid_negative_ts make_zero -fflags +genpts -c copy` |
| **F14** | YouTube Competitor Packaging & Thumbnail | `test_feature14_youtube_competitor_packaging` | High-CTR title (80-88 chars, 0 death emojis), 22 tags, 1280x720 3-badge thumbnail |
| **F15** | 8-Gate Adversarial Quality Certification | `test_feature15_8_gate_adversarial_quality_certification` | All 8 production gates PASS, SHA-256 seal verification |

---

## 4. Invariants & Boundary Validations

1. **Duration Drift Invariant**:
   - Tolerance: $|t_{\text{audio}} - t_{\text{video}}| \le 0.033\text{ s}$ (1 frame at 30 fps).
   - Any drift $> 0.033\text{ s}$ is detected and rejected by `test_duration_drift_tolerance_boundary_rejects_exceeding_33ms`.
2. **UTF-8 BOM Prevention**:
   - Concat manifests must not start with `\xEF\xBB\xBF`. Validated by `test_utf8_bom_prevention_in_concat_manifest`.
3. **EBU R128 Loudness Limits**:
   - Integrated Loudness: $-14.5 \pm 0.5\text{ LUFS}$.
   - True Peak: $\le -2.50\text{ dBTP}$ (preventing lossy AAC inter-sample clipping).
   - Loudness Range: $LRA \le 11.0\text{ LU}$.
   - Tested by `test_audio_loudness_violation_detection`.
4. **CRF Flag Prohibition**:
   - `--crf` disables NVENC and causes silent fallback to CPU `libx264`.
   - Tested by `test_crf_flag_ban_enforcement`.
5. **Virgin Pool Anti-Repeat Policy**:
   - Managed via `output_paula_zahn_tail/paula_zahn_usage_ledger.json`.
   - Tested by `test_virgin_pool_anti_repeat_ledger_compliance`.

---

## 5. Test Suite Metrics

- **Total Test Cases**: 30 tests
- **Execution Time**: ~0.09s (hermetic, deterministic, no network calls)
- **Exit Status**: 30 Passed / 0 Failed
