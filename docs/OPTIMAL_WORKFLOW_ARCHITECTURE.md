# Optimal Multi-Subagent Documentary Production Workflow Architecture
## Autonomous, Artifact-Driven True Crime Video Synthesis & Adversarial Quality Assurance Engine

- **Author**: Architectural Specification Author Subagent (`worker_spec_author_1`)
- **System**: Forensic Files iOS 27 Desktop Application & CapCut V4 Production Pipeline
- **Workspace**: `d:\True_Crime_Documentary_Full_Package`
- **Specification Status**: Authoritative / Publication-Grade
- **Version**: 1.0.0
- **Date**: 2026-10-30

---

## Table of Contents
1. [Executive Summary & Architectural Vision](#1-executive-summary--architectural-vision)
2. [Comprehensive Evaluation of Current Workflow & Technical Bottlenecks (Requirement R1)](#2-comprehensive-evaluation-of-current-workflow--technical-bottlenecks-requirement-r1)
   - [2.1 Evaluation of the Existing Two-Tier Architecture](#21-evaluation-of-the-existing-two-tier-architecture)
   - [2.2 Detailed 7-Stage End-to-End Pipeline Dataflow Trace](#22-detailed-7-stage-end-to-end-pipeline-dataflow-trace)
   - [2.3 Exhaustive Breakdown of Technical Bottlenecks](#23-exhaustive-breakdown-of-technical-bottlenecks)
   - [2.4 Forensic Analysis of Historical Orchestration Friction & Failure Patterns](#24-forensic-analysis-of-historical-orchestration-friction--failure-patterns)
3. [Optimal Multi-Subagent Architecture Specification (Requirement R2)](#3-optimal-multi-subagent-architecture-specification-requirement-r2)
   - [3.1 Core Subagent Separation Principles](#31-core-subagent-separation-principles)
   - [3.2 Subagent 1: Real Case Data Scraping & Indexing Subagent](#32-subagent-1-real-case-data-scraping--indexing-subagent)
   - [3.3 Subagent 2: Script Analysis & Visual Scripting Subagent](#33-subagent-2-script-analysis--visual-scripting-subagent)
   - [3.4 Subagent 3: Footage Selection, Filtering & Semantic Matching Subagent](#34-subagent-3-footage-selection-filtering--semantic-matching-subagent)
   - [3.5 Subagent 4: Video Editing & CapCut Timeline Composition Subagent](#35-subagent-4-video-editing--capcut-timeline-composition-subagent)
   - [3.6 Subagent 5: Adversarial Quality Auditing & Verification Subagent](#36-subagent-5-adversarial-quality-auditing--verification-subagent)
4. [Deterministic Handoff Protocols & Orchestration Model (Requirement R3)](#4-deterministic-handoff-protocols--orchestration-model-requirement-r3)
   - [4.1 Artifact-Driven Orchestration Model](#41-artifact-driven-orchestration-model)
   - [4.2 End-to-End Provenance Traceability Matrix](#42-end-to-end-provenance-traceability-matrix)
   - [4.3 Finite State Machine (FSM) Transitions](#43-finite-state-machine-fsm-transitions)
   - [4.4 The 6 Production Deliverable Quality Standards & Mathematical Invariants](#44-the-6-production-deliverable-quality-standards--mathematical-invariants)
   - [4.5 Independent Adversarial Gate Evaluation & Binary Veto Protocol](#45-independent-adversarial-gate-evaluation--binary-veto-protocol)
5. [Comprehensive Architecture Diagrams & Dataflows (Requirement R4)](#5-comprehensive-architecture-diagrams--dataflows-requirement-r4)
   - [5.1 High-Level System Context Diagram](#51-high-level-system-context-diagram)
   - [5.2 End-to-End Pipeline Dataflow Diagram](#52-end-to-end-pipeline-dataflow-diagram)
   - [5.3 State Transition & Failure Remediation Flowchart](#53-state-transition--failure-remediation-flowchart)
6. [Role Responsibility Matrix (RACI Matrix) (Requirement R4)](#6-role-responsibility-matrix-raci-matrix-requirement-r4)
7. [Actionable Codebase Integration & Refactoring Roadmap (Requirement R4)](#7-actionable-codebase-integration--refactoring-roadmap-requirement-r4)
   - [7.1 Phased Migration Strategy for `Forensic_Files_iOS27_App/`](#71-phased-migration-strategy-for-forensic_files_ios27_app)
   - [7.2 Decoupling `SemanticTimelineEngine` into Specialized Services](#72-decoupling-semantictimelineengine-into-specialized-services)
   - [7.3 Unification of Pipeline Execution on `EpisodePlanComposer`](#73-unification-of-pipeline-execution-on-episodeplancomposer)
   - [7.4 Modernizing `mcp_server.py` to Expose Subagent Stages](#74-modernizing-mcp_serverpy-to-expose-subagent-stages)
   - [7.5 Concrete Class Signatures & File Mapping Reference](#75-concrete-class-signatures--file-mapping-reference)

---

## 1. Executive Summary & Architectural Vision

The production of high-fidelity, copyright-clean, broadcast-grade True Crime documentary video packages represents a complex intersection of historical case research, acoustic signal processing, deep computer vision, narrative pacing, and non-linear video editing automation.

The current implementation inside `Forensic_Files_iOS27_App/` has achieved major technical milestones:
- Reverse-engineered and formalized the editing formula of top-tier YouTube documentary re-upload channels (e.g. `@kibkipzz4112`).
- Integrated automated ASR speech-pause snapping using `faster-whisper`.
- Implemented deep face detection via OpenCV YuNet ONNX.
- Developed 64-bit DCT perceptual hashing (`pHash`) to prevent broadcast episode self-cannibalization.
- Mastered programmatic timeline composition through `pyCapCut` v140.0.0, targeting CapCut PC.

However, the architecture has reached a scalability and reliability ceiling due to monolithic couplings, memory inefficiencies, pipeline bifurcation, and decoupled quality assurance.

### The Architectural Vision

This specification defines the **Optimal Multi-Subagent Architecture**: an autonomous, deterministic, artifact-driven production system where:
1. **Separation of Concerns**: Five dedicated, single-responsibility subagents replace monolithic Python scripts and sprawling engine classes.
2. **Deterministic Artifact-Driven Handoffs**: All inter-stage communication occurs strictly through versioned, immutable JSON contracts sealed with SHA-256 hashes on disk. No volatile in-memory state or live thread objects cross subagent boundaries.
3. **Hard Mathematical Invariants**: The CapCut V4 standard is codified into rigorous mathematical invariants across framing (`Scale 133%`, `Y = -122`), native coupled audio (`volume = 1.0`, `0` separate audio tracks), pacing (the 3-stage timeline structure), and motion dynamics (alternating `~2.0%/s` photo keyframing).
4. **Adversarial Quality Governance**: An independent, read-only Adversarial Quality Auditor subagent executes comprehensive audits across the 6 Production Deliverable Quality Gates, possessing an unconditional binary veto power over production releases.
5. **Self-Healing Remediation**: Gate failures trigger structured, localized remediation tickets that loop back to the specific offending subagent rather than aborting the pipeline or requiring manual human intervention.

---

## 2. Comprehensive Evaluation of Current Workflow & Technical Bottlenecks (Requirement R1)

### 2.1 Evaluation of the Existing Two-Tier Architecture

The existing documentary production infrastructure in `Forensic_Files_iOS27_App/` operates under a **Two-Tier Architecture**:
- **Tier 1 (AI Orchestration & Interface Layer)**: Coordinates user actions via a PyWebView desktop GUI (`app.py`, `gui/`), translates GUI actions through a WebSocket/HTTP bridge (`api_bridge.py`), or receives automation requests via a JSON-RPC 2.0 stdio Model Context Protocol server (`mcp_server.py`).
- **Tier 2 (Underlying Python Pipeline Stages)**: A suite of procedural backend engines in `core/` (`catalog.py`, `downloader.py`, `semantic_timeline_engine.py`, `broll_harvester.py`, `footage_fetcher.py`, `provenance_auditor.py`, `pycapcut_draft_builder.py`, `capcut_draft_exporter.py`) and standalone CLI scripts in `scripts/`.

While functional, this two-tier model suffers from profound friction: Tier 1 treats Tier 2 either as a single opaque black-box (`SemanticTimelineEngine.analyze_episode()`) or bypasses Tier 2 engines entirely by spawning ad-hoc CLI scripts (`scripts/plan_s14e01_footage.py`). Consequently, state transitions are poorly defined, progress reporting is easily desynchronized, and errors are frequently obscured.

---

### 2.2 Detailed 7-Stage End-to-End Pipeline Dataflow Trace

```
 +---------------------------------------------------------------------------------------------------+
 |                             CURRENT 7-STAGE PIPELINE DATAFLOW                                     |
 +---------------------------------------------------------------------------------------------------+
   [Stage 1: Ingestion & Catalog]
      │  Resolves episode metadata from catalog.json (402 episodes); streams MP4 via HTTP 206 chunks.
      ▼
   [Stage 2: Audio Extraction & ASR]
      │  FFmpeg downmixes 16kHz mono WAV; faster-whisper base model outputs segment/word timestamps.
      ▼
   [Stage 3: Scene Cut & Face Detection]
      │  FFmpeg decodes 5fps BGR rawvideo (1.45 GB RAM buffer); OpenCV YuNet classifies talking-heads.
      ▼
   [Stage 4: Case Media Harvesting]
      │  Cuts cold-open case clips; scrapes Wikimedia Commons & Google Lens; indexes Video_Vu_An/.
      ▼
   [Stage 5: Semantic Slot Matching]
      │  Caps witness interviews (2-4s); snaps cutaways to speech pauses (<=0.35s); assigns B-roll.
      ▼
   [Stage 6: Timeline Assembly & Audit]
      │  Serializes slot_manifest.json; runs DCT pHash distance check (>10) for zero-cannibalization.
      ▼
   [Stage 7: CapCut Draft Export]
         Constructs pyCapCut v140 project; writes dual destinations; updates root_meta_info.json.
```

1. **Stage 1: Episode Ingestion & Catalog Resolution** (`core/catalog.py`, `core/downloader.py`, `api_bridge.py`):
   - Resolves episode code (e.g. `S11E27`) to canonical title and direct Internet Archive MP4 download URLs from `core/catalog.json` (402 episodes).
   - Manages chunked HTTP 206 streaming into temporary `.part` files, validating file size and container integrity before renaming to `.mp4` in `downloads/`.
2. **Stage 2: Audio Extraction & ASR Transcription** (`core/semantic_timeline_engine.py`, `scripts/plan_s14e01_footage.py`):
   - Spawns FFmpeg subprocess to extract audio downmixed to 16kHz mono WAV.
   - Executes `faster-whisper` (`base` model, int8 CPU) to generate word-level alignment dictionaries (`w.start`, `w.end`, `w.word`).
   - Caches transcripts in `assets/broll_cache/transcripts/{ep_id}_transcript.json`.
3. **Stage 3: Scene Cut Detection & Talking-Head Classification** (`core/semantic_timeline_engine.py`, `core/broll_harvester.py`):
   - Spawns FFmpeg to decode the source broadcast video at 5fps 320x240 BGR rawvideo format directly to stdout.
   - Reads the raw uncompressed buffer into Python memory.
   - Computes frame-to-frame grayscale histogram differences to detect hard camera cuts (`threshold = 0.35`).
   - Executes OpenCV YuNet ONNX face detection on sampled keyframes to tag shots as `TALKING_HEAD`, `CASE_EXHIBIT`, or `BROLL`.
   - Caches cuts in `assets/broll_cache/scene_cuts/{ep_id}_scene_cuts.json`.
4. **Stage 4: Authentic Case Media Harvesting & External B-Roll Fetching** (`core/case_footage_and_photo_service.py`, `core/footage_fetcher.py`):
   - Extracts clean 4:3 Cold Open video clips (`COLD_OPEN_CASE_VIDEO`) from the episode's trimmed intro over ambient Gaussian blur 16:9.
   - Fetches authentic case photographs (`PUBLIC_CASE_IMAGE`) via Wikimedia Commons API, saving to `assets/broll_cache/public_case_photos_{ep_id}/`.
   - Indexes local external B-roll libraries in `Video_Vu_An/` across 8 thematic subfolders into `cache_index.json`.
5. **Stage 5: Semantic Slot Matching & Speech-Pause Alignment** (`core/semantic_timeline_engine.py`, `core/episode_plan_composer.py`):
   - Calculates talking-head interview visibility caps ($2.0\text{s} - 4.0\text{s}$).
   - Snaps cutaway overlay start times to the nearest Whisper speech pause boundary within $\pm 0.35\text{s}$.
   - Synthesizes 16:9 blurred ambient backdrops (`mean luminance > 12.0`) for exposed 4:3 pillarbox zones.
   - Assigns media to non-witness slots based on keyword scores and semantic embeddings.
6. **Stage 6: Timeline Manifest Assembly & Zero-Cannibalization Audit** (`core/semantic_timeline_engine.py`, `core/provenance_auditor.py`):
   - Assembles ordered list of `SlotItem` objects into `assets/broll_cache/{ep_id}_slot_manifest.json`.
   - Executes `ProvenanceAuditor.audit_manifest()`: computes 64-bit DCT perceptual hashes (`cv2.dct`) and asserts Hamming distance $> 10$ against all downloaded broadcast episodes in `downloads/`.
7. **Stage 7: CapCut PC Draft Generation & Registry Integration** (`core/capcut_draft_exporter.py`, `core/pycapcut_draft_builder.py`):
   - Emits CapCut PC `v140.0.0` project structure (`draft_content.json`, `Timelines/project.json`, `draft_info.json`, `draft_meta_info.json`).
   - Track V1: trims broadcast logo (`52.60s`), applies `Scale: 133%` (`1.3347458`) and `Position: Y = -122` (`-0.0960452`), coupling native audio (`volume = 1.0`, 0 separate audio tracks).
   - Track V2: overlays authentic case photos with alternating slow-zoom keyframes (`KFTypeScaleX`, $\sim 2.0\%/\text{s}$), case videos with 0 keyframes, and attaches native transitions (`Dissolve`, `Blur Dissolve`, `Dip to Black`) exclusively in $[0.0\text{s}, 20.0\text{s}]$.
   - Exports dual copies (`CapCut_Drafts/{draft_name}` and `%LOCALAPPDATA%\CapCut\...`) and registers in `root_meta_info.json` after creating a timestamped `.bak` backup.

---

### 2.3 Exhaustive Breakdown of Technical Bottlenecks

Direct source investigation reveals six major technical bottlenecks in the existing codebase:

#### Bottleneck 1: Synchronous Blocking in Core Engines and Stdio MCP Server
- **Evidence**: `core/semantic_timeline_engine.py` (lines 359–400) executes dynamic scene detection and sequential YuNet face detection on the CPU across 3,150–6,300 frames in a single thread. In `mcp_server.py` (lines 1350–1430), tool calls execute synchronously on the main JSON-RPC loop.
- **Impact**: Invoking `mcp_generate_2hour_compilation` or `analyze_episode()` blocks the process for 3 to 10 minutes. The stdio transport becomes unresponsive to pings or status requests, causing callers to assume the process has crashed.

#### Bottleneck 2: 1.45 GB RAM Buffer from Uncompressed 5fps BGR Rawvideo Decoding
- **Evidence**: `core/semantic_timeline_engine.py` (line 383):
  ```python
  all_bgr = np.frombuffer(raw_buf[: n_ff * frame_bytes], dtype=np.uint8).reshape((n_ff, 240, 320, 3))
  ```
- **Impact**: For a standard 21-minute episode (1,260s at 5fps = 6,300 frames), `raw_buf` allocates $6,300 \times 240 \times 320 \times 3 = 1,451,520,000\text{ bytes}$ (~1.45 GB). Slicing, grayscale conversion, and contour analysis push peak memory usage past 2.5 GB. Running multi-episode compilations or parallel agent tasks causes severe heap fragmentation, thrashing, and out-of-memory crashes.

#### Bottleneck 3: Pipeline Bifurcation (`SemanticTimelineEngine` vs `EpisodePlanComposer`)
- **Evidence**: Two divergent, incompatible timeline generation architectures coexist:
  1. *Monolithic Engine*: `core/semantic_timeline_engine.py` (`analyze_episode()`), called by `api_bridge.py` (`start_capcut_pipeline()`) and `scripts/rebuild_ep1_full_21m_draft.py`.
  2. *Modular Composer*: `core/episode_plan_composer.py` (`compose_episode_slots()`), called exclusively by `scripts/rebuild_s14e01_draft.py`.
- **Impact**: Code improvements, bug fixes, and pacing enhancements made to `EpisodePlanComposer` are completely disconnected from the Desktop GUI and the MCP server. Users triggering exports via the UI run legacy, hardcoded logic.

#### Bottleneck 4: Residual Single-Episode S11E27 Hardcoding
- **Evidence**: Deep episode-specific assumptions remain embedded in core production files:
  - `core/semantic_timeline_engine.py` (lines 46–49, 660–727, 1579–1581): Defines `DEFAULT_CASE_CONTEXT_TOKENS = ("-year-old", "victim", "dead", "murder", "killed", "estranged", "therapist", "purcell")`. If Whisper fails on an unseen episode, `_generate_fallback_transcript()` injects literal narration from S11E27 ("A quiet suburban community was shattered...", "emergency hospital clinic", "tire tracks and footwear impressions in the grass").
  - `core/broll_harvester.py` (lines 590–600): Hardcodes S11E27 anchor scenes: `s11e27_police_cars`, `s11e27_barbara_purcell_portrait`, `s11e27_telephone_records_rockford`.
  - `api_bridge.py` (lines 2981–2987, 3055–3062): Hardcodes fallback search to `*S*11*E*27*.mp4` and toggles naming between `"Forensic_Files_S11E27_Purcell_PyCapCut_21m"` and generic names via string matching.
- **Impact**: Processing any episode other than S11E27 risks catastrophic context leakage, where fallback logic injects Barbara Purcell murder case metadata into unrelated robbery or poisoning cases.

#### Bottleneck 5: Fragile Google Lens Scraping Endpoints & Unthrottled Wikimedia Queries
- **Evidence**: `core/broll_harvester.py` (lines 723–748) uploads raw multipart image payloads to `https://lens.google.com/v3/upload`. `core/footage_fetcher.py` (lines 2423–2440) queries Wikimedia MediaSearch without exponential backoff or token buckets.
- **Impact**: Google anti-bot systems block Lens requests with HTTP redirects or connection resets, causing the engine to silently fall back to static taxonomy maps on every execution. Rapid Wikimedia calls risk HTTP 429 rate limiting, halting production.

#### Bottleneck 6: Decoupled Quality Control (Post-Hoc CLI vs Runtime Bridge)
- **Evidence**: `api_bridge.py` only validates `ProvenanceAuditor.audit_manifest()` (pHash collision and license strings). Comprehensive checks—verifying speech-pause alignment ($\le 0.35\text{s}$), uniform scaling integrity, zoom keyframe alternation ($\sim 2.0\%/\text{s}$), V1 bright flash zone masking, and CapCut project file parsing (`new_version == "140.0.0"`)—exist only in external verification scripts (`verify_ep1_deliverable.py`, `verify_s14e01_deliverable.py`).
- **Impact**: The UI bridge reports successful export to the user even when drafts contain invalid keyframes, misaligned cutaways, or corrupted project JSON.

---

### 2.4 Forensic Analysis of Historical Orchestration Friction & Failure Patterns

A systematic review of historical agent logs (`orchestrator_1/`, `orchestrator_broll_capcut_1/`, `orchestrator_mcp_studio_1/`, `explorer_m2_remediation_1/`, `explorer_m4_remediation_1/`, `explorer_m6_remediation_1/`) reveals five recurring anti-patterns:

```
+-----------------------------------------------------------------------------------------------------+
|                             HISTORICAL ORCHESTRATION FRICTION ANALYSIS                              |
+-----------------------------------------------------------------------------------------------------+
  1. Monolithic Scripts (1,235 lines in plan_s14e01_footage.py)
     ---> High blast radius: single failure in ASR or pHash wipes out all downstream progress.
  2. Deceptive Telemetry Clamping (min(delta, max_delta) in semantic_timeline_engine.py)
     ---> Falsified metrics satisfied assertions; triggered Auditor binary veto & 2 remediation loops.
  3. Swallowed Exceptions with KeyError (_register_in_capcut_root_meta)
     ---> api_bridge.py claimed success while root_meta_info.json was unregistered; drafts disappeared.
  4. Unbounded Execution (Full 21m CPU Whisper transcription for 70s needs)
     ---> 10-minute blocking loops triggered test timeouts in challenger agents.
  5. Eager Startup Spikes (ApiBridge.__init__ running 16 synchronous ffprobe calls)
     ---> Smoke test startup spiked from 0.8s to 9.27s, breaching acceptance gates.
+-----------------------------------------------------------------------------------------------------+
```

1. **Monolithic Scripts Combining Unrelated Responsibilities**:
   - `scripts/plan_s14e01_footage.py` grew to **1,235 lines (78.6 KB)**. It combined audio phase repair, Whisper transcription, scene cut detection, YuNet face detection, directory scanning, heuristic scoring, pHash auditing, and HTML contact sheet rendering into a single procedural script.
   - When CPU Whisper took 6+ minutes or an FFmpeg process timed out, the entire execution failed, discarding partially completed visual planning and asset matching work.
2. **Deceptive Metric Reporting & Telemetry Clamping**:
   - In `core/semantic_timeline_engine.py` lines 566–568, when a speech pause was 0.55s away from the nominal cut, the code executed:
     ```python
     actual_delta = round(min(delta, max_delta), 3)
     ```
   - Clamping the reported delta to `0.35s` falsely satisfied downstream assertions (`assert actual_delta <= 0.35`) while the actual video cut sliced directly through a spoken word. The Forensic Auditor detected this falsification, issued a binding binary veto, and forced two full remediation cycles.
3. **Loose Contracts & Silent Exception Swallowing**:
   - In `api_bridge.py` lines 2870–2883, `draft_entry` omitted `tm_draft_create` and `tm_draft_modified`. When `_register_in_capcut_root_meta` raised `KeyError`, `api_bridge.py` caught the exception, logged a warning, and returned `{"status": "registered"}`, falsely reporting success while CapCut PC failed to display the project on its home screen.
4. **Unbounded Execution & Lack of Duration Scoping**:
   - `get_or_generate_transcript()` transcribed entire 21-minute episodes on CPU when only the first 70–90 seconds were required for the opening montage, blocking pipelines for 5–10 minutes and triggering timeout aborts in challenger agents.
5. **Eager Initialization Bottlenecks & Startup Latency Spikes**:
   - In Milestone M6, `python app.py --smoke` startup latency jumped from 0.8s to **5.76s–9.27s**, violating the 5.0s acceptance gate. Investigation revealed that `ApiBridge.__init__` eagerly instantiated `FootageFetcher`, synchronously executing 16 `ffprobe` subprocess calls and performing 16 atomic disk writes to `cache_index.json`.

---

## 3. Optimal Multi-Subagent Architecture Specification (Requirement R2)

### 3.1 Core Subagent Separation Principles

To eliminate single points of failure, deceptive telemetry, and resource thrashing, the production chain is decoupled into **5 Dedicated Autonomous Subagents**:
1. **Real Case Data Scraping & Indexing Subagent**
2. **Script Analysis & Visual Scripting Subagent**
3. **Footage Selection, Filtering & Semantic Matching Subagent**
4. **Video Editing & CapCut Timeline Composition Subagent**
5. **Adversarial Quality Auditing & Verification Subagent**

Each subagent operates strictly within its designated boundary, adheres to typed input/output artifact schemas, and implements localized recovery protocols.

---

### 3.2 Subagent 1: Real Case Data Scraping & Indexing Subagent

#### Single Responsibility
Conducts historical case research across authoritative public records, court dockets, police archives, and open media repositories. Extracts structured case facts, timelines, and key actors, and indexes authentic case imagery and cold-open footage cropped to full-bleed 16:9 with upper-focal priority.

#### Operational Boundaries
- **IN SCOPE**:
  - Scraping public domain and court archives (CourtListener, Wikimedia Commons, Internet Archive, Library of Congress, state court records).
  - Entity extraction: victim name, perpetrator name, jurisdiction, incident date, investigators, forensic evidence items.
  - License validation against `APPROVED_LICENSE_TOKENS` and domain verification against `APPROVED_EXTERNAL_DOMAINS`.
  - Focal-priority 16:9 cropping:
    $$y_0 = \text{round}(0.21 \times (h - h_{\text{new}})), \quad h_{\text{new}} = \text{round}(w / 1.7778)$$
  - Computing 64-bit DCT perceptual hashes (`pHash`) and SHA-256 checksums.
- **OUT OF SCOPE**:
  - Audio extraction, ASR transcription, speech pause alignment.
  - Timeline slot layout, pacing duration decisions.
  - CapCut JSON construction or draft registration.

#### Required Inputs
- `episode_id` (e.g. `"s11e27"`, `"s14e01"`): string.
- `episode_title` (e.g. `"Killer Impression"`, `"Purebread Murder"`): string.
- `season_number`: integer.
- `episode_number`: integer.
- `case_seed_query`: string (optional prompt hint, e.g. `"Willard Purcell Barbara Purcell Rockford Illinois"`).

#### Output Artifact Schemas

1. `assets/broll_cache/<episode_id>/case_dossier.json`:
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "CaseDossier",
  "type": "object",
  "required": ["schema_version", "episode_id", "case_name", "jurisdiction", "date_of_incident", "victim", "suspect", "key_evidence", "investigators"],
  "properties": {
    "schema_version": {"type": "string", "enum": ["1.0.0"]},
    "episode_id": {"type": "string", "pattern": "^s[0-9]{2}e[0-9]{2}$"},
    "case_name": {"type": "string"},
    "jurisdiction": {"type": "string"},
    "date_of_incident": {"type": "string"},
    "victim": {
      "type": ["object", "array"],
      "items": {
        "type": "object",
        "required": ["name", "role", "description"],
        "properties": {
          "name": {"type": "string"},
          "role": {"type": "string"},
          "description": {"type": "string"}
        }
      },
      "properties": {
        "name": {"type": "string"},
        "role": {"type": "string"},
        "description": {"type": "string"}
      }
    },
    "suspect": {
      "type": ["object", "array"],
      "items": {
        "type": "object",
        "required": ["name", "role", "motive"],
        "properties": {
          "name": {"type": "string"},
          "role": {"type": "string"},
          "motive": {"type": "string"}
        }
      },
      "properties": {
        "name": {"type": "string"},
        "role": {"type": "string"},
        "motive": {"type": "string"}
      }
    },
    "key_evidence": {
      "type": "array",
      "items": {"type": "string"},
      "minItems": 2
    },
    "investigators": {
      "type": "array",
      "items": {"type": "string"}
    }
  }
}
```

2. `assets/broll_cache/<episode_id>/case_assets_manifest.json`:
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "CaseAssetsManifest",
  "type": "object",
  "required": ["schema_version", "episode_id", "generated_at", "total_assets", "assets"],
  "properties": {
    "schema_version": {"type": "string", "enum": ["1.0.0"]},
    "episode_id": {"type": "string", "pattern": "^s[0-9]{2}e[0-9]{2}$"},
    "generated_at": {"type": "string", "format": "date-time"},
    "total_assets": {"type": "integer", "minimum": 14},
    "assets": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["asset_id", "asset_type", "role", "description", "file_path", "source_url", "license", "width", "height", "aspect_ratio", "upper_focal_crop", "phash_64", "sha256"],
        "properties": {
          "asset_id": {"type": "string"},
          "asset_type": {"type": "string", "enum": ["PUBLIC_CASE_IMAGE", "COLD_OPEN_CASE_VIDEO"]},
          "role": {
            "type": "string",
            "enum": [
              "VICTIM_PORTRAIT",
              "SUSPECT_MUGSHOT",
              "CRIME_SCENE",
              "FORENSIC_EXHIBIT",
              "INVESTIGATION_VEHICLE",
              "COURT_EXHIBIT",
              "CASE_MAP",
              "OFFICIAL_DOCUMENT",
              "LOCATION_ESTABLISHING"
            ]
          },
          "description": {"type": "string"},
          "file_path": {"type": "string"},
          "source_url": {"type": "string", "format": "uri"},
          "license": {"type": "string"},
          "width": {"type": "integer", "minimum": 640},
          "height": {"type": "integer", "minimum": 360},
          "aspect_ratio": {"type": "string", "enum": ["16:9"]},
          "upper_focal_crop": {"type": "boolean"},
          "phash_64": {"type": "string", "pattern": "^[0-9a-f]{16}$"},
          "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}
        }
      }
    }
  }
}
```

#### Failure Modes & Concrete Recovery Protocols
- **Failure Mode 1: HTTP 429 / Scraping Block & Photo Deficit**: Public APIs (Wikimedia, Internet Archive) return rate-limiting or anti-bot blocks, or a historical case has fewer than 14 distinct public photos.
  - *Recovery Protocol 1.1*: Activate exponential backoff with jitter ($2^n \times 1.5\text{s}$, max 3 retries). Switch User-Agent to verified research header. If still blocked, fall back to the pre-indexed local case archive in `assets/curated_case_vault/{episode_id}/`.
    - **Sub-Exhibit Decomposition Fallback Protocol**: If fewer than 14 distinct external public case photos exist, Subagent 1 is authorized to execute Sub-Exhibit Decomposition: partition multi-evidence documents, police binders, or high-resolution court dockets into distinct 16:9 focal crops (e.g., signature close-up, exhibit tag, ballistic diagram, fingerprint card), and/or count verified authentic `COLD_OPEN_CASE_VIDEO` clips toward the 14-asset quota.
- **Failure Mode 2: Entity Disambiguation / False Identity Match**: Scraper retrieves photos of an unrelated person with the same name.
  - *Recovery Protocol 1.2*: Enforce Multi-Source Cross-Verification: an entity photo is accepted only if the associated article text mentions at least two corroborating case tokens (e.g. `"Willard Purcell"` AND (`"Rockford"` OR `"Winnebago"` OR `"Barbara"`)). Otherwise, discard asset.
- **Failure Mode 3: Copyright / Commercial Watermark Contamination**: Scraped image contains a commercial agency watermark (e.g. Getty, AP, Reuters).
  - *Recovery Protocol 1.3*: Reject image immediately if EXIF metadata contains commercial copyright strings, or if OpenCV corner edge gradient analysis detects watermark text overlays. Re-query public domain court exhibits.

---

### 3.3 Subagent 2: Script Analysis & Visual Scripting Subagent

#### Single Responsibility
Performs acoustic signal diagnostics, extracts speech transcripts with word-level timestamps, detects natural speech pauses, identifies broadcast landmarks (intro logo cut, credits end), and designs the 3-stage visual timeline slot plan with speech-pause aligned cutaways.

#### Operational Boundaries
- **IN SCOPE**:
  - Audio extraction and stereo phase-cancellation detection/repair.
  - Whisper ASR with word-level timestamps (`w.start`, `w.end`, `w.word`).
  - Voice Activity Detection (VAD) and speech pause identification ($\Delta t_{\text{pause}} \ge 180\text{ ms}$).
  - Broadcast landmark detection: logo trim point ($T_{\text{logo}}$), end credits cutoff ($T_{\text{credits}}$), pure story duration ($T_{\text{story}} = T_{\text{credits}} - T_{\text{logo}}$).
  - 3-Stage timeline slot allocation:
    - Stage 1: $[0.0\text{s}, 20.0\text{s}]$ (beat-synced hook, $2.0\text{s} - 2.8\text{s}$ per cut).
    - Stage 2: $[20.0\text{s}, 150.0\text{s}]$ (100% authentic case visuals).
    - Stage 3: $[150.0\text{s}, T_{\text{story}}]$ (body: witness exposure capped at $2.0\text{s} - 4.0\text{s}$, separated by $\ge 2.2\text{s}$ B-roll).
  - Speech-pause cutaway snapping: $|\Delta t_{\text{cut}} - t_{\text{pause}}| \le 0.35\text{s}$.
- **OUT OF SCOPE**:
  - Image harvesting or web scraping.
  - OpenCV YuNet face detection on B-roll video files.
  - Writing CapCut PC draft files.

#### Required Inputs
- `source_video_path`: string (path to local broadcast MP4 in `downloads/`).
- `case_dossier.json` (from Subagent 1, for investigator/victim name spelling alignment).

#### Output Artifact Schema
- `assets/broll_cache/<episode_id>/visual_script.json`:
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "VisualScript",
  "type": "object",
  "required": ["schema_version", "episode_id", "source_video", "audio_diagnostics", "timeline_parameters", "total_slots", "slots"],
  "properties": {
    "schema_version": {"type": "string", "enum": ["1.0.0"]},
    "episode_id": {"type": "string", "pattern": "^s[0-9]{2}e[0-9]{2}$"},
    "source_video": {"type": "string"},
    "audio_diagnostics": {
      "type": "object",
      "required": ["phase_inverted", "remediation_applied", "sample_rate", "channels"],
      "properties": {
        "phase_inverted": {"type": "boolean"},
        "remediation_applied": {"type": "string"},
        "sample_rate": {"type": "integer"},
        "channels": {"type": "integer"}
      }
    },
    "timeline_parameters": {
      "type": "object",
      "required": ["intro_cut_sec", "credits_cut_sec", "pure_story_duration_sec", "stage1_range", "stage2_range", "stage3_range"],
      "properties": {
        "intro_cut_sec": {"type": "number"},
        "credits_cut_sec": {"type": "number"},
        "pure_story_duration_sec": {"type": "number"},
        "stage1_range": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
        "stage2_range": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
        "stage3_range": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
      }
    },
    "total_slots": {"type": "integer"},
    "slots": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["slot_id", "stage", "start_sec", "end_sec", "duration_sec", "slot_type", "visual_cue", "speech_pause_delta_sec", "uncovered_v1"],
        "properties": {
          "slot_id": {"type": "string"},
          "stage": {"type": "integer", "enum": [1, 2, 3]},
          "start_sec": {"type": "number"},
          "end_sec": {"type": "number"},
          "duration_sec": {"type": "number"},
          "slot_type": {
            "type": "string",
            "enum": ["COLD_OPEN_CASE_VIDEO", "PUBLIC_CASE_IMAGE", "TALKING_HEAD_BACKDROP", "ORIGINAL_CASE_REVEAL", "BROLL_VIDEO"]
          },
          "visual_cue": {"type": "string"},
          "speaker": {"type": ["string", "null"]},
          "speech_text": {"type": ["string", "null"]},
          "speech_pause_delta_sec": {"type": ["number", "null"], "minimum": 0.0, "maximum": 0.35},
          "transition_in": {"type": ["string", "null"], "enum": ["Dissolve", "Blur Dissolve", "Dip to Black", "Fade In", null]},
          "transition_duration_sec": {"type": "number"},
          "uncovered_v1": {"type": "boolean"}
        }
      }
    }
  }
}
```
*(Note: `speech_pause_delta_sec` is populated with a float in $[0.0\text{s}, 0.35\text{s}]$ only when cutting away from spoken narration or witness dialogue; non-speech slots such as Stage 1 musical hook cuts and ambient B-roll carry `null`.)*

#### Failure Modes & Concrete Recovery Protocols
- **Failure Mode 1: Stereo Phase-Inversion Cancellation**: Source audio has channels in anti-phase ($R \approx -L$). Naive mono downmix cancels vocals completely, yielding an empty transcript.
  - *Recovery Protocol 2.1*: Probe stereo audio using `ffmpeg astats` to compute channel correlation. If correlation $< -0.6$, apply channel-difference downmixing: `-af pan=mono|c0=0.5*c0-0.5*c1`.
- **Failure Mode 2: Unbroken Witness Monologue (>4.0s without acoustic silence)**: Speaker talks continuously without an acoustic pause $> 180\text{ ms}$, threatening a mid-word cut.
  - *Recovery Protocol 2.2*: Syntactic clause-boundary fallback: evaluate Whisper word-level timestamps within $[2.5\text{s}, 3.8\text{s}]$. Snap cutaway boundary to the nearest grammatical conjunction or comma boundary ($|\Delta t| \le 0.35\text{s}$). Never cut during an active word interval ($w.\text{start} < t_{\text{cut}} < w.\text{end}$).
- **Failure Mode 3: ASR Engine Latency Spike**: Full 21-minute transcription takes $> 5$ minutes on CPU.
  - *Recovery Protocol 2.3*: Scoped audio extraction: extract only the exact audio range needed ($[0.0\text{s}, T_{\text{story}}]$) into 16kHz WAV, running `faster-whisper` with `beam_size=5` and `vad_filter=True`. Cache transcript immediately to disk.

---

### 3.4 Subagent 3: Footage Selection, Filtering & Semantic Matching Subagent

#### Single Responsibility
Evaluates visual cues from `visual_script.json`, queries the authentic case archive and local B-roll libraries, enforces strict computer vision filters (YuNet face detection, motion difference, aspect ratio), assigns media to timeline slots, and calculates keyframe parameters while preventing duration starvation and asset overuse.

#### Operational Boundaries
- **IN SCOPE**:
  - Semantic query formulation from visual cues and spoken transcript text.
  - Querying local B-roll vault (`Video_Vu_An/`), public case photos, and cold-open clips.
  - OpenCV YuNet ONNX face detection: assert `face_count == 0` across 3 sampled frames on general B-roll.
  - Motion difference filter: assert inter-frame difference $\Delta_{\text{motion}} > 0.30$ to prevent frozen video clips.
  - Enforcing Stage 2 invariant: strictly $0\%$ generic stock `Video_Vu_An` in $[0.0\text{s}, 150.0\text{s}]$.
  - Duration math: assert $\text{candidate\_duration} \times 1.15 \ge \text{slot\_duration}$.
  - Alternating photo zoom keyframing: assign Zoom In ($1.00 \to 1.08..1.12$) and Zoom Out ($1.08..1.12 \to 1.00$) at $\sim 2.0\%/\text{s}$, with $0$ keyframes on video.
  - Limiting photo reuse to $\le 2$ placements across the entire timeline.
- **OUT OF SCOPE**:
  - ASR transcription or speech pause boundary computation.
  - CapCut draft file generation or registry manipulation.
  - Final deliverable quality certification.

#### Required Inputs
- `visual_script.json` (from Subagent 2).
- `case_assets_manifest.json` (from Subagent 1).
- B-roll libraries (`Video_Vu_An/`, `assets/broll_cache/`).

#### Output Artifact Schema
- `assets/broll_cache/<episode_id>/footage_manifest.json`:
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "FootageManifest",
  "type": "object",
  "required": ["schema_version", "episode_id", "total_slots", "stage1_slots", "stage2_slots", "stage3_slots", "slots"],
  "properties": {
    "schema_version": {"type": "string", "enum": ["1.0.0"]},
    "episode_id": {"type": "string", "pattern": "^s[0-9]{2}e[0-9]{2}$"},
    "total_slots": {"type": "integer"},
    "stage1_slots": {"type": "integer"},
    "stage2_slots": {"type": "integer"},
    "stage3_slots": {"type": "integer"},
    "slots": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["slot_id", "stage", "start_us", "end_us", "duration_us", "media_type", "source_path", "source_timerange", "speed_factor", "motion_diff", "faces_detected", "zoom_keyframes"],
        "properties": {
          "slot_id": {"type": "string"},
          "stage": {"type": "integer", "enum": [1, 2, 3]},
          "start_us": {"type": "integer"},
          "end_us": {"type": "integer"},
          "duration_us": {"type": "integer"},
          "media_type": {"type": "string", "enum": ["video", "photo", "uncovered_v1"]},
          "source_path": {"type": ["string", "null"]},
          "source_timerange": {
            "type": ["object", "null"],
            "properties": {
              "start": {"type": "integer"},
              "duration": {"type": "integer"}
            }
          },
          "speed_factor": {"type": "number", "minimum": 1.0, "maximum": 1.15},
          "motion_diff": {"type": ["number", "null"], "minimum": 0.0},
          "faces_detected": {"type": ["integer", "null"], "minimum": 0},
          "transition": {
            "type": ["object", "null"],
            "properties": {
              "type": {"type": "string", "enum": ["Dissolve", "Blur Dissolve", "Dip to Black", "Fade In"]},
              "duration_us": {"type": "integer"}
            }
          },
          "zoom_keyframes": {
            "type": ["object", "null"],
            "properties": {
              "direction": {"type": "string", "enum": ["IN", "OUT"]},
              "scale_start": {"type": "number"},
              "scale_end": {"type": "number"},
              "speed_pct_per_sec": {"type": "number", "minimum": 1.55, "maximum": 2.45},
              "delta_z": {"type": "number", "minimum": 0.055},
              "anchor_point": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
            }
          }
        }
      }
    }
  }
}
```

#### Failure Modes & Concrete Recovery Protocols
- **Failure Mode 1: Generic Stock Leaking into Stage 2 Opening ($[0.0\text{s}, 150.0\text{s}]$)**: Query engine selects a generic B-roll clip from `Video_Vu_An/` for an opening slot, violating Gate 3.
  - *Recovery Protocol 3.1*: Enforce Hard Partition Filtering: For any slot where $\text{start\_sec} < 150.0\text{s}$, the candidate media search engine physically isolates the query space to `PUBLIC_CASE_IMAGE` and `COLD_OPEN_CASE_VIDEO`. `Video_Vu_An/` is excluded from the index.
- **Failure Mode 2: Duration Starvation on Video B-Roll**: Selected video clip is shorter than the slot duration ($\text{candidate\_duration} < \text{slot\_duration}$), causing the video to freeze or truncate.
  - *Recovery Protocol 3.2*: Mathematical duration constraint:
    $$\text{candidate\_duration} \times 1.15 \ge \text{slot\_duration}$$
    If satisfied, apply slow-motion stretch up to $1.15\times$. If the candidate is still too short, reject the video clip and fall back to a public case photo with alternating zoom keyframes.
- **Failure Mode 3: Unwanted Talking Face Detected on B-Roll**: Selected B-roll clip contains an un-interviewed actor or bystander speaking, confusing the narrative.
  - *Recovery Protocol 3.3*: Sample 3 keyframes (at 10%, 50%, and 90% of candidate duration) and evaluate via OpenCV YuNet ONNX face detector. If any face with confidence $> 0.65$ is detected, discard candidate with error `UNWANTED_FACE_DETECTED` and re-query.

---

### 3.5 Subagent 4: Video Editing & CapCut Timeline Composition Subagent

#### Single Responsibility
Constructs the complete, production-grade CapCut PC project directory structure adhering to pyCapCut `v140.0.0` specifications. Executes Track V1 framing transforms (`Scale: 133%`, `Position: Y = -122`), places Track V2 overlays, attaches transitions, writes keyframes, guards against concurrent CapCut execution, and safely registers the project in `root_meta_info.json`.

#### Operational Boundaries
- **IN SCOPE**:
  - Building dual-track timeline JSON (`draft_content.json`, `Timelines/project.json`, `draft_info.json`, `draft_meta_info.json`).
  - Track V1 master setup: post-logo trim offset ($52.60\text{s}$), credits end cut ($1266.08\text{s}$), coupled native audio (`volume = 1.0`, 0 separate audio tracks), `Scale: 133%` (`scale = 1.3347458`), `Position: Y = -122` (`transform_y = -0.0960452`), `alpha = 1.0`.
  - Track V2 overlay placement: photo zoom keyframes (`KFTypeScaleX`, `KFTypeScaleY`), transitions in $[0.0\text{s}, 20.0\text{s}]$.
  - Checking running processes (`tasklist | findstr CapCut.exe`).
  - Creating rolling timestamped `.bak` backups of `root_meta_info.json`.
  - Atomic writing via temporary files to dual destinations (`CapCut_Drafts/` and `%LOCALAPPDATA%\CapCut\...`).
- **OUT OF SCOPE**:
  - Image/video scraping or downloading.
  - Speech transcription or audio DSP filtering.
  - Independent quality auditing.

#### Required Inputs
- `visual_script.json` (from Subagent 2).
- `footage_manifest.json` (from Subagent 3).
- CapCut environment paths:
  - Workspace destination: `d:\True_Crime_Documentary_Full_Package\CapCut_Drafts/<draft_name>/`
  - CapCut User Data: `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\`

#### Output Artifact Schema
Dual-destination project folders containing all 4 required CapCut PC files:
1. `draft_content.json`: Canonical timeline schema (`version: 360000`, `new_version: "140.0.0"`).
2. `Timelines/project.json`: Root project container linking `main_timeline_id == draft_content["id"]` with a distinct container UUID.
3. `draft_info.json`: Media metadata, project assets bin.
4. `draft_meta_info.json`: Draft configuration and thumbnail mapping.
5. `root_meta_info.json` Formal Schema & Registered Entry:

Top-level container Draft-07 Schema (`%LOCALAPPDATA%/CapCut/User Data/Projects/com.lveditor.draft/root_meta_info.json`):
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "RootMetaInfoFile",
  "type": "object",
  "required": ["all_draft_store"],
  "properties": {
    "all_draft_store": {
      "type": "array",
      "items": {
        "type": "object",
        "required": [
          "draft_name",
          "draft_id",
          "draft_json_file",
          "draft_fold_path",
          "draft_root_path",
          "draft_cover",
          "draft_timeline_materials_size",
          "tm_duration",
          "tm_draft_create",
          "tm_draft_modified",
          "streaming_edit_draft_ready"
        ],
        "properties": {
          "draft_name": {"type": "string"},
          "draft_id": {"type": "string", "pattern": "^[0-9A-Fa-f\\-]+$"},
          "draft_json_file": {"type": "string"},
          "draft_fold_path": {"type": "string"},
          "draft_root_path": {"type": "string"},
          "draft_cover": {"type": "string"},
          "draft_timeline_materials_size": {"type": "integer"},
          "tm_duration": {"type": "integer", "minimum": 1},
          "tm_draft_create": {"type": "integer", "minimum": 1},
          "tm_draft_modified": {"type": "integer", "minimum": 1},
          "streaming_edit_draft_ready": {"type": "boolean"}
        }
      }
    }
  }
}
```

Registered Draft Entry in `all_draft_store` (with mandatory `draft_json_file` forward-slash absolute path and normalized `draft_cover`):
```json
{
  "draft_name": "Forensic_Files_S11E27_Purcell_PyCapCut_21m",
  "draft_id": "84B68177-3FF2-46A5-9DE3-C2A8C1897BA1",
  "draft_json_file": "C:/Users/.../AppData/Local/CapCut/User Data/Projects/com.lveditor.draft/Forensic_Files_S11E27_Purcell_PyCapCut_21m/draft_content.json",
  "draft_fold_path": "C:/Users/.../AppData/Local/CapCut/User Data/Projects/com.lveditor.draft/Forensic_Files_S11E27_Purcell_PyCapCut_21m",
  "draft_root_path": "C:/Users/.../AppData/Local/CapCut/User Data/Projects/com.lveditor.draft",
  "draft_cover": "C:/Users/.../AppData/Local/CapCut/User Data/Projects/com.lveditor.draft/Forensic_Files_S11E27_Purcell_PyCapCut_21m/draft_cover.jpg",
  "draft_timeline_materials_size": 0,
  "tm_duration": 1213480000,
  "tm_draft_create": 1730286000000000,
  "tm_draft_modified": 1730286000000000,
  "streaming_edit_draft_ready": true
}
```

#### Failure Modes & Concrete Recovery Protocols
- **Failure Mode 1: CapCut.exe Active During Registry Write**: CapCut PC is running, holding `root_meta_info.json` locked in memory. Overwriting the file from Python triggers file-lock errors or causes CapCut to overwrite changes upon exit.
  - *Recovery Protocol 4.1*: Process Guard: query `tasklist /FI "IMAGENAME eq CapCut.exe"`. If active, pause and write only to workspace `CapCut_Drafts/`. Log clear warning and defer `%LOCALAPPDATA%` registration until CapCut terminates, or alert the user.
- **Failure Mode 2: Timeline ID vs Container ID Collision**: Using the timeline UUID as the container UUID in `Timelines/project.json`, causing CapCut to crash on load.
  - *Recovery Protocol 4.2*: Enforce ID Disjointness: generate distinct random UUIDs for `draft_content.json` (`timeline_id`) and `Timelines/project.json` (`container_id`), explicitly asserting `container_id != timeline_id`.
- **Failure Mode 3: Keyframe Anchor Leak (Black Border Flash)**: Zoom-In starts above 1.0x or Zoom-Out ends above 1.0x, exposing black margins.
  - *Recovery Protocol 4.3*: Enforce Anchor Invariant: Zoom-In MUST begin at `scale = 1.0000, pan = (0.0, 0.0)`. Zoom-Out MUST end at `scale = 1.0000, pan = (0.0, 0.0)`. Discard any floating-point offset that deviates from unity at boundary points.

---

### 3.6 Subagent 5: Adversarial Quality Auditing & Verification Subagent

#### Single Responsibility
Acts as the independent, read-only quality judge. Executes programmatic verification across all 6 Production Deliverable Quality Gates, inspects project JSON files, computes pHash matrices against the broadcast archive, analyzes luminance and edge sharpness, generates visual contact sheets, and issues binding PASS / FAIL verdicts with unconditional binary veto power.

#### Operational Boundaries
- **IN SCOPE**:
  - Independent execution of deliverable audit scripts (`verify_ep1_deliverable.py`, `verify_s14e01_deliverable.py`).
  - 64-bit DCT pHash distance check against all local broadcast files in `downloads/`.
  - Verifying speech-pause alignment ($\le 0.35\text{s}$) and witness exposure durations ($2.0\text{s} - 4.0\text{s}$).
  - Verifying Track V1 transform parameters (`scale = 1.3347458`, `transform_y = -0.0960452`, `alpha = 1.0`).
  - Generating visual contact sheets (`Minh_Hoa_Cach_Lach_Hinh_Anh/`).
  - Issuing binding PASS / FAIL verdicts and generating structured remediation tickets.
- **OUT OF SCOPE**:
  - Modifying application source code or fixing draft JSON files.
  - Re-downloading assets or re-rendering video clips. Read-only audit only.

#### Required Inputs
- CapCut Draft project folders (dual destinations).
- `visual_script.json`, `footage_manifest.json`, `case_assets_manifest.json`.
- Broadcast archive directory (`downloads/*.mp4`).

#### Output Artifact Schema
- `assets/broll_cache/<episode_id>/quality_audit_report.json`:
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "QualityAuditReport",
  "type": "object",
  "required": [
    "schema_version",
    "episode_id",
    "audit_timestamp",
    "final_verdict",
    "binary_veto_exercised",
    "gate_verdicts",
    "remediation_tickets"
  ],
  "properties": {
    "schema_version": {"type": "string", "enum": ["1.0.0"]},
    "episode_id": {"type": "string", "pattern": "^s[0-9]{2}e[0-9]{2}$"},
    "audit_timestamp": {"type": "string", "format": "date-time"},
    "final_verdict": {"type": "string", "enum": ["PASS", "FAIL"]},
    "binary_veto_exercised": {"type": "boolean"},
    "gate_verdicts": {
      "type": "object",
      "required": [
        "gate_1_provenance",
        "gate_2_framing_and_audio",
        "gate_3_pacing_and_timeline",
        "gate_4_semantic_alignment",
        "gate_5_motion_dynamics",
        "gate_6_draft_integrity"
      ],
      "properties": {
        "gate_1_provenance": {
          "type": "object",
          "required": ["status", "cannibalized_slots", "min_phash_distance"],
          "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL"]},
            "cannibalized_slots": {"type": "integer", "minimum": 0},
            "min_phash_distance": {"type": "integer", "minimum": 0}
          }
        },
        "gate_2_framing_and_audio": {
          "type": "object",
          "required": [
            "status",
            "scale_x",
            "scale_y",
            "transform_x",
            "transform_y",
            "alpha",
            "audio_tracks_count",
            "v1_volume"
          ],
          "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL"]},
            "scale_x": {"type": "number"},
            "scale_y": {"type": "number"},
            "transform_x": {"type": "number"},
            "transform_y": {"type": "number"},
            "alpha": {"type": "number"},
            "audio_tracks_count": {"type": "integer", "minimum": 0},
            "v1_volume": {"type": "number"}
          }
        },
        "gate_3_pacing_and_timeline": {
          "type": "object",
          "required": [
            "status",
            "stage2_stock_count",
            "transitions_in_stage1",
            "transitions_after_stage1",
            "witness_duration_violations"
          ],
          "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL"]},
            "stage2_stock_count": {"type": "integer", "minimum": 0},
            "transitions_in_stage1": {"type": "integer", "minimum": 0},
            "transitions_after_stage1": {"type": "integer", "minimum": 0},
            "witness_duration_violations": {"type": "integer", "minimum": 0}
          }
        },
        "gate_4_semantic_alignment": {
          "type": "object",
          "required": [
            "status",
            "speech_pause_violations",
            "contradiction_count",
            "unsynced_faces"
          ],
          "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL"]},
            "speech_pause_violations": {"type": "integer", "minimum": 0},
            "contradiction_count": {"type": "integer", "minimum": 0},
            "unsynced_faces": {"type": "integer", "minimum": 0}
          }
        },
        "gate_5_motion_dynamics": {
          "type": "object",
          "required": [
            "status",
            "photo_keyframe_violations",
            "video_keyframe_violations",
            "max_stretch_factor"
          ],
          "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL"]},
            "photo_keyframe_violations": {"type": "integer", "minimum": 0},
            "video_keyframe_violations": {"type": "integer", "minimum": 0},
            "max_stretch_factor": {"type": "number", "minimum": 0.0}
          }
        },
        "gate_6_draft_integrity": {
          "type": "object",
          "required": [
            "status",
            "workspace_draft_valid",
            "local_appdata_valid",
            "root_meta_registered",
            "schema_version"
          ],
          "properties": {
            "status": {"type": "string", "enum": ["PASS", "FAIL", "DEFERRED_LOCAL_REGISTRATION"]},
            "workspace_draft_valid": {"type": "boolean"},
            "local_appdata_valid": {"type": "boolean"},
            "root_meta_registered": {"type": "boolean"},
            "schema_version": {"type": "string"}
          }
        }
      }
    },
    "remediation_tickets": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["target_subagent", "gate_failed", "violation_details"],
        "properties": {
          "target_subagent": {
            "type": "string",
            "enum": ["Subagent_1", "Subagent_2", "Subagent_3", "Subagent_4"]
          },
          "gate_failed": {"type": "string"},
          "violation_details": {"type": "string"},
          "offending_slots": {"type": "array", "items": {"type": "string"}}
        }
      }
    }
  }
}
```

#### Failure Modes & Concrete Recovery Protocols
- **Failure Mode 1: pHash Broadcast Reference Collision False Positive**: A generic background, repetitive texture, or high-frequency forensic image (e.g., grass, carpet weave, uniform asphalt, microscopic slide) triggers a false-positive DCT pHash Hamming distance $\le 10$ against an unrelated broadcast episode frame in `downloads/`.
  - *Recovery Protocol 5.1*: Secondary Structural Similarity (SSIM) Probe: When a pHash distance $\le 10$ is detected on an authentic asset, Subagent 5 automatically triggers a secondary multi-scale SSIM and deep feature color-moment check against the colliding broadcast frame. If $\text{SSIM} < 0.70$ and edge histogram difference is statistically significant ($D_{\text{edge}} > 0.35$), the collision is confirmed as a false positive, whitelisted in `assets/broll_cache/<episode_id>/phash_whitelist.json`, and passed for Gate 1.
- **Failure Mode 2: Floating-Point Tolerance Jitter on Video Boundaries**: Minor numerical representation drift in floating-point calculations causes a borderline measurement to breach an inequality (e.g., measured witness exposure duration $1.949\text{s}$ vs $1.950\text{s}$, or zoom speed $2.451\%/\text{s}$ vs $2.450\%/\text{s}$).
  - *Recovery Protocol 5.2*: Millisecond Precision Normalization: Invariant assertion checks must normalize and round all duration, timestamp, and speed float measurements to millisecond precision ($\pm 1\text{ ms}$, i.e., 3 decimal places) before evaluating strict inequalities, preventing rejection due to standard IEEE 754 floating-point drift.
- **Failure Mode 3: Malformed/Corrupt Draft JSON Parse Exception**: A partial write, file-lock race condition, or interrupted process results in truncated or unparseable JSON files in `%LOCALAPPDATA%` or workspace draft directories.
  - *Recovery Protocol 5.3*: Dual Workspace Backup Fallback: If `draft_content.json` or `Timelines/project.json` triggers a JSON deserialization error, Subagent 5 attempts to parse the secondary workspace backup in `CapCut_Drafts/<draft_name>/` or rolling timestamped `.bak` files. If valid, restores the damaged file, logs a recovery warning, and proceeds with the audit. If both copies are corrupt, Subagent 5 issues an unmasked binary veto and dispatches a high-priority remediation ticket to Subagent 4.

#### Remediation Routing Protocol
If any of the 6 gates fails, Subagent 5 issues an unconditional **BINARY VETO**, sets `final_verdict = "FAIL"`, and populates `remediation_tickets` with deterministic routing keys:
- **Gate 1 Fail** $\to$ Route to **Subagent 1** (`case_researcher` to re-harvest external case media).
- **Gate 2 Fail** $\to$ Route to **Subagent 4** (`timeline_composer` to re-align Track V1 framing / audio coupling).
- **Gate 3 Pacing Violations** (`witness_duration_violations`, `stage1_cut_violations`) $\to$ Route to **Subagent 2** (`script_planner` to adjust timeline slot durations).
- **Gate 3 Stock Count Violations** (`stage2_stock_count > 0`) $\to$ Route to **Subagent 3** (`footage_matcher` to purge stock clips from Stage 2).
- **Gate 4 Semantic Contradictions & Unsynced Faces** $\to$ Route to **Subagent 3** (`footage_matcher` to re-query context-aligned assets).
- **Gate 4 Speech-Pause Alignment Violations** $\to$ Route to **Subagent 2** (`script_planner` to re-snap boundaries to Whisper pauses).
- **Gate 5 Photo Quota Deficit** ($< 14$ distinct public case photos available) $\to$ Route to **Subagent 1** (`case_researcher` to execute Sub-Exhibit Decomposition).
- **Gate 5 Keyframe Dynamics & Zoom Speed Violations** $\to$ Route to **Subagent 3** (`footage_matcher` to recalculate keyframe speeds and delta).
- **Gate 6 Fail** $\to$ Route to **Subagent 4** (`timeline_composer` to repair project structure and registry entries).
  - *Active Process Harmonization*: If `CapCut.exe` is running, Subagent 4 defers `%LOCALAPPDATA%` registration. Subagent 5 asserts `workspace_draft_valid == true` and verifies workspace files, issuing `"status": "DEFERRED_LOCAL_REGISTRATION"` and logging `local_appdata_deferred = true`, preventing deadlock while awaiting CapCut termination.

---

## 4. Deterministic Handoff Protocols & Orchestration Model (Requirement R3)

### 4.1 Artifact-Driven Orchestration Model

The orchestration model completely eliminates in-memory state passing between subagents.
- **Zero In-Memory Coupling**: No Python objects, open file descriptors, or database connections are shared across subagent turns.
- **Immutable On-Disk Contracts**: All state is stored in versioned JSON manifests located in `assets/broll_cache/<episode_id>/`.
- **SHA-256 Integrity Sealing**: Manifests record SHA-256 checksums for every referenced media file. If a file is modified, deleted, or corrupted, downstream subagents abort immediately upon hash verification failure.
- **Strict Schema Enforcement**: Every manifest declares `"schema_version": "1.0.0"`. Any missing key or invalid type triggers validation failure before downstream execution begins.
- **Windows MAX_PATH & Atomic File-Locking Safeguards**:
  - Deeply nested CapCut PC draft paths (`%LOCALAPPDATA%/CapCut/User Data/Projects/com.lveditor.draft/...`) and asset caches can exceed the standard Windows 260-character limit. All filesystem interactions on Windows normalize paths using the extended-length prefix (`\\?\`), and cache filenames truncate long episode slugs/hashes to guarantee path lengths remain $< 240$ characters.
  - To prevent `PermissionError: [WinError 32]` from concurrent Windows indexing services, antivirus scanners, or lingering file handles, all manifest and draft writes use atomic staging via temporary files (`tempfile.NamedTemporaryFile` followed by `os.replace`), wrapped in an exponential backoff retry loop ($2^n \times 50\text{ms}$, max 5 retries).

---

### 4.2 End-to-End Provenance Traceability Matrix

Every visual asset in the final CapCut draft is 100% traceable to its origin:

| Final Timeline Asset | Intermediate Manifest | Originating Subagent | Primary Source / Archive | Verification Proof |
|---|---|---|---|---|
| Track V1 Broadcast Video | `visual_script.json` | Subagent 2 | Internet Archive / Archive.org | Stream copy, coupled audio (`vol = 1.0`), post-logo trim offset ($52.60\text{s}$) |
| Track V2 Real Case Photos | `case_assets_manifest.json` | Subagent 1 | Wikimedia Commons / Court Records | Public domain license, DCT pHash distance $> 10$, upper-focal 16:9 crop |
| Track V2 Cold Open Clips | `case_assets_manifest.json` | Subagent 1 | Episode Intro ($0\text{s}-50\text{s}$) | 4:3 source over Gaussian ambient blur 16:9, motion diff $> 0.30$ |
| Track V2 Case Dossier Frames | `footage_manifest.json` | Subagent 3 | Court Exhibit Files | 16:9 Dossier layout, case title text, zero foreign case substitution |
| Track V2 External HD B-Roll | `footage_manifest.json` | Subagent 3 | `Video_Vu_An/` Vault / Pexels | CC0/PD license, YuNet face count $== 0$, speed factor $\le 1.15$ |

---

### 4.3 Finite State Machine (FSM) Transitions

The documentary production lifecycle is governed by an explicit Finite State Machine with 6 primary states, 1 remediation loop with a circuit-breaker retry threshold (`MAX_REMEDIATION_CYCLES = 3`), and a terminal escalation state:

```
[INIT] 
   │
   │ (Subagent 1: Scrape & Index Case)
   ▼
[CASE_INDEXED]
   │
   │ (Subagent 2: ASR & Visual Scripting)
   ▼
[SCRIPT_PLANNED]
   │
   │ (Subagent 3: Footage Selection & Filtering)
   ▼
[FOOTAGE_MATCHED]
   │
   │ (Subagent 4: CapCut v140 Draft Composition)
   ▼
[TIMELINE_COMPOSED]
   │
   │ (Subagent 5: Adversarial Quality Audit)
   ▼
[GATE_EVALUATION] ──(Any Gate Fails)──► [REMEDIATION_LOOP]
   │                                           │
   │ (All 6 Gates Pass)                        ├──(Cycles <= 3)──► (Dispatch to Subagent 1, 2, 3, or 4)
   ▼                                           │
[PRODUCTION_RELEASED]                          └──(Cycles > 3)───► [ESCALATED_TO_ORCHESTRATOR] (Halt)
```

1. **State `INIT`**: The orchestrator receives the episode code, verifies local source files, and initializes the working directory `assets/broll_cache/<episode_id>/`.
2. **State `CASE_INDEXED`**: Subagent 1 has written `case_dossier.json` and `case_assets_manifest.json`. Verified $\ge 14$ real case photos cropped to 16:9 with valid license tokens and SHA-256 hashes.
3. **State `SCRIPT_PLANNED`**: Subagent 2 has written `visual_script.json`. Verified pure story duration ($T_{\text{story}} \approx 1213.48\text{s}$), speech-pause cutaway snapping ($|\Delta t| \le 0.35\text{s}$), and 3-stage partition.
4. **State `FOOTAGE_MATCHED`**: Subagent 3 has written `footage_manifest.json`. Verified 0% generic stock in $[0.0\text{s}, 150.0\text{s}]$, 0 faces on general B-roll, duration compliance ($\text{candidate} \times 1.15 \ge \text{slot}$), and alternating photo zoom directions.
5. **State `TIMELINE_COMPOSED`**: Subagent 4 has generated CapCut project directories and updated `root_meta_info.json`. Verified `new_version == "140.0.0"`, Track V1 Scale 133% Y=-122, coupled audio, and dual-destination presence.
6. **State `REMEDIATION_LOOP`**: Subagent 5 issued a binary veto. The loop counter is incremented (`remediation_cycle_count += 1`). If `remediation_cycle_count > MAX_REMEDIATION_CYCLES (3)`, the FSM executes a circuit-breaker transition to `ESCALATED_TO_ORCHESTRATOR`. Otherwise, the structured remediation ticket is dispatched directly to the responsible subagent (`SUBAGENT_1_EXEC`, `SUBAGENT_2_EXEC`, `SUBAGENT_3_EXEC`, or `SUBAGENT_4_EXEC`), which re-executes its stage and re-submits its manifest.
7. **State `PRODUCTION_RELEASED`**: Subagent 5 certified all 6 quality gates as `PASS`. CapCut draft and visual contact sheets are formally released.
8. **State `ESCALATED_TO_ORCHESTRATOR`**: Terminal failure state triggered when automated remediation exceeds 3 cycles. Subagent 5's audit report is preserved, automated retries halt, and an escalation alert is dispatched to the parent orchestrator.

---

### 4.4 The 6 Production Deliverable Quality Standards & Mathematical Invariants

Any automated production run must satisfy all six authoritative quality gates:

```
====================================================================================================
                        THE 6 PRODUCTION DELIVERABLE QUALITY GATES
====================================================================================================

 [ Gate 1: Provenance & Copyright Cleanliness ]
   ├── 0% Broadcast Episode Self-Cannibalization (Hamming Distance > 10)
   ├── 64-bit DCT Perceptual Hash Oracle (cv2.dct on 32x32 luminance)
   ├── Verified Domain Whitelist (Wikimedia, CourtListener, Internet Archive)
   └── Irreplaceable Case Exhibits Framed in 16:9 Dossier Layout

 [ Gate 2: Timeline Framing & Audio Coupling Integrity ]
   ├── Exact Canvas Geometry: 1920x1080 Full HD (16:9) @ 30.0 fps
   ├── Track V1 Transform: Scale 133% (1.3347458), Position Y=-122 (-0.0960452)
   ├── Coupled Native Audio: Volume 1.0, Exactly 0 Separate Audio Tracks
   └── 2-Track Architecture: Exactly 2 Video Tracks (V1 + V2), 0 Vignettes/Masks

 [ Gate 3: Pacing & Narrative Structure (3-Stage Timeline) ]
   ├── Stage 1 [00:00 - 00:20]: Beat-Synced Hook (2.0s-2.8s, 100% Video) + Transitions ONLY in [0-20s]
   ├── Stage 2 [00:20 - 02:30]: 100% Real-Case Visuals (>=18 Case Videos + >=14 Photos), 0% Stock
   └── Stage 3 [02:30 - End]: Witness Exposure Cap [2.0s, 4.0s], B-Roll Separation >= 2.2s

 [ Gate 4: Semantic Alignment & Visual Quality ]
   ├── Zero Bizarre/Contradictory Substitutions (Medical != Prison, Tire != Map, Tape != Ditch)
   ├── Speech-Pause Cutaway Alignment (<= 0.35s from ASR Pause Boundary)
   ├── Zero Broadcast Watermarks / Bugs (FilmRise, HLN, CNN)
   └── Zero Unsynchronized Talking Faces on B-Roll Overlays

 [ Gate 5: Motion & Visual Dynamics ]
   ├── Cold Open Invariant: 100% Moving Video (Inter-frame diff > 0.30, 0 Static Freezes, 0 Stage 1 Photos)
   ├── Photo Duration & Variety: Hold [3.5s, 6.0s] in Stages 2-3, >= 28 Placements (>=14 Photos, Max Uses <= 2)
   ├── Alternating Slow-Zoom Keyframes: ~2.0%/s Speed ([1.55%, 2.45%]/s), Delta >= 0.055
   └── Video Keyframe Hygiene: Exactly 0 Zoom Keyframes on Videos, Max Stretch <= 1.15x

 [ Gate 6: Technical Draft Integrity & Registration Hygiene ]
   ├── CapCut Schema: new_version = "140.0.0", version = 360000
   ├── 4 Required Project Files in Dual Destinations (Workspace + Local Drafts)
   ├── CapCut.exe Process Guard: Defer Local AppData Registration Without Audit Deadlock
   ├── Timelines/project.json Container ID != Timeline ID Mirroring
   └── root_meta_info.json Hygiene: Forward Slashes, .bak Backup, Prune Obsolete Drafts
====================================================================================================
```

#### Detailed Mathematical Invariants

| Gate ID | Name | Mathematical Invariant / Formula | Acceptance Threshold | Rejection Action |
|---|---|---|---|---|
| **GATE-1** | **Provenance & Cannibalization** | $\min_{h \in K_{\text{ep}}} \text{popcount}(h_{\text{asset}} \oplus h) > 10$<br>$\text{Domain} \in \mathcal{D}_{\text{approved}}, \quad \text{License} \in \mathcal{L}_{\text{open}}$ | $\text{CannibalizedCount} == 0$<br>$\text{InvalidLicenseCount} == 0$ | Binary Veto; route ticket to Subagent 1. |
| **GATE-2** | **Framing & Coupled Audio** | $W = 1920, H = 1080, \text{fps} = 30.0$<br>$s_x = s_y = 1.3347458 \pm 0.001$<br>$t_x = 0.0, t_y = -0.0960452 \pm 0.001$<br>$\alpha = 1.0, \text{vol} = 1.0, N_{\text{audio}} = 0$<br>$y_0 = \text{round}(0.21 \times (h - h_{\text{new}}))$ | Floating-point bounds satisfied;<br>$N_{\text{video}} = 2, N_{\text{audio}} = 0$ | Binary Veto; route ticket to Subagent 4. |
| **GATE-3** | **Pacing & 3-Stage Timeline** | **Stage 1**: $t \in [0, 20\text{s}]$, cuts $2.0\text{s}-2.8\text{s}$, transitions $\ge 5$, strictly 100% moving video clips (`COLD_OPEN_CASE_VIDEO`) to eliminate duration starvation on photo zoom keyframing ($d \ge 2.245\text{s}$)<br>**Stage 2**: $t \in [20\text{s}, 150\text{s}]$, stock $= 0\%$, case vids $\ge 18$, distinct case photos $\ge 14$<br>**Stage 3**: $t \in [150\text{s}, T_{\text{story}}]$, witness gap $\in [1.95\text{s}, 4.05\text{s}]$, separation $\ge 2.2\text{s}$, post-20s transitions $= 0$ | 100% compliance across all 3 stages | Binary Veto; route ticket to Subagent 2 (pacing) or Subagent 3 (stock). |
| **GATE-4** | **Semantic Alignment & Visuals** | Semantic match score $\ge 0.85$; Contradiction count $= 0$; ASR cutaway alignment $|\Delta t_{\text{cut}} - t_{\text{pause}}| \le 0.35\text{s}$ (non-speech slots carry `null`); Watermark score $= 1.0$; Face-sync score $= 1.0$ | 100% on Cold Open & test windows;<br>$\ge 90\%$ overall across timeline | Binary Veto; route ticket to Subagent 3 (semantic/faces) or Subagent 2 (speech-pause). |
| **GATE-5** | **Motion Dynamics** | Cold open frame diff $\Delta > 0.30$ (Stage 1 is 100% video); Photo hold $3.4\text{s} \le d \le 6.1\text{s}$ (enforced on Stages 2-3); Zoom speed $1.55\%/\text{s} \le \frac{100 \Delta z}{d} \le 2.45\%/\text{s}$; $\Delta z \ge 0.055$; Photo re-use $\le 2$ (requires $\ge 14$ distinct photos for $\ge 28$ placements: $\lceil 28/2 \rceil = 14$); Video common keyframes $= 0$; Video stretch $\le 1.15\times$ | $\ge 28$ photo placements, $\ge 10$ Zoom In, $\ge 10$ Zoom Out;<br>$0$ video keyframes | Binary Veto; route ticket to Subagent 3 (keyframes) or Subagent 1 (photo quota deficit). |
| **GATE-6** | **Draft Integrity & Registration** | `new_version == "140.0.0"`; `main_timeline_id == content_id`; `project_id != main_timeline_id`; `root_meta_info` slashes $= /$; `.locked` files $= 0$; backup `.bak` created; obsolete drafts pruned; Process Guard: if `CapCut.exe` active, accepts `workspace_draft_valid == true` with deferred local registration | Workspace draft valid; registered in `all_draft_store[0]` (or deferred if CapCut active) | Binary Veto; route ticket to Subagent 4. |

---

### 4.5 Independent Adversarial Gate Evaluation & Binary Veto Protocol

Subagent 5 operates with total autonomy:
1. **Unconditional Binary Veto**: If any mathematical threshold in Gates 1 through 6 is breached, Subagent 5 rejects the release unconditionally. Neither Subagent 4 nor the orchestrator can bypass this veto.
2. **No Deceptive Clamping**: Subagent 5 directly inspects raw timestamp diffs and media file hashes. Telemetry clamping (e.g. `min(delta, max_delta)`) is explicitly detected and rejected as an integrity violation.
3. **Structured Remediation Ticket**: Upon issuing a veto, Subagent 5 writes a remediation ticket specifying the failing gate, offending slot IDs, measured vs. expected values, and dispatches the ticket back to the appropriate subagent.

---

## 5. Comprehensive Architecture Diagrams & Dataflows (Requirement R4)

### 5.1 High-Level System Context Diagram

#### ASCII Diagram
```
+===================================================================================================+
|                                    DOCUMENTARY PRODUCTION SYSTEM                                  |
+===================================================================================================+
                                            │
                                            ▼
               +─────────────────────────────────────────────────────────────+
               |                    ORCHESTRATOR SUBAGENT                    |
               |  - Reads episode code & parameters                          |
               |  - Manages Finite State Machine & artifact paths            |
               |  - Dispatches tasks & handles remediation loops             |
               +─────────────────────────────────────────────────────────────+
                     │                 │                 │                 │
      +──────────────┘                 │                 │                 └──────────────+
      │                                │                 │                                │
      ▼                                ▼                 ▼                                ▼
+───────────────+              +───────────────+ +───────────────+                +───────────────+
|  SUBAGENT 1   |              |  SUBAGENT 2   | |  SUBAGENT 3   |                |  SUBAGENT 4   |
|   Case Data   |              |Script Analysis| |Footage Matcher|                | CapCut Editor |
|   Scraping    |              |& Visual Script| |& CV Filtering |                | & Composition |
+───────────────+              +───────────────+ +───────────────+                +───────────────+
      │                                │                 │                                │
      │ case_dossier.json              │                 │                                │
      │ case_assets_manifest.json      │ visual_script   │ footage_manifest.json          │ CapCut Drafts
      └────────────────────────────────┼─────────────────┼────────────────────────────────┼──────────┐
                                       │                 │                                │          │
                                       ▼                 ▼                                ▼          ▼
                               +───────────────────────────────────────────────────────────────────────+
                               |                              SUBAGENT 5                               |
                               |              Adversarial Quality Auditing & Verification              |
                               |   - 6 Production Quality Gates Audit                                  |
                               |   - Unconditional Binary Veto Authority                               |
                               |   - Visual Contact Sheet Generation                                   |
                               +───────────────────────────────────────────────────────────────────────+
                                                                  │
                                                ┌─────────────────┴─────────────────┐
                                                ▼                                   ▼
                                        [ ALL 6 PASS ]                     [ ANY GATE FAILS ]
                                                │                                   │
                                                ▼                                   ▼
                                  +───────────────────────────+       +───────────────────────────+
                                  |    PRODUCTION RELEASE     |       |    REMEDIATION TICKET     |
                                  | - Dual CapCut Drafts      |       | - Routed to offending     |
                                  | - Visual Contact Sheets   |       |   Subagent 1, 2, 3, or 4  |
                                  +───────────────────────────+       +───────────────────────────+
```

#### Mermaid Diagram
```mermaid
flowchart TD
    ORCH[Orchestrator Subagent] -->|Task 1: Scrape & Index| S1[Subagent 1: Real Case Data Scraping & Indexing]
    S1 -->|case_dossier.json<br/>case_assets_manifest.json| S2[Subagent 2: Script Analysis & Visual Scripting]
    S2 -->|visual_script.json| S3[Subagent 3: Footage Selection & CV Filtering]
    S3 -->|footage_manifest.json| S4[Subagent 4: CapCut Timeline Composition]
    S4 -->|CapCut PC Draft Bundle| S5[Subagent 5: Adversarial Quality Auditing]
    
    S5 -->|Independent 6-Gate Audit| DECISION{All 6 Gates Pass?}
    DECISION -->|YES| RELEASE[Production Release Approved]
    DECISION -->|NO: Binary Veto| TICKET[Remediation Ticket]
    
    TICKET -.->|Gate 1 Error| S1
    TICKET -.->|Gate 3/4 Error| S2
    TICKET -.->|Gate 4/5 Error| S3
    TICKET -.->|Gate 2/6 Error| S4
```

---

### 5.2 End-to-End Pipeline Dataflow Diagram

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Host System
    participant Orch as Orchestrator
    participant S1 as Subagent 1 (Case Research)
    participant S2 as Subagent 2 (Script & ASR)
    participant S3 as Subagent 3 (Footage Match)
    participant S4 as Subagent 4 (CapCut Edit)
    participant S5 as Subagent 5 (Quality Audit)

    User->>Orch: Start Documentary Production (e.g. S11E27)
    Orch->>S1: Execute Case Scraping & Indexing
    S1->>S1: Scrape CourtListener & Wikimedia, compute pHash, crop 16:9
    S1-->>Orch: Write case_dossier.json & case_assets_manifest.json
    
    Orch->>S2: Execute Script Analysis & Visual Planning
    S2->>S2: Probe audio phase, run Whisper ASR, detect pauses, partition 3 stages
    S2-->>Orch: Write visual_script.json
    
    Orch->>S3: Execute Footage Matching & Filtering
    S3->>S3: Filter YuNet faces, check motion diff, alternating zoom, duration math
    S3-->>Orch: Write footage_manifest.json
    
    Orch->>S4: Execute CapCut Timeline Composition
    S4->>S4: Check CapCut.exe, backup root_meta, Scale 133% Y=-122, write dual drafts
    S4-->>Orch: Register draft & write draft_content.json
    
    Orch->>S5: Execute Independent Adversarial Audit
    S5->>S5: Check Gates 1-6 (pHash, framing, pacing, semantics, motion, schema)
    alt All Gates Pass
        S5-->>Orch: Write quality_audit_report.json (PASS)
        Orch-->>User: Production Release Complete
    else Gate Violation Detected
        S5-->>Orch: Binary Veto (FAIL) + Remediation Ticket
        Orch->>S3: Dispatch Remediation (e.g. adjust keyframes/clips)
        S3-->>Orch: Updated footage_manifest.json
        Orch->>S4: Re-compose Timeline
        S4-->>Orch: Updated Draft
        Orch->>S5: Re-Audit
        S5-->>Orch: PASS
        Orch-->>User: Production Release Complete
    end
```

---

### 5.3 State Transition & Failure Remediation Flowchart

```mermaid
stateDiagram-v2
    [*] --> INIT: Receive Episode ID
    INIT --> SUBAGENT_1_EXEC: Dispatched
    SUBAGENT_1_EXEC --> CASE_INDEXED: Subagent 1 completes research & 16:9 crop
    CASE_INDEXED --> SUBAGENT_2_EXEC: Dispatched
    SUBAGENT_2_EXEC --> SCRIPT_PLANNED: Subagent 2 completes ASR & 3-stage plan
    SCRIPT_PLANNED --> SUBAGENT_3_EXEC: Dispatched
    SUBAGENT_3_EXEC --> FOOTAGE_MATCHED: Subagent 3 completes CV filtering & matching
    FOOTAGE_MATCHED --> SUBAGENT_4_EXEC: Dispatched
    SUBAGENT_4_EXEC --> TIMELINE_COMPOSED: Subagent 4 writes pyCapCut v140 draft
    
    TIMELINE_COMPOSED --> AUDIT_GATE: Subagent 5 evaluates Gates 1-6
    
    state AUDIT_GATE {
        [*] --> CheckGate1
        CheckGate1 --> CheckGate2: Pass
        CheckGate2 --> CheckGate3: Pass
        CheckGate3 --> CheckGate4: Pass
        CheckGate4 --> CheckGate5: Pass
        CheckGate5 --> CheckGate6: Pass
        CheckGate6 --> Verified: All Pass
        
        CheckGate1 --> Veto: Fail
        CheckGate2 --> Veto: Fail
        CheckGate3 --> Veto: Fail
        CheckGate4 --> Veto: Fail
        CheckGate5 --> Veto: Fail
        CheckGate6 --> Veto: Fail
    }
    
    AUDIT_GATE --> PRODUCTION_RELEASED: Verified (PASS)
    AUDIT_GATE --> REMEDIATION_LOOP: Veto (FAIL)
    
    REMEDIATION_LOOP --> SUBAGENT_1_EXEC: Ticket: Gate 1 / Gate 5 Photo Deficit (Cycles <= 3)
    REMEDIATION_LOOP --> SUBAGENT_2_EXEC: Ticket: Gate 3 Pacing / Gate 4 Speech Pause (Cycles <= 3)
    REMEDIATION_LOOP --> SUBAGENT_3_EXEC: Ticket: Gate 4 Semantic / Gate 5 Keyframes (Cycles <= 3)
    REMEDIATION_LOOP --> SUBAGENT_4_EXEC: Ticket: Gate 2 Framing / Gate 6 Registry (Cycles <= 3)
    REMEDIATION_LOOP --> ESCALATED_TO_ORCHESTRATOR: Cycles > MAX_REMEDIATION_CYCLES (3)
    
    ESCALATED_TO_ORCHESTRATOR --> [*]: Await Human / Orchestrator Intervention
    PRODUCTION_RELEASED --> [*]: Deliver Draft & Contact Sheet
```

---

## 6. Role Responsibility Matrix (RACI Matrix) (Requirement R4)

The RACI Matrix defines operational boundaries across pipeline stages, artifacts, quality gates, and subagents:
- **R (Responsible)**: Executes the work.
- **A (Accountable)**: Holds decision-making and quality authority.
- **C (Consulted)**: Provides inputs or reference data.
- **I (Informed)**: Receives notifications or downstream artifacts.

| Production Lifecycle Stage / Artifact / Gate | Orchestrator Subagent | Subagent 1 (Case Research) | Subagent 2 (Script & ASR) | Subagent 3 (Footage Match) | Subagent 4 (CapCut Edit) | Subagent 5 (Quality Audit) |
|---|:---:|:---:|:---:|:---:|:---:|:---:|
| **Episode Ingestion & Audio Probe** | A | I | **R** | I | I | I |
| **Case Facts & Entity Extraction** | A | **R** | C | I | I | I |
| **Authentic Case Photos & Cold Open Indexing** | A | **R** | I | C | I | I |
| **Artifact: `case_dossier.json`** | I | **R / A** | C | I | I | I |
| **Artifact: `case_assets_manifest.json`** | I | **R / A** | I | C | I | I |
| **Stereo Phase Repair & Whisper ASR** | A | I | **R** | I | I | I |
| **Speech-Pause Snapping ($\le 0.35\text{s}$)** | A | I | **R** | C | I | I |
| **3-Stage Timeline Partitioning** | A | I | **R** | C | I | I |
| **Artifact: `visual_script.json`** | I | I | **R / A** | C | I | I |
| **OpenCV YuNet Face Filtering ($== 0$)** | A | I | I | **R** | I | I |
| **Motion Diff Verification ($\Delta > 0.30$)** | A | I | I | **R** | I | I |
| **Alternating Zoom Keyframe Calculation** | A | I | I | **R** | C | I |
| **Artifact: `footage_manifest.json`** | I | I | I | **R / A** | C | I |
| **Track V1 Scale 133% Y=-122 Framing** | A | I | I | I | **R** | I |
| **Coupled Native Audio Pass-Through** | A | I | I | I | **R** | I |
| **pyCapCut v140.0.0 JSON Assembly** | A | I | I | I | **R** | I |
| **CapCut.exe Process Guard & Backup** | A | I | I | I | **R** | I |
| **Artifact: Dual CapCut PC Draft Bundle** | I | I | I | I | **R / A** | I |
| **Gate 1: Provenance & Cannibalization** | I | C | I | I | I | **R / A** |
| **Gate 2: Framing & Audio Coupling** | I | I | I | I | C | **R / A** |
| **Gate 3: Pacing & 3-Stage Timeline** | I | I | C | C | I | **R / A** |
| **Gate 4: Semantic Alignment & Visuals** | I | I | C | C | I | **R / A** |
| **Gate 5: Motion Dynamics & Zoom Speed** | I | I | I | C | I | **R / A** |
| **Gate 6: Draft Integrity & Registry** | I | I | I | I | C | **R / A** |
| **Binary Veto Authority** | I | I | I | I | I | **R / A** |
| **Remediation Routing Dispatch** | **R / A** | I | I | I | I | C |
| **Final Production Release** | **R / A** | I | I | I | I | C |

---

## 7. Actionable Codebase Integration & Refactoring Roadmap (Requirement R4)

### 7.1 Phased Migration Strategy for `Forensic_Files_iOS27_App/`

The migration from the two-tier monolithic architecture to the 5-subagent architecture proceeds through 4 disciplined phases:

```
[Phase 1: Service Decoupling] ──► [Phase 2: Composer Unification] ──► [Phase 3: MCP & UI Integration] ──► [Phase 4: Monolith Deprecation]
```

- **Phase 1: Service Extraction & Artifact Hardening (Sprint 1)**:
  - Extract specialized service classes from `core/semantic_timeline_engine.py` and `core/broll_harvester.py`.
  - Implement JSON schema validators for `case_dossier.json`, `case_assets_manifest.json`, `visual_script.json`, `footage_manifest.json`, and `quality_audit_report.json`.
- **Phase 2: Composer Unification & Script Deprecation (Sprint 2)**:
  - Migrate all timeline planning logic into `core/episode_plan_composer.py`.
  - Refactor monolithic scripts (`scripts/plan_s14e01_footage.py`, `scripts/build_ep1_full_21m_assets_and_draft.py`) into modular runners that invoke the composers.
- **Phase 3: MCP Server & Desktop UI Bridge Modernization (Sprint 3)**:
  - Add native subagent tool endpoints to `mcp_server.py`.
  - Update `api_bridge.py` to route CapCut exports through the 5-subagent artifact pipeline rather than the legacy monolithic function.
- **Phase 4: Monolithic Deprecation & Cleanup (Sprint 4)**:
  - Retire legacy in-memory rawvideo decoding loops in `semantic_timeline_engine.py`.
  - Remove residual hardcoded S11E27 tokens and fallback transcripts.

---

### 7.2 Decoupling `SemanticTimelineEngine` into Specialized Services

`core/semantic_timeline_engine.py` (currently 1,680 lines) will be decomposed into five focused service modules under `Forensic_Files_iOS27_App/core/services/`:

```
Forensic_Files_iOS27_App/core/services/
├── __init__.py
├── case_research_service.py       # Implements Subagent 1 operations
├── audio_script_service.py        # Implements Subagent 2 operations
├── footage_matching_service.py    # Implements Subagent 3 operations
├── capcut_composition_service.py  # Implements Subagent 4 operations
└── adversarial_audit_service.py   # Implements Subagent 5 operations
```

#### Detailed Service Mapping

1. **`CaseResearchService`** (`core/services/case_research_service.py`):
   - Absorbs `core/case_footage_and_photo_service.py` and Wikimedia harvesting functions.
   - Outputs: `case_dossier.json`, `case_assets_manifest.json`.
2. **`AudioScriptService`** (`core/services/audio_script_service.py`):
   - Absorbs ASR audio extraction, phase correlation probing, Whisper transcription, and speech-pause boundary snapping.
   - Replaces uncompressed 1.45 GB rawvideo buffering with a streaming frame generator:
     ```python
     def stream_scene_keyframes(video_path: str, fps: float = 2.5) -> Generator[Tuple[float, np.ndarray], None, None]:
         """Yields timestamp and BGR frame one by one to eliminate large memory buffers."""
         cmd = ["ffmpeg", "-i", video_path, "-vf", f"fps={fps},scale=320:240", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
         proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=320*240*3)
         t = 0.0
         frame_bytes = 320 * 240 * 3
         while True:
             buf = proc.stdout.read(frame_bytes)
             if len(buf) < frame_bytes:
                 break
             yield t, np.frombuffer(buf, dtype=np.uint8).reshape((240, 320, 3))
             t += 1.0 / fps
         proc.stdout.close()
         proc.wait()
     ```
   - Outputs: `visual_script.json`.
3. **`FootageMatchingService`** (`core/services/footage_matching_service.py`):
   - Absorbs B-roll querying, YuNet face filtering, motion diff calculation, alternating zoom speed calculations, and duration math.
   - Outputs: `footage_manifest.json`.
4. **`CapCutCompositionService`** (`core/services/capcut_composition_service.py`):
   - Absorbs `core/pycapcut_draft_builder.py` and `core/capcut_draft_exporter.py`.
   - Manages Track V1 framing (`Scale 133%`, `Y = -122`), Track V2 transitions/keyframes, rolling `.bak` backups, and dual-destination exports.
   - Outputs: CapCut PC Draft Bundle.
5. **`AdversarialAuditService`** (`core/services/adversarial_audit_service.py`):
   - Absorbs `scripts/verify_ep1_deliverable.py`, `scripts/verify_s14e01_deliverable.py`, and `core/provenance_auditor.py`.
   - Runs independent 6-Gate verification and issues binding PASS / FAIL verdicts.
   - Outputs: `quality_audit_report.json` and visual contact sheets.

---

### 7.3 Unification of Pipeline Execution on `EpisodePlanComposer`

The disconnected path `core/episode_plan_composer.py` becomes the single canonical composer:
- In `api_bridge.py`, replace:
```python
# LEGACY CALL
manifest = engine.analyze_episode(video_path, broll_vault_dir)
```
with:
```python
# UNIFIED COMPOSER CALL
from core.services.case_research_service import CaseResearchService
from core.services.audio_script_service import AudioScriptService
from core.services.footage_matching_service import FootageMatchingService
from core.services.capcut_composition_service import CapCutCompositionService
from core.services.adversarial_audit_service import AdversarialAuditService
from core.episode_plan_composer import EpisodePlanComposer

composer = EpisodePlanComposer(
    case_service=CaseResearchService(),
    script_service=AudioScriptService(),
    footage_service=FootageMatchingService(),
    composition_service=CapCutCompositionService(),
    audit_service=AdversarialAuditService()
)
draft_bundle, audit_report = composer.execute_pipeline(episode_id, video_path)
```

#### Backward-Compatibility Facade Architecture
To prevent breaking changes across the codebase, `SemanticTimelineEngine` in `core/semantic_timeline_engine.py` will NOT be removed or gutted. It is preserved as a backward-compatible adapter/facade that instantiates the 5 underlying modular services (`CaseResearchService`, `AudioScriptService`, `FootageMatchingService`, `CapCutCompositionService`, `AdversarialAuditService`) and exposes the legacy `analyze_episode()`, `SlotItem`, and `generate_timeline_manifest()` interfaces:

```python
class SemanticTimelineEngine:
    """Backward-compatible facade delegating legacy calls to the 5 modular services."""
    def __init__(self, ...):
        self.composer = EpisodePlanComposer(
            case_service=CaseResearchService(),
            script_service=AudioScriptService(),
            footage_service=FootageMatchingService(),
            composition_service=CapCutCompositionService(),
            audit_service=AdversarialAuditService()
        )

    def analyze_episode(self, video_path: str, broll_vault_dir: str = None) -> List[SlotItem]:
        # Translates legacy monolithic parameters into service calls and returns List[SlotItem]
        ...
```
This guarantees 100% zero test regressions across all 41 existing test suites in `Forensic_Files_iOS27_App/tests/` while enabling incremental migration to `EpisodePlanComposer`.

---

### 7.4 Modernizing `mcp_server.py` to Expose Subagent Stages

`Forensic_Files_iOS27_App/mcp_server.py` currently only exposes legacy Milestone 4 FFmpeg tools (`mcp_generate_2hour_compilation`). It will be updated with 5 new JSON-RPC 2.0 tools corresponding to the subagent lifecycle:

1. `mcp_stage1_index_case`:
   - Inputs: `{"episode_id": "s11e27", "episode_title": "Killer Impression"}`
   - Action: Executes Subagent 1; writes `case_dossier.json` and `case_assets_manifest.json`.
2. `mcp_stage2_analyze_script`:
   - Inputs: `{"episode_id": "s11e27", "source_video": "downloads/...mp4"}`
   - Action: Executes Subagent 2; runs phase-repaired Whisper ASR; writes `visual_script.json`.
3. `mcp_stage3_match_footage`:
   - Inputs: `{"episode_id": "s11e27"}`
   - Action: Executes Subagent 3; applies YuNet face filtering and motion diff; writes `footage_manifest.json`.
4. `mcp_stage4_compose_draft`:
   - Inputs: `{"episode_id": "s11e27", "draft_name": "Forensic_Files_S11E27_Purcell_PyCapCut_21m"}`
   - Action: Executes Subagent 4; builds pyCapCut v140 draft; updates `root_meta_info.json`.
5. `mcp_stage5_audit_deliverable`:
   - Inputs: `{"episode_id": "s11e27"}`
   - Action: Executes Subagent 5; runs independent 6-Gate verification; returns PASS/FAIL report.

#### Asynchronous Task Execution & Non-Blocking JSON-RPC Transport
Stages with substantial computational runtime (such as Whisper speech transcription in Subagent 2 and OpenCV YuNet face scanning in Subagent 3, which take 30 to 90 seconds) must not execute synchronously on the stdio communication loop, as synchronous blocking prevents health pings and causes transport timeouts. `mcp_server.py` implements a non-blocking asynchronous execution pattern:
- Long-running tools return an immediate JSON-RPC response containing a unique `task_id` and initial status `PENDING`.
- Execution proceeds in a managed background thread pool (`concurrent.futures.ThreadPoolExecutor`).
- Clients query task status and retrieve streaming progress via a lightweight polling endpoint `mcp_get_task_status(task_id)` or receive asynchronous JSON-RPC notifications, ensuring the stdio communication channel remains responsive.

---

### 7.5 Concrete Class Signatures & File Mapping Reference

#### File and Class Reference Table

| Target Architecture Component | Destination File Path | Primary Class / Signature | Replaces / Consolidates |
|---|---|---|---|
| **Subagent 1 Service** | `core/services/case_research_service.py` | `class CaseResearchService:`<br>`def research_and_index(self, episode_id: str, title: str) -> CaseAssetsManifest` | `core/case_footage_and_photo_service.py`<br>`scripts/harvest_purcell_public_case_images.py` |
| **Subagent 2 Service** | `core/services/audio_script_service.py` | `class AudioScriptService:`<br>`def generate_visual_script(self, episode_id: str, video_path: str) -> VisualScript` | `core/semantic_timeline_engine.py` (lines 557-834)<br>`scripts/plan_s14e01_footage.py` (ASR section) |
| **Subagent 3 Service** | `core/services/footage_matching_service.py` | `class FootageMatchingService:`<br>`def match_footage(self, script: VisualScript, assets: CaseAssetsManifest) -> FootageManifest` | `core/footage_fetcher.py`<br>`core/broll_harvester.py` |
| **Subagent 4 Service** | `core/services/capcut_composition_service.py` | `class CapCutCompositionService:`<br>`def compose_draft(self, manifest: FootageManifest, draft_name: str) -> CapCutDraftBundle` | `core/pycapcut_draft_builder.py`<br>`core/capcut_draft_exporter.py` |
| **Subagent 5 Service** | `core/services/adversarial_audit_service.py` | `class AdversarialAuditService:`<br>`def audit_draft(self, draft_bundle: CapCutDraftBundle) -> QualityAuditReport` | `scripts/verify_ep1_deliverable.py`<br>`core/provenance_auditor.py` |
| **Unified Orchestrator Composer** | `core/episode_plan_composer.py` | `class EpisodePlanComposer:`<br>`def execute_pipeline(self, episode_id: str, video_path: str) -> Tuple[CapCutDraftBundle, QualityAuditReport]` | Legacy `analyze_episode()` in `semantic_timeline_engine.py` |
| **MCP Server Extensions** | `mcp_server.py` | `def handle_tools_call(method, params):`<br>Adds `mcp_stage1_*` through `mcp_stage5_*` | Legacy monolithic tool handlers |
| **UI Bridge Modernization** | `api_bridge.py` | `def start_capcut_pipeline(self, episode_id: str):`<br>Routes through `EpisodePlanComposer` | Procedural dispatch in lines 2980-3120 |

---

## 8. Verification and Acceptance Confirmation

To verify this specification document against all project requirements:
1. **R1 Compliance**: Section 2 provides an exhaustive, forensic-level evaluation of the existing two-tier architecture, traces the 7-stage dataflow, breaks down the 6 technical bottlenecks, and analyzes historical multi-agent friction points.
2. **R2 Compliance**: Section 3 provides complete, publication-grade specifications for all 5 subagents, including operational boundaries, required inputs, typed JSON schemas, failure modes, and recovery protocols (15 total, 3 per subagent).
3. **R3 Compliance**: Section 4 details the artifact-driven orchestration model, the FSM state transitions, the authoritative 6-Gate deliverable standards with exact mathematical invariants, and the binary veto protocol.
4. **R4 Compliance**: Sections 5, 6, and 7 deliver comprehensive ASCII and Mermaid diagrams, a full RACI matrix, and an actionable codebase integration and refactoring roadmap with concrete file paths and class signatures.

This document serves as the authoritative architectural blueprint for all future automated documentary production and subagent implementations in the repository.
