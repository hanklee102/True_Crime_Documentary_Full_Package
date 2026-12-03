# Architecture Specification: Automated 2-Hour True Crime Documentary Production Pipeline

**Document Version**: 4.0.0-PROD  
**Status**: APPROVED ARCHITECTURAL SPECIFICATION  
**Author**: Systems Architecture & Pipeline Engineering Working Group  
**Target Platform**: Windows 11 Host, NVIDIA GeForce RTX 2060 GPU (6 GB VRAM), Node.js v26.13, Python 3.11  
**Target Repository**: `d:\True_Crime_Documentary_Full_Package`  
**Governing Standard**: CapCut V4 Production Rules, 8-Gate Adversarial Quality Audit (`audit_episode_adversarial.py`), `@AmericanMonster-h7y` Packaging Standard  

---

## 1. Executive Summary & Production Philosophy

### 1.1 High-Level Vision: The 0-Click 2-Hour Documentary Pipeline
The modern YouTube True Crime documentary ecosystem demands broadcast-grade narrative pacing, flawless audiovisual fidelity, and long-form watch time. Audiences seek high-immersion content for focused viewing and ambient background listening. The operational goal of this architecture is to realize a **100% 0-Click, unattended automated pipeline** that executes two complementary functions:
1. **Standalone Episode Synthesis**: Remasters classic *Forensic Files* episodes (averaging ~20 to 22 minutes each) with modern 1080p 16:9 full-bleed visuals, copyright-safe studio audio replacement, beat-synchronized teaser hooks, and surgical forensic science visual alignment.
2. **2-Hour Marathon Compilation**: Seamlessly splices two remastered *Forensic Files* episodes (~42m total) with two high-retention *On the Case with Paula Zahn* investigative tail episodes (~76m total) and dynamic bridge bumpers (~1m) into an exact 2-hour (118 to 120 minutes / 7,080s to 7,260s) cinematic compilation, matching verified production manifests (`marathon_paula_zahn_manifest.json`) and the 4-part policy (`output_paula_zahn_tail/paula_zahn_usage_ledger.json`).

The legacy architecture relied on Desktop GUI manipulation via CapCut PC v140.0.0, which fatally broke unattended automation. This specification establishes a headless, code-first video synthesis engine built on **Remotion 4.0 + FFmpeg NVENC**, supported by Model Context Protocol (MCP) frame verification, GPU-accelerated UVR5 vocal isolation, and EBU R128 loudness mastering. Remotion 4.0 leverages GPU NVENC hardware encoding (`h264_nvenc`) for headless video rendering in Phase 4, while Phase 5 marathon compilation operates via pure packet stream copy (`-c copy`) without re-encoding, completely bypassing NVENC and eliminating generation loss.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   MASTER 4-CASE MARATHON COMPOSITION (2 HOURS)                                   │
├───────────────────────────────┬───────────────────────────────┬──────────────────────────────────┬───────────────┤
│    PART 1: FORENSIC FILES     │    PART 2: FORENSIC FILES     │        PART 3: PAULA ZAHN        │    PART 4:    │
│      Case 1 (20 - 22m)        │      Case 2 (20 - 22m)        │      Tail Case A (37 - 39m)      │  PAULA ZAHN   │
│   • 100% Remastered Visuals   │   • 100% Remastered Visuals   │   • Sub-pixel Float32 Ken Burns  │  Tail Case B  │
│   • 25.0s Universal Hook      │   • 25.0s Universal Hook      │   • YuNet Facial Host Purge      │   (37 - 39m)  │
│   • UVR5 + Bed/Suno Audio     │   • UVR5 + Bed/Suno Audio     │   • EBU R128 (-14.5 LUFS) Master │               │
└───────────────┬───────────────┴───────────────┬───────────────┴─────────────────┬────────────────┴───────┬───────┘
                │                               │                                 │                        │
                ▼                               ▼                                 ▼                        ▼
       Bridge Bumper 1 (5.0s)          Bridge Bumper 2 (5.0s)            Bridge Bumper 3 (5.0s)          Closing Outro
     (Audio Riser + Hook Overlap)    (Audio Riser + Hook Overlap)      (Audio Riser + Hook Overlap)         (10.0s)
```

---

### 1.2 Diagnostic Review of YouTube Studio Analytics (`6ANrL2o_Wpc` / S14E05)
An empirical investigation of the production video `6ANrL2o_Wpc` (*Forensic Files 2026 Documentary*, S14E05 *A Squire's Riches*, 1h 59m 34s duration) provides the quantitative baseline and diagnostic evidence driving this architectural redesign:

```text
Audience Retention (%) — Production Diagnostic (Video 6ANrL2o_Wpc)
100% | * (00:00: 100.0%)
     |
 80% |   . (00:30: ~76.5%)
     |
 60% |
     |
 40% |    * (01:11: 43.75% CRITICAL DROP-OFF) - - - - - * (07:10: 37.50% DENTAL SPIKE [+6.25%])
     |                       \                        /  \
 20% |                        * (03:35: 31.25%) - - -*    * (14:20: 25.00%) -> * (20:19: 18.75% MARATHON SEAM CLIFF)
     |                                                                           \
  0% +----------------------------------------------------------------------------* (1:59:34: 0.0%)
     00:00                  03:35                   07:10                      20:19
```

#### Diagnostic Findings:
1. **The 56.25% Drop-off in 71 Seconds**:
   - Retention collapsed from **100.0% to 43.75%** by timestamp `01:11`.
   - **Root Cause**: The automated pipeline applied a blanket parameter `intro_cut_sec = 40.0` to eliminate TV broadcast station bumpers. In doing so, it blindly amputated the original 27.5-second broadcast teaser hook (*"Up next... is it murder, suicide or fraud?"*).
   - The video opened cold on raw broadcast second 42.08 with Peter Thomas narrating: *"Diesel truck pulling is an obscure sport in the United States..."* Viewers who clicked expecting a \$5,000,000 murder conspiracy were greeted with Midwestern tractor pulling, creating immediate intent-delivery cognitive dissonance.
   - Acoustic flatness: Overall RMS was **-17.89 dBFS** with mid-range frequencies dominating at **66.92%**, lacking sub-bass punch (45 Hz impacts) or tension-building risers.
2. **The 07:10 Forensic Breakthrough Peak (+6.25% Retention Spike)**:
   - At `07:10`, the retention curve spiked upward from **31.25% to 37.50%**, earning the YouTube Studio *Top Moment* designation.
   - **Root Cause**: The narrative hit the pivotal forensic odontology revelation: Dr. Joseph Fabrick proved that the charred body beneath the truck lacked Ari Squire's molar silver filling, breaking the case wide open and revealing the murder of 20-year-old Justin Newman.
   - **Principle**: Viewer retention in True Crime spikes when scientific pathology directly unmasks the crime. Visual pacing must provide extended holds ($\ge 2.2\text{s}$) during evidence displays.
3. **The 25% Marathon Transition Cliff at 19:57**:
   - Retention dropped precipitously from **25.00% to 18.75%** between `19:57` and `20:19` (a loss of 25.0% of the active remaining audience in 22 seconds).
   - **Root Cause**: At 19:57, S14E05 finished with a slow musical resolution, followed by an unannounced hard-cut into S14E13 (*Low Maintenance*). Without a chapter title card, countdown, or audio transition, viewers assumed the video was over and navigated away.

---

### 1.3 Root Cause Analysis: The 47/50 Season 13 Backlog Bottleneck
An audit of `episodes/S13E01` through `episodes/S13E50` revealed an alarming operational breakdown:
- **Total Season 13 Episodes**: 50 episodes.
- **Exported 1080p MP4s in `video_xuat/`**: **Only 3 episodes (6.0%)**: S13E01, S13E02, S13E03.
- **Trapped Episodes Without Video Output**: **47 episodes (94.0%)**: S13E04 through S13E50.

#### The Failure Mechanism of Desktop CapCut PC Automation:
1. **Absence of Headless CLI / API**: ByteDance CapCut PC is a closed consumer application with zero command-line export interface (`CapCut.exe --export` does not exist).
2. **Desktop Display Context Dependency**: CapCut PC requires an active Windows GUI display session. It cannot run in Windows Session 0, unattended cron environments, or CI/CD runner pipelines.
3. **Modal Dialog Traps**: CapCut PC frequently spawns blocking modal dialogs (e.g., "Join CapCut Pro", "Cloud Storage Quota Exceeded", "Feature Updates"). Any unhandled OS pop-up permanently halts mouse-click automation (`capcut_export_watcher.py`).
4. **45-Character Filename Truncation Bug**: CapCut PC silently truncates export project titles to 45 characters. Exporting `Forensic_Files_S13E01_FrozenAssets_V4_Full16x9_20m10s` resulted in truncated files (`Forensic_Files_S13E01_FrozenAssets_PyCapCut_2.mp4`), triggering registry race conditions and collision bugs in `capcut_export_watcher.py`.
5. **Conclusion**: GUI clicking in CapCut PC is fundamentally unviable for batch rendering 50+ episodes. The pipeline requires a code-first, headless rendering engine.

---

## 2. Multi-Perspective Architectural Debate & Engine Benchmark (R1)

### 2.1 The Four Specialized Perspectives

```
                              ┌─────────────────────────────────────────────────┐
                              │           SYSTEM ARCHITECTURAL DEBATE           │
                              └────────────────────────┬────────────────────────┘
                                                       │
         ┌─────────────────────────┬───────────────────┴───────────────────┬─────────────────────────┐
         ▼                         ▼                                       ▼                         ▼
┌───────────────────┐    ┌───────────────────┐                   ┌───────────────────┐     ┌───────────────────┐
│ 1. PIPELINE       │    │ 2. EDITING &      │                   │ 3. AUDIO DSP &    │     │ 4. YOUTUBE GROWTH │
│    AUTOMATION     │    │    RETENTION      │                   │    MASTERING      │     │    & PACKAGING    │
├───────────────────┤    ├───────────────────┤                   ├───────────────────┤     ├───────────────────┤
│ 0-Click Headless  │    │ 25s Teaser Hook   │                   │ UVR5 GPU Isolation│     │ 3-Badge Thumbnail │
│ Background Daemon │    │ 3-Stage Pacing    │                   │ Broadcast Bed     │     │ High-CTR Title    │
│ CI/CD Integration │    │ ActionLevelVeto   │                   │ EBU R128 Master   │     │ Chapter Marks     │
└───────────────────┘    └───────────────────┘                   └───────────────────┘     └───────────────────┘
```

#### Perspective 1: Pipeline Automation Specialist
*Position*: "Video generation must run strictly 0-click, unattended, and headless. CapCut PC is disqualified because it forces us to simulate mouse clicks on a physical Windows desktop. DaVinci Resolve is disqualified because its Python API requires an active display connection (crashing on headless servers), locks its project database against concurrent rendering, and requires \$295 Studio dongles. Remotion 4.0 is pure TypeScript code; it executes in headless Chromium, integrates cleanly into Node.js/Python CLI scripts, and leverages GPU NVENC directly."

#### Perspective 2: Video Editing & Retention Specialist
*Position*: "Retention dictates YouTube channel survival. The 56% collapse in S14E05 proved that losing the 25-second hook destroys watch time. We must programmatically enforce the 3-Stage Pacing Model: rapid 1.2s–2.8s cuts in Stage 1, authentic case visuals in Stage 2, and $\ge 2.2\text{s}$ forensic holds in Stage 3. Remotion allows us to declare exact frame-level keyframes, full-bleed 16:9 transforms, and alternating ~2.0%/s Ken Burns zooms mathematically, guaranteeing consistency across every episode."

#### Perspective 3: Audio DSP Specialist
*Position*: "Audio quality makes or breaks long-form retention. We cannot use crude noise gates that make the narrator sound like he is speaking through a hollow underwater pipe. We must use GPU UVR5 (`Kim_Vocal_2.onnx`) complex STFT separation to isolate dialogue with 0.00ms phase drift. We need a dual-tier strategy: YouTube Audio Library Constant Bed (-11.5 dB) for instant offline batch velocity across the 47 backlog episodes, and Suno 4-Act True Crime score with 5-Defect DSP remediation for flagship standalone releases. Loudness must strictly comply with EBU R128 (-14.5 LUFS, True Peak $\le -2.5\text{ dBTP}$)."

#### Perspective 4: YouTube Growth & CTR Specialist
*Position*: "A master video is worthless if nobody clicks on it. The initial 3.9% CTR of `6ANrL2o_Wpc` was disastrous. We must deploy the `@AmericanMonster-h7y` formula: high-curiosity entity-driven titles (`The $5,000,000 Body Swap`), 1280x720 3-badge thumbnails with high-contrast chiaroscuro lighting, 22 entity tags, and full chapter timestamps to capture long-tail YouTube search traffic."

---

### 2.2 Quantitative Benchmark Comparison Matrix (5 Core Criteria)

| Evaluation Criterion | Remotion 4.0 + FFmpeg NVENC | CapCut PC v140.0.0 (Legacy) | DaVinci Resolve Studio 19 |
| :--- | :---: | :---: | :---: |
| **1. 0-Click Headless Automation** | **10 / 10**<br>• Fully headless CLI & Node.js API<br>• Runs in background, Session 0, CI/CD<br>• Zero modal traps, zero GUI locks | **2 / 10**<br>• Draft JSON built offline<br>• Render strictly trapped in desktop GUI<br>• Stalled at 3/50 episodes (94% failure) | **5 / 10**<br>• Python scripting API available<br>• Mandates active GPU display context<br>• Crashes in headless / Session 0 |
| **2. AI Frame Inspection via MCP** | **10 / 10**<br>• Sub-2s 1080p frame inspection<br>• REST API (`:3123/api/render/still`)<br>• Full layer composite + Debug HUD | **1 / 10**<br>• Zero frame export API<br>• Requires human timeline scrubbing<br>• Pre-render verification impossible | **4 / 10**<br>• `Timeline.GrabStill()` API<br>• Outputs proprietary `.dpx` files<br>• Requires complex secondary format conversion |
| **3. GPU NVENC Render Throughput** | **8.5 / 10**<br>• Native `h264_nvenc` hardware encoding<br>• Empirical RTX 2060 speed: **4.7–10.0 fps** (~1.5–2.0 hours per 20-min episode with full multi-track DOM)<br>• Throughput bounded by Chromium DOM evaluation & Skia rasterization<br>• Unattended execution requires `npx.cmd` or Node entrypoint to bypass PowerShell policy | **8 / 10**<br>• Fast single-instance NVENC<br>• Strictly single-process<br>• Zero parallel batch capability | **9 / 10**<br>• High-performance NVENC hardware engine<br>• Single-timeline speed is excellent<br>• Monolithic database lock limits concurrency |
| **4. Batch Reliability (50+ Episodes)** | **9.5 / 10**<br>• Isolated OS process per episode<br>• Automatic memory reclamation<br>• Programmatic retry, timeout & recovery | **0.5 / 10**<br>• **94% failure rate on Season 13**<br>• Modal dialog traps & focus deadlocks<br>• Truncated filename collision bugs | **6 / 10**<br>• Render queue supported<br>• Single crashed job stalls entire queue<br>• Project library locking conflicts |
| **5. A/V Sync & Multi-Track Compositing** | **9.5 / 10**<br>• Frame-accurate integer timeline math<br>• `<OffthreadVideo>` C++ lip-sync lock<br>• Seamless UVR5 stem ducking & mixing | **7 / 10**<br>• 4-layer draft schema (`Tầng 1..4`)<br>• Microsecond time tracking<br>• Risk of corrupting `Timelines/project.json` | **8 / 10**<br>• Professional multi-track NLE<br>• Requires complex Fusion node graphs<br>• High scripting impedance for procedural edits |
| **COMPOSITE SCORE** | **47.5 / 50 (WINNER)** | **18.5 / 50 (DISQUALIFIED)** | **32.0 / 50 (DISQUALIFIED)** |

---

### 2.3 Remotion 4.0 Risk Analysis & Concrete Engineering Mitigations

While Remotion 4.0 is the superior architecture, running procedural video synthesis inside headless Chromium introduces specific system-level failure modes that must be strictly engineered:

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                             REMOTION 4.0 RISK & MITIGATION ARCHITECTURE                          │
├───────────────────────────────┬──────────────────────────────────┬───────────────────────────────┤
│          RISK FACTOR          │         FAILURE MECHANISM        │     ENGINEERING MITIGATION    │
├───────────────────────────────┼──────────────────────────────────┼───────────────────────────────┤
│ 1. Chromium Heap OOM & DTS    │ V8 accumulates canvas textures   │ Segmented Concat Architecture:│
│    Desync on Long Timelines   │ across 216,300 frames; mismatched│ Render 20m + 38m MP4s; enforce│
│    in 2-Hour Marathon Muxing  │ timescale/profiles desync PTS.   │ stream parity & `-c copy`.    │
├───────────────────────────────┼──────────────────────────────────┼───────────────────────────────┤
│ 2. MCP JSON-RPC Stdio         │ Webpack / Bundler writes stdout  │ REST HTTP Client Proxy:       │
│    Protocol Corruption &      │ logs ("Bundling 100%"), breaking │ `mcp_server.mjs` line 382     │
│    In-Process Bundler Crash   │ client JSON-RPC framing.         │ proxies to `:3123/api/...`.   │
├───────────────────────────────┼──────────────────────────────────┼───────────────────────────────┤
│ 3. Asynchronous Video Decode  │ Standard HTML5 `<video>` drops   │ Mandatory `<OffthreadVideo>`: │
│    Frame-Dropping / Jitter    │ frames during rapid B-roll cuts. │ FFmpeg C++ decodes raw pixels;│
│                               │                                  │ `premountFor={10}` buffering. │
├───────────────────────────────┼──────────────────────────────────┼───────────────────────────────┤
│ 4. NVENC Incompatible CLI     │ Passing `--crf=20` disables      │ NVENC Flag & CLI Enforcement: │
│    Argument Override &        │ `h264_nvenc` and silently falls  │ Use `--video-bitrate=6000k`   │
│    Windows PowerShell Trap    │ back to slow software `libx264`. │ and execute via `npx.cmd`.    │
└───────────────────────────────┴──────────────────────────────────┴───────────────────────────────┘
```

#### Detailed Mitigation Protocols:
1. **Mitigation 1 (Segmented Marathon Architecture & Stream Parity)**:
   - *Never* render an entire 2-hour timeline (216,300 frames) inside a single Remotion session.
   - Render the core *Forensic Files* episodes (~37,800 frames each) and Paula Zahn tail segments (~68,000 frames each) as separate MP4 files.
   - **Stream Parity & Duration Invariant**: All constituent video files (Remotion renders, bridge bumpers, and Paula Zahn loops) must strictly harmonize with container properties:
     - Timescale: `-video_track_timescale 15360`
     - Video Profile: H.264 High Profile Level 4.0 (`profile=High, level=40`)
     - Pixel Format & Color Space: `yuv420p` limited TV range, BT.709 (`--color-space=bt709 --pixel-format=yuv420p`)
     - Sample Aspect Ratio (SAR): `1:1`, Display Aspect Ratio (DAR): `16:9`
     - Audio: AAC-LC 48,000 Hz stereo @ 192 kbps
     - **Stream Duration Matching Invariant**: $|t_{\text{audio}} - t_{\text{video}}| \le 0.033\text{ s}$ (1 frame at 30 fps) on all segments prior to concat muxing, preventing presentation timestamp (PTS) drift.
   - Concatenate the rendered segments losslessly using the FFmpeg Concat Demuxer (`ffmpeg -f concat -safe 0 -i list.txt -c copy -avoid_negative_ts make_zero -fflags +genpts full_2hours.mp4`). This execution takes $< 45$ seconds and consumes zero browser memory.
2. **Mitigation 2 (REST API Client Proxy Protocol for MCP Server)**:
   - In `Remotion_Studio/mcp_server.mjs` line 382 (`remotion_render_still_preview`) and line 399 (`remotion_render_video`), the server must *not* execute `@remotion/bundler` or `@remotion/renderer` in-process. Doing so floods `process.stdout` with Webpack bundling logs and risks crashing the entire MCP stdio pipe on Chromium memory spikes.
   - Instead, `mcp_server.mjs` acts strictly as an HTTP client proxying requests via `fetch`:
     ```javascript
     // Remotion_Studio/mcp_server.mjs (line 382 refactored)
     server.tool(
       "remotion_render_still_preview",
       StillPreviewInputSchema,
       async (args) => {
         const resp = await fetch("http://127.0.0.1:3123/api/render/still", {
           method: "POST",
           headers: { "Content-Type": "application/json" },
           body: JSON.stringify(args),
         });
         return jsonResult(await resp.json());
       }
     );
     ```
   - The standalone Express daemon (`api_server.mjs`) handles bundling, caching, and Chromium rendering in an isolated process. MCP `process.stdout` remains pristine JSON-RPC framing.
   - In `core_editor.mjs` `renderVideoSegment`, parameters are updated to enforce hardware acceleration (`hardwareAcceleration: 'if-possible'`) and video bitrate (`videoBitrate: '6000k'`) matching CLI NVENC invocations.
3. **Mitigation 3 (Mandatory `<OffthreadVideo>`)**:
   - In `ForensicDocumentaryComposition.tsx`, all video elements must utilize Remotion's `<OffthreadVideo>` component instead of standard `<video>`.
   - Remotion's C++ bindings decode video frames ahead of playback and inject raw RGBA buffers into the Skia canvas, ensuring 100% frame-accurate lip-sync.
4. **Mitigation 4 (Hardware Acceleration Parameters & Windows CLI Entrypoints)**:
   - Remotion's internal CLI parser in `@remotion/renderer/dist/get-codec-name.js` enforces that specifying `--crf` disables NVENC and forces CPU `libx264`.
   - To enforce GPU NVENC on Windows with RTX 2060, CLI commands must strictly specify:
     `--codec=h264 --hardware-acceleration=if-possible --video-bitrate=6000k`
   - **Windows PowerShell Execution Policy**: Automated batch scripts must invoke `npx.cmd` or direct Node entrypoint (`node node_modules/@remotion/cli/remotion-cli.js`) to avoid `PSSecurityException: UnauthorizedAccess` script execution traps on Windows hosts.

---

## 3. Retention Hook & Visual-Narrative Engineering (R2)

### 3.1 The Universal 3-Tier Procedural Teaser Hook Engine
To immediately arrest the 56.25% viewer abandonment within the first 71 seconds, every *Forensic Files* episode must begin with an authentic, high-impact **25.0-Second Procedural Teaser Hook**.

#### Empirical Transcript Analysis & The Backlog Fallback Requirement:
An exhaustive empirical analysis of the entire repository transcript database (127 transcript files across `episodes/*/ho_so_tai_lieu/*transcript*.json`) revealed a critical architectural reality:
- **0 out of 127 episodes (0.00%)** contain a 911 dispatch call or emergency dispatcher recording in the opening 40 seconds.
- **98 out of 127 episodes (77.17%)** contain **zero** mention of 911 anywhere in the entire episode.
- Forensic Files predominantly investigates cold cases, toxicological poisonings (arsenic, thallium, antifreeze), insurance fraud, missing persons discovered months/years later by hikers, and hit-and-runs where no 911 call was ever placed.

Consequently, hardcoding a bespoke 911 dispatch call is viable only for specific episodes (such as S14E05). For unattended 0-click batch processing of the 47 Season 13 backlog episodes, the architecture formalizes the **Universal 3-Tier Procedural Teaser Hook Engine**:

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                           UNIVERSAL 3-TIER PROCEDURAL TEASER HOOK ENGINE                         │
├──────────────────┬─────────────────────────────────────┬─────────────────────────────────────────┤
│ TIER             │ TRIGGER CONDITION                   │ AUDIO-VISUAL HOOK STRUCTURE (0s - 25s)  │
├──────────────────┼─────────────────────────────────────┼─────────────────────────────────────────┤
│ Tier 1:          │ Authentic 911 call audio present in │ • 00:00-04.2: 45Hz sub-bass hit + 911   │
│ Authentic 911    │ episode archive / case dossier.     │   call + rotating emergency lights      │
│ Dispatch Hook    │ (e.g. S14E05 Ari Squire / Newman)   │ • 00:04.2-09.8: $5M murder thesis VO    │
│                  │                                     │ • 00:09.8-17.5: Rapid forensic montage  │
│                  │                                     │ • 00:17.5-22.0: Detective soundbite     │
│                  │                                     │ • 00:22.0-25.0: 3D logo slam into Act 1 │
├──────────────────┼─────────────────────────────────────┼─────────────────────────────────────────┤
│ Tier 2:          │ 911 absent; Whisper detects high-   │ • 00:00-03.5: 40-120Hz sub-bass riser + │
│ Detective Thesis │ salience investigator thesis quote  │   detective suspense quote              │
│ Suspense Hook    │ or broadcast-native "Up next..." in │ • 00:03.5-09.0: Cold open case clips    │
│ (Backlog Default)│ [0.0s - 10.0s]. (Most S13 episodes) │ • 00:09.0-17.5: Rapid 1.2s-1.8s montage │
│                  │                                     │ • 00:17.5-22.0: Climax anomaly reveal   │
│                  │                                     │ • 00:22.0-25.0: 3D logo slam into Act 1 │
├──────────────────┼─────────────────────────────────────┼─────────────────────────────────────────┤
│ Tier 3:          │ No 911 audio and no isolated        │ • 00:00-04.0: High-frequency mystery    │
│ Forensic Anomaly │ detective soundbite in opening acts.│   drone + "ONLY SCIENCE HAS THE ANSWERS"│
│ Teaser Hook      │ (Cold cases, historic poisonings)   │ • 00:04.0-17.5: Rapid 3-clip evidence   │
│                  │                                     │   montage (microscope, DNA, chemilum)   │
│                  │                                     │ • 00:17.5-22.0: Peter Thomas premise VO │
│                  │                                     │ • 00:22.0-25.0: 3D logo slam into Act 1 │
└──────────────────┴─────────────────────────────────────┴─────────────────────────────────────────┘
```

#### Reference Implementation: Tier 1 Execution Table (S14E05 *A Squire's Riches*):

| Timeline Interval | Visual Track (Tang 2 / Tang 3) | Audio Track (Track V1 & Sound Design) | On-Screen Graphic / Text Overlay |
| :--- | :--- | :--- | :--- |
| **00:00.00 – 00:04.20** | Flashes from black into burning garage night footage; rotating emergency lights. | **45 Hz Sub-bass Impact Boom** (`-2.5 dBTP`) + authentic 911 call: *"911, what's your emergency? — My garage is engulfed in flames!"* | `"LAKE BARRINGTON, ILLINOIS"`<br>(Bebas Neue Gold, Y=820, 6px black stroke) |
| **00:04.20 – 00:09.80** | Split-screen: Left = Suspect Ari Squire portrait; Right = Innocent victim Justin Newman portrait. | Narrator VO: *"Contractor Ari Squire faked his own death for a five-million-dollar insurance fortune..."* + metallic blade scrape. | Crimson Warning Banner:<br>`"THE $5,000,000 BODY SWAP"` (Y=480) |
| **00:09.80 – 00:17.50** | Rapid Forensic Montage (1.3s–1.6s cuts):<br>1. Burned truck chassis.<br>2. Comparative dental X-ray.<br>3. Home Depot surveillance clip.<br>4. Missing person bulletin. | Narrator VO: *"...and Justin Newman was targeted simply because he shared the same face. But science exposed the truth."* + 120 BPM staccato synth pulse. | Fast kinetic subtitles locked to Whisper word timestamps. |
| **00:17.50 – 00:22.00** | Forensic dental cast highlighting missing molar filling; coroner examining airway soot. | Detective soundbite: *"The burned body under the truck... was not Ari Squire."*<br>**SUDDEN SILENCE**: 0.4s audio mute on the reveal words. | Yellow Alert Box:<br>`"BODY IDENTIFICATION: NEGATIVE"` |
| **00:22.00 – 00:25.00** | Forensic Files 2026 3D metallic logo slam; smooth dip-to-black transition into Act 1. | Master documentary theme music intro hits at full dynamic power (`-14.0 LUFS`). | Official Gold 3D Typography:<br>`"FORENSIC FILES 2026"` |

---

### 3.2 Semantic Visual-Narrative Alignment Engine

#### The Cognitive Dissonance Failure Mode:
When a narrator discusses specialized forensic evidence (e.g., GC-MS toxicology, STR DNA electropherograms, antemortem dental comparisons), displaying irrelevant generic stock footage (e.g., a modern glass skyscraper, highway traffic, or a hospital surgery room) destroys viewer immersion and triggers immediate drop-off.

#### Technical Implementation: `Atomic Compound Noun Lock` & `ActionLevelVetoEngine`
In `Forensic_Files_iOS27_App/core/adapters/spacy_chunker_adapter.py`, the system enforces a strict four-stage semantic protection architecture:

```
[Spoken Narration Text]
       │
       ├──► 1. spaCy NER & Dependency Parser ────► Isolates PERSON, GPE, ORG; resolves negation deps (`neg`)
       │
       ├──► 2. ATOMIC_COMPOUND_NOUNS Scanner ─────► Regex locks polysemous compound true crime nouns
       │       (e.g., "river bank", "power plant", "cell phone", "duct tape", "blood spatter")
       │
       ├──► 3. False-Friend Masking Engine ───────► Masks matched compounds so sub-tokens CANNOT leak
       │       (e.g., "chainsaw" masks out "chain" so "silver necklace" NEVER matches)
       │
       └──► 4. ActionLevelVetoEngine ─────────────► Applies negative category vetoes and contextually
                                                    gates the +14.0 forensic pathology bonus.
```

#### Deterministic Rules & Invariants:
1. **Named Entity Recognition (NER) Lock**: spaCy must run with full NER enabled (`never pass disable=["ner"]`). Victim/suspect names and crime locations are locked as indivisible units.
2. **Compound Noun Atomicity & Polysemy Resolution**: Multi-word terms must never be decomposed into individual words.
3. **Polysemy Disambiguation Table**:
   The engine enforces contextual compound noun locks to permanently eliminate false-friend collisions:

   | Ambiguous Token | False-Friend Collision Hazard | Disambiguation Rule & Compound Lock | Enforced Asset Match |
   | :--- | :--- | :--- | :--- |
   | `bank` | Financial bank vault, cash teller, ATM | Must match `"river bank"`, `"creek bank"`, `"stream bank"`, or co-occur with water/body recovery tokens. | Riverbank, water reeds, muddy shoreline (vetoes bank vaults). |
   | `tissue` | Grieving witness wiping tears with facial Kleenex | Must match `"biological tissue"`, `"human tissue"`, or co-occur with `"sample"`, `"biopsy"`, `"organ"`, `"coroner"`. | Histology slide, pathology lab (vetoes paper facial tissue; prevents pathology bonus during weeping). |
   | `cell` | Prison jail cell, penitentiary bars | Must match `"cell phone"`, `"cellular phone"`, or `"biological cell"`. | Mobile phone tower, call log records, cellular antenna. |
   | `plant` | Botanical houseplant, greenhouse foliage | Must match `"power plant"`, `"treatment plant"`, `"chemical plant"`, `"manufacturing plant"`. | Industrial facility, factory exterior, electrical substation. |
   | `cast` | Theater/movie actor cast, orthopedic broken bone plaster | Must match `"plaster cast"`, `"dental cast"`, `"tire track cast"`, `"footwear cast"`. | Forensic impression mold, silicone impression cast. |
   | `court` | Basketball court, tennis court, royal courtyard | Must match `"appellate court"`, `"district court"`, `"supreme court"`, `"courtroom"`. | Judge gavel, judicial bench, legal docket. |

4. **Contextual Gating for Forensic Pathology Bonus (`+14.0`)**:
   - The `+14.0` ontology bonus for `FORENSIC_PATHOLOGY_PROCEDURES` is strictly context-gated: awarded ONLY when `FORENSIC_ANALYSIS_ACTIVE == True` (i.e. narration is delivered by the medical examiner, coroner, toxicologist, or lab investigator discussing laboratory physical evidence).
   - If the active speaker is identified as a witness, family member, or defendant during courtroom/interview testimony, the pathology bonus is **STRICTLY SUPPRESSED (0.0 bonus)**, preventing grotesque autopsy tables or microscopes from appearing during a crying mother's emotional testimony.

5. **Negation Scope Resolution in `spacy_chunker_adapter.py`**:
   - The engine enforces a spaCy dependency parse check for negation modifiers (`dep_ == "neg"`, e.g., `"not"`, `"never"`, `"no"`, `"neither"`, or phrases `"ruled out"`, `"without"`).
   - If a weapon keyword (`gun`, `handgun`, `pistol`, `rifle`, `knife`) is modified by a negation dependency (e.g. *"Police confirmed the victim had not been shot with a handgun"*), the system resolves the negation scope and enforces a **MANDATORY WEAPON VETO (`FIREARM_ONTOLOGY_VETO`)**. Handguns or firearm B-roll are strictly banned on that timeline slot.

6. **Historical Anachronism Contextual Adaptation**:
   - Categorical vetoes against vintage props (e.g. typewriters) are contextually relaxed when the case dossier dates the crime prior to 1985 or when Questioned Document examination is active in the narrative.

7. **Action-Level Category Vetoes**:
   - `CLINICAL_SURGICAL_PROCEDURES` (**Strictly Banned**): Hospital surgery, open incisions, heart monitors, green surgical scrubs. Vetoed on all non-medical malpractice cases.
   - `FORENSIC_PATHOLOGY_PROCEDURES` (**Prioritized**): Pathologists, microscopes, DNA pipetting, autopsies, UV light, luminol, fingerprint comparison. Automatically receives the context-gated **`+14.0` ontology score bonus**.
   - `FIREARMS` / `BLADED_WEAPONS` / `TRAFFIC_COLLISION`: 100% vetoed unless the case dossier confirms shooting, stabbing, or vehicular accident.

---

### 3.3 The 3-Stage Visual Pacing Model
The timeline architecture enforces a dynamic 3-Stage Pacing Model across every 20-minute episode:

```
[00:00] ─── Stage 1 (Beat-Synced Hook) ───► [00:20] ─── Stage 2 (Real-Case Opening) ───► [02:30] ─── Stage 3 (Body & Breakthrough) ───► [End]
  • 1.2s - 2.8s fast cuts                    • 2.2s - 3.5s steady pace                    • Evidence holds: >= 2.2s
  • Native transitions (Dissolve, Dip)       • 100% Authentic Case Visuals                • Witness cutaways: 2.0s - 4.0s (>=15 cuts)
  • 100% Authentic Case Visuals              • 0% Generic Stock Video_Vu_An               • Act 3 (>= 750s) sustained holds: >= 3.8s
  • Sound design sub-bass impacts            • Coupled audio (Track V1)                   • 100% coverage outside witness cuts
```

- **Stage 1 (`00:00 – 00:20` / `0.0s – 20.0s`)**: High-tempo dopamine hook. Rapid cuts (`1.2s – 2.8s`) synchronized to audio beats with native transitions (Dissolve, Dip-to-Black). Halts viewer scroll reflex.
- **Stage 2 (`00:20 – 02:30` / `20.0s – 150.0s`)**: Authentic case establishment. **`0%` generic stock `Video_Vu_An`** allowed. 100% authentic case visuals (`COLD_OPEN_CASE_VIDEO` + `PUBLIC_CASE_IMAGE`). Establishes narrative credibility.
- **Stage 3 (`02:30 – End` / `150.0s – End`)**: Forensic breakdown & climax. Evidence displays held for $\ge 2.2\text{s}$ to allow viewer comprehension. Uncovered witness cutaways on Track V1 strictly bounded between `2.0s` and `4.0s` (minimum 15 cuts per episode). Act 3 ($\ge 750\text{s}$) holds increase to $\ge 3.8\text{s}$ to prevent visual fatigue during courtroom testimony.

---

### 3.4 4-Case Marathon Timeline Math & Dynamic Bridge Bumper

#### Mathematical Reconciliation of the 2-Hour Duration:
An empirical audit of the constituent assets revealed that attempting a 3-case marathon (1 Forensic Files at ~21m + 2 Paula Zahn tails at ~38m clean average) yields only **97.3 minutes (5,838 seconds)**—leaving an unacceptable **15 to 23-minute deficit** short of 2 hours.

To guarantee true 2-hour compilations (118 to 120 minutes / 7,080s to 7,260s), the pipeline formalizes the **4-Case Marathon Architecture** ($2\text{ FF} + 2\text{ PZ}$), matching verified production manifests (`marathon_paula_zahn_manifest.json`) and the ledger policy (`output_paula_zahn_tail/paula_zahn_usage_ledger.json`):

$$\text{Total Duration} = \underbrace{t_{\text{FF1}}}_{1,260\text{s}} + \underbrace{t_{\text{FF2}}}_{1,260\text{s}} + \underbrace{t_{\text{PZ1}}}_{2,280\text{s}} + \underbrace{t_{\text{PZ2}}}_{2,280\text{s}} + \underbrace{\sum t_{\text{bumpers}}}_{60\text{s}} = \mathbf{7,140\text{ seconds (119.0 minutes)}} \equiv \mathbf{2\text{ Hours}}$$

#### Dynamic 4.0–6.0s Motion Graphic Bridge Bumper with Active Hook Audio Overlap:
The legacy 8–12s static text countdown card created severe viewer drop-off at the 19:57 seam: narrative closure lowered viewer dopamine, while a silent countdown card coincided with YouTube's automated mid-roll ad placement engine, creating a compounded exit ramp.

To maintain viewer retention across episode boundaries, the pipeline deploys a **4.0 to 6.0-Second Dynamic Motion Graphic Bridge Bumper**:
1. **Visual Kinetic Motion**: Branded motion graphics displaying upcoming case metadata: `"NEXT CASE: THE MASTER KEY AMBUSH | FORENSIC FILES"` or `"NEXT CASE: ON THE CASE WITH PAULA ZAHN"`.
2. **Active Hook Audio Overlap**: Rather than fading to dead air, the upcoming case's high-stakes opening mystery line or detective soundbite plays *during* the transition riser ($40 \to 120\text{ Hz}$ sub-bass sweep), overlapping across the boundary seam by 1.5s–2.0s before the visual cut. The viewer's ear is hooked by the next mystery before their eyes perceive the transition.
3. **Mid-Roll Ad Safe-Zone Offset**: Chapter boundary markers are offset 45 seconds *into* the subsequent case, preventing YouTube's automated ad-placement algorithms from detecting an audio lull and inserting an intrusive commercial at the seam.

```text
+---------------------------------------------------------------------------------------------------+
| 2-HOUR FORENSIC INVESTIGATION MARATHON                                    [NEXT CASE IN: 04s]     |
|                                                                                                   |
| >>> CONTINUING COVERAGE: CASE 2                                                                   |
|                                                                                                   |
|     CASE NAME:     THE MASTER KEY AMBUSH (Jenna Verhaalen Investigation)                          |
|     CRIME TYPE:    College Student Homicide & Apartment Intrusion                                 |
|     FORENSICS:     Touch DNA Extraction & STR Profile Fingernail Scrapings                        |
|                                                                                                   |
| [AUDIO OVERLAP]: "We found touch DNA under her fingernails... and it matched                      |
|                  someone with master key access." (Plays over 40->120Hz sub-bass riser)           |
|                                                                                                   |
| [================================== DYNAMIC MOTION SWEEP ========================================] |
+---------------------------------------------------------------------------------------------------+
```

#### Standardized YouTube Description Chapter Timestamps:
```text
⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:
00:00:00 - Case 1: The $5,000,000 Body Swap (Justin Newman & Ari Squire | Forensic Odontology & Arson Autopsy)
00:21:00 - Case 2: The Master Key Ambush (Jenna Verhaalen | College Student Homicide & Touch DNA Dragnet)
00:42:00 - Case 3: On The Case Investigation: Vanished in the Night (Cold Case Homicide File Part 1)
01:20:30 - Case 4: On The Case Investigation: Silent Witness (Ballistics & Microscopic Trace Breakdown Part 2)
```

---

### 3.5 Competitor YouTube Packaging Standards & Policy Compliance

#### Overcoming Deceptive Metadata, Brand Impersonation & Template Blindness:
Standardizing thumbnails across 71 episodes by stamping an identical 34.5% static overlay (`"NEW 2026"`, `"FORENSIC | FILES"`) on 15-year-old broadcast reruns introduces severe operational risks:
- **YouTube Deceptive Metadata Policy**: Misrepresenting 2008 reruns as "NEW" releases triggers automated spam flags and viewer bounce rates within 15 seconds.
- **Template Blindness**: Browse viewers perceive identical crimson/gold badges across all catalog videos as duplicate content, depressing channel CTR.
- **Advertiser Demonetization**: Sensationalist death emojis (`💀`, `🆘`) trigger automated classifier demotion to the Yellow Dollar Sign (Limited Ads).

The architecture resolves these risks through **Dynamic Entity Styling** while preserving the high-CTR visual hierarchy:

```text
+---------------------------------------------------------------------------------------------------+
| [BADGE 1: REMASTERED 1080p]                                          [BADGE 2: COLD CASE / 2026]  |
| (x: 0..365, y: 0..235, -15° Angle)                                   (x: 930..1280, y: 0..175)    |
|                                                                                                   |
|                                 +-----------------------------+                                   |
|                                 |    HIGH-CONTRAST PORTRAIT   |                                   |
|                                 |  (Justin Newman - Zoom +28% |                                   |
|                                 |   Chiaroscuro 3.2:1 Ratio)  |                                   |
|                                 +-----------------------------+                                   |
|                                                                                                   |
|                                                 +---------------------------------------------+   |
|                                                 |        DISCIPLINE-CODED CALLOUT BANNER      |   |
|                                                 |           "THE $5M BODY SWAP"               |   |
|                                                 |     (x: 480..1240, y: 390..490, 6px Stroke) |   |
|                                                 +---------------------------------------------+   |
|                                                                                                   |
| [BADGE 3: INVESTIGATIVE BRAND LOGO]                                        [SAFE ZONE: TIMESTAMP] |
| (x: 35..910, y: 520..715, Gradient Shadow)                                 (x: 1080..1280, y: 640)|
+---------------------------------------------------------------------------------------------------+
```

#### Packaging Rules & Deterministic Standards:
1. **Ad-Friendly, High-Curiosity Title Formula (80–88 characters)**:
   Removes demonetizing death emojis while maintaining the intense curiosity gap:
   `The $5,000,000 Body Swap | Forensic Files Remastered True Crime Documentary`
   *(Alternative: `The Master Key Ambush | Forensic Files Remastered True Crime Documentary`)*
2. **Discipline-Coded Dynamic Color Theming**:
   To eliminate template blindness, badge accents and callout borders dynamically reflect the primary forensic science discipline of the case:
   - **Cyan (`#00E5FF`)**: Forensic Odontology, Bite Marks & Physical Impressions.
   - **Amber (`#FF9100`)**: Toxicology, GC-MS, Arson & Chemical Poisonings.
   - **Violet (`#D500F9`)**: DNA Dragnet, STR Profiling & Serology / Blood Spatter.
   - **Crimson (`#FF1744`)**: Ballistics, Firearms, Toolmarks & Violent Assaults.
   - **Emerald (`#00E676`)**: Digital Forensics, Document Examination & Micro-Fibers.
3. **Legitimate Value-Added Badge Descriptors**:
   - Badge 1 (Top-Left): `"REMASTERED 1080p"` or `"RESTORED AUDIO"` (validates genuine enhancement rather than false claims of new filming).
   - Badge 2 (Top-Right): Sub-genre indicator (`"COLD CASE"`, `"DNA DRAGNET"`, `"UNMASKED"`, or `"2026 EDITION"`).
   - Badge 3 (Bottom-Left): Distinctive investigative seal (`"FORENSIC | INVESTIGATION"`).
4. **Portrait Visual Dynamics**:
   Subject face scaled **`+28%`**, chiaroscuro lighting ratio **`3.2:1`**, unsharp mask factor **`1.38x`**, zero AI star watermarks (`✦`).
5. **22 Exact Entity Tags (467 / 500 characters)**:
   Includes case-specific entities (`Justin Newman`, `Ari Squire`, `Forensic Odontology`) ensuring high discoverability in YouTube Search.

---

## 4. Audio Separation, Music Replacement & DSP Mastering Pipeline (R2)

### 4.1 UVR5 GPU Vocal Isolation Pipeline (`Kim_Vocal_2.onnx`)
The vocal isolation architecture relies on MDX-Net TDF-Net (`Kim_Vocal_2.onnx`) executing on the RTX 2060 via DirectML/CUDA:

```
[Raw Broadcast Audio: 44.1kHz Stereo]
                 │
                 ▼
       STFT Spectrogram Bins (N_fft = 7680, hop = 1024, dim_f = 3072)
                 │
                 ▼
       MDX-Net TDF-Net Complex Spectrogram Separation [L_real, L_imag, R_real, R_imag]
                 │
                 ▼
       Inverse STFT Synthesis (_istft_chunk) + Overlap-Add (Hann Window)
                 │
                 ▼
       Isolated Dialogue Stem (0.00ms Drift, >99.4% Energy in 80-250Hz and 2-6kHz)
```

#### Performance Metrics & Invariants:
- **Separation Speed**: **20.5x to 24.8x real-time** (separates a 20-minute episode in ~58 to 68 seconds).
- **VRAM Footprint**: Full episodes are partitioned into $120.0\text{-second}$ macro-blocks with $1.0\text{-second}$ raised-cosine overlap-add, bounding GPU VRAM usage to $\le 2.05\text{ GB}$.
- **Phase Alignment**: Lip-sync drift is exactly **0.00 ms (0 samples)**.
- **Narrator Preservation**: Unlike destructive spectral gates that cause hollow "underwater" speech, MDX-Net reconstructs complex STFT phase bins, perfectly preserving narrator chest resonance ($85\text{ Hz} - 180\text{ Hz}$) and consonant sibilance ($4\text{ kHz} - 12\text{ kHz}$).

---

### 4.2 Dual-Tier Music Architecture

```
                                  ┌─────────────────────────────────────────┐
                                  │       DUAL-TIER MUSIC ARCHITECTURE      │
                                  └────────────────────┬────────────────────┘
                                                       │
                     ┌─────────────────────────────────┴─────────────────────────────────┐
                     ▼                                                                   ▼
       ┌───────────────────────────┐                                       ┌───────────────────────────┐
       │   TIER A: BACKLOG VELOCITY│                                       │   TIER B: FLAGSHIP RELEASES│
       │   YouTube Audio Library   │                                       │   Suno 4-Act True Crime   │
       ├───────────────────────────┤                                       ├───────────────────────────┤
       │ • 100% Offline (0-API)    │                                       │ • Custom 4-Act Progression│
       │ • Constant Bed (-11.5 dB) │                                       │ • Dynamic Climax Swells   │
       │ • std < 1.0 dB            │                                       │ • 5-Defect DSP Remediation│
       │ • 2000 Hz Low-Pass EQ     │                                       │ • Slew Limiter (2.70 dB)  │
       │ • Backlog 47 S13 Episodes │                                       │ • Flagship (e.g. S14E05)  │
       └───────────────────────────┘                                       └───────────────────────────┘
```

#### Tier A: Official YouTube Audio Library Constant Broadcast Bed
- **Application**: The 47 trapped Season 13 backlog episodes.
- **Acoustic Profile**: Constant broadcast bed set to **$-11.5\text{ dB}$ below speech** with standard deviation **$\text{std} < 1.0\text{ dB}$**.
- **Frequency Shaping**: 2nd-order Butterworth low-pass filter at $2000\text{ Hz}$ to prevent music highs from competing with dialogue sibilance.
- **Advantages**: 100% offline, zero API quota constraints, 0.00% Content ID risk, completely immune to syllabic pumping.

#### Tier B: Suno 4-Act True Crime Score with 5-Defect DSP Remediation
- **Application**: Flagship standalone releases (e.g. S14E05 remake).
- **The 5-Defect DSP Engine**:
  1. **Pause Vocal Bleed Suppression**: Adaptive speech-to-music SNR guard suppresses pause bleed by $\ge 24\text{ dB}$ to $\le -50\text{ dBFS}$ while protecting quiet witnesses via a phrase-level vocal leveler.
  2. **Decibel Slew Limiter**: Enforces asymmetric slew bounds ($S_{\text{rise}} = 15.0\text{ dB/s}$, $S_{\text{fall}} = 14.0\text{ dB/s}$) such that over any sliding $180\text{ ms}$ ($0.18\text{ s}$) window:
     $$\max \left|\Delta \text{dB}_{180\text{ms}}\right| \le 2.70\text{ dB}$$
     where $S_{\text{rise}} \times 0.18 = 2.70\text{ dB}$ and $S_{\text{fall}} \times 0.18 = 2.52\text{ dB} \le 2.70\text{ dB}$, matching the production implementation in `core/services/suno_dsp_remediation.py` (lines 207–224) and verified by unit test `test_06_fuzz_slew_limiter_pathological_step_and_bounds` in `tests/test_suno_dsp_fuzzer.py`. Eliminates rapid syllabic fluttering, gain stepping, and pumping artifacts while ensuring responsive ducking on speech onsets.
  3. **Monotonous Periodicity Removal**: Features **Beat-Grid Auto-Snap** (scans beat correlation between 35 Hz and 220 Hz) and a **180 Hz Frequency-Split Crossfader** (sub-bass $<180\text{ Hz}$ swaps across 0.40s; pads $>180\text{ Hz}$ crossfade across 3.5s), eliminating phase cancellation.
  4. **High-Frequency Treble Flashing Suppression**: Bandpass filter ($2\text{ kHz} - 16\text{ kHz}$) ducks air to $-28\text{ dB}$ during speech, opening only during prolonged visual scenes ($>1.5\text{s}$).
  5. **Physical Scene Foley Recovery**: Recovers transient sound effects (gunshots, gavel hits, siren whoops) with dual-window energy detection ($\text{RMS}_{\text{short}} / \text{RMS}_{\text{med}} > 2.1$) and a vocal sibilance veto, achieving $\ge 65\%$ peak transient retention.

---

### 4.3 Dual-Pass EBU R128 Loudness Mastering
All final audio streams undergo two-pass EBU R128 normalization:
- **Pass 1**: Analyze integrated loudness ($I$), loudness range ($LRA$), and True Peak ($TP$).
- **Pass 2**: Apply linear two-pass normalization via FFmpeg `loudnorm`:
  - **Integrated Loudness**: Target **$-14.5\text{ LUFS} \pm 0.5\text{ LUFS}$**.
  - **Loudness Range**: Target $LRA \le 11.0\text{ LU}$.
  - **True Peak**: Target $\le -2.50\text{ dBTP}$ for 2-hour marathon compilations (prevents inter-sample clipping across lossy AAC transcoders) and $\le -1.00\text{ dBFS}$ for standalone episodes.
  - **Resampling**: Resampled to $48,000\text{ Hz}$, 24-bit stereo, encoded as AAC-LC @ $192\text{ kbps}$ with video timescale 15360.

---

## 5. Paula Zahn Tail Production & Marathon Assembly Pipeline

### 5.1 The 5 Production Firewalls for Tail Content
Per `.agents/rules/paula_zahn_marathon.md`, all tail documentary content must satisfy 5 strict production firewalls:
1. **100% OK.ru HDTV Broadcast Video Sources**: Sourced exclusively as full 1080p/720p broadcast MP4 files. 0% audio-only RSS podcast MP3s.
2. **YuNet + 672-Dimensional Facial Embedding Host Firewall**:
   - Executes YuNet face detector with canonical $96\times 112$ eye landmark alignment.
   - Computes 672-dimensional feature vector (512-dim 3D HSV histogram + 144-dim grayscale histogram + 16-dim Sobel gradient).
   - Vetoes any candidate frame with cosine similarity $\ge 0.55$ against the reference bank of Paula Zahn vectors (`assets/models/paula_zahn_references/*.npy`) per `.agents/rules/paula_zahn_marathon.md` line 17 and `scripts/harvest_paula_zahn_photos.py` lines 452, 462, 541, 551 (enforcing `pz_threshold = 0.55` at both 1.00x and 1.08x Ken Burns zoom simulation across full unconstrained canvas).
   - Studio Talking Head Veto: Detects dark studio corner luma ($TL < 30$, $TR < 50$), centered interview geometry ($fa \ge 0.035$), and absent pillarbox borders.
3. **Phương Án 1 Static Case Photo Loop**:
   - 8 authentic case photos per episode (`dHash > 15`).
   - Rendered on oversized $2112\times 1188$ canvas with darkened Gaussian blurred sidebars ($\sigma = 28.0$, $0.60\times$ luma) and $20\text{px}$ soft drop shadows.
   - Sub-pixel float32 affine transforms (`cv2.warpAffine` + `cv2.INTER_CUBIC`, zoom $1.00\times \leftrightarrow 1.10\times$ at $30\text{ fps}$, cyclic $1.0\text{s}$ cosine crossfades).
   - Multiplexed via `ffmpeg -stream_loop -1 -c:v copy` into storage-optimized master loops ($850\text{ MB} - 920\text{ MB}$ per 40-minute episode, saving $>100\text{ GB}$ across the catalog).
4. **Phonetic Faster-Whisper Host Purge**:
   - Transcribes audio using `faster-whisper large-v3-turbo` on CUDA float16 with beam size 5.
   - Strips 100% of Paula Zahn host monologues, network promos, and closing sign-offs.
5. **Virgin Pool Anti-Repeat Ledger**:
   - Managed via `output_paula_zahn_tail/paula_zahn_usage_ledger.json` (and its cryptographic seal `output_paula_zahn_tail/paula_zahn_usage_ledger.json.sha256`).
   - Enforces Tier 1 Virgin Pool selection ($0$ repeated tail episodes across the first 10 marathons).
   - Enforces unordered pair-permutation locks ($\{A, B\} \equiv \{B, A\}$) with cooldown $\ge 3$ across adjacent compilations.

---

### 5.2 Lossless FFmpeg Concat Demuxer Stream Copy (`-c copy`) & Chapter Injection Pipeline

Stream copy (`-c copy`) transfers demuxed packets directly to the MP4 container muxer without invoking any video decoder or encoder, completely bypassing NVENC and eliminating generation loss. NVENC hardware encoding is strictly utilized during Phase 4 composition rendering, whereas Phase 5 assembly operates via packet stream copy in $< 45$ seconds.

```
┌─────────────────────────────────┐
│ Part 1: Forensic Files Case 1   │ (1920x1080, 30fps, timescale 15360, High@L4.0, AAC 48k)
└────────────────┬────────────────┘
                 │
                 ▼
┌─────────────────────────────────┐
│ Bridge Bumper 1 (5.0s)          │ (Active Hook Audio Overlap, matching timescale/profile)
└────────────────┬────────────────┘
                 │
                 ▼
┌─────────────────────────────────┐
│ Part 2: Forensic Files Case 2   │ (1920x1080, 30fps, timescale 15360, High@L4.0, AAC 48k)
└────────────────┬────────────────┘
                 │
                 ▼
┌─────────────────────────────────┐
│ Bridge Bumper 2 (5.0s)          │ (Active Hook Audio Overlap, matching timescale/profile)
└────────────────┬────────────────┘
                 │
                 ▼
┌─────────────────────────────────┐
│ Part 3: Paula Zahn Tail Case A  │ (1920x1080, 30fps, timescale 15360, High@L4.0, AAC 48k)
└────────────────┬────────────────┘
                 │
                 ▼
┌─────────────────────────────────┐
│ Bridge Bumper 3 (5.0s)          │ (Active Hook Audio Overlap, matching timescale/profile)
└────────────────┬────────────────┘
                 │
                 ▼
┌─────────────────────────────────┐
│ Part 4: Paula Zahn Tail Case B  │ (1920x1080, 30fps, timescale 15360, High@L4.0, AAC 48k)
└────────────────┬────────────────┘
                 │
                 ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│ Robust FFmpeg Concat Demuxer:                                                    │
│ `ffmpeg -f concat -safe 0 -i concat_manifest.txt -c copy`                        │
│ `-avoid_negative_ts make_zero -fflags +genpts -movflags +faststart`              │
│ + FFMETADATA Chapter Marker Muxing                                               │
└────────────────┬─────────────────────────────────────────────────────────────────┘
                 │
                 ▼
┌──────────────────────────────────────────────────────────────────────────────────┐
│ Final Master Deliverable: `output_marathon_2h/Forensic_Files_S14E05_2H.mp4`      │
│ (Exact duration: 7,140.0s [119.0 min], Execution: < 45s, Zero Re-encode Loss)   │
└──────────────────────────────────────────────────────────────────────────────────┘
```

#### Stream Duration Alignment & Robust Concat Command Protocol:
1. **Stream Duration Matching Tolerance Invariant**:
   To prevent cumulative presentation timestamp (PTS) drift across subsequent segments, all constituent video files must undergo duration validation prior to concatenation:
   $$\left|t_{\text{audio}} - t_{\text{video}}\right| \le 0.033\text{ s (1 frame at 30 fps)}$$
   Any file exceeding 33.3ms duration discrepancy must be re-padded with silent audio samples or trimmed by 1 video frame before entry into `concat_manifest.txt`.
2. **Container Parameter Harmonization**:
   All segments must share identical container properties:
   - Video Timescale: `15360`
   - Video Profile / Level: `High`, `Level 4.0`
   - Pixel Format & Color Space: `yuv420p`, BT.709 limited TV range
   - Audio: AAC-LC stereo @ 48,000 Hz, 192 kbps
3. **Prevention of Non-Monotonic DTS & Desync via Robust Concat Flags**:
   Naive stream copying across disparate sources risks timestamp resets, resulting in `Non-monotonic DTS` warnings, frozen video, and audio lead/lag. The production pipeline mandates:
   ```bash
   ffmpeg -f concat -safe 0 -i concat_manifest.txt \
     -c copy \
     -avoid_negative_ts make_zero \
     -fflags +genpts \
     -movflags +faststart \
     output_marathon_2h/Forensic_Files_S14E05_2H.mp4
   ```
   - `-avoid_negative_ts make_zero`: Automatically shifts presentation timestamps so all output streams start cleanly at $t = 0$.
   - `-fflags +genpts`: Regenerates missing or inconsistent packet presentation timestamps across boundary cuts.
   - **BOM-Free UTF-8 Manifest**: Manifest files must be written in standard UTF-8 without Byte Order Marks (`\xEF\xBB\xBF`) to prevent FFmpeg `unknown keyword '﻿file'` parse errors on Windows.

---

## 6. End-to-End Data Flow & Subagent-MCP Blueprint (R3)

### 6.1 End-to-End Data Flow Architecture Diagram

```
+=======================================================================================================================+
|                                    END-TO-END AUTOMATED 2-HOUR PIPELINE DATA FLOW                                     |
+=======================================================================================================================+

[ STAGE 1: INGESTION, DOSSIER & VOCAL SEPARATION ]
  Raw HDTV MP4 Source (downloads/) ─────────────────────────────────────────────────────────┐
                                                                                            │
  ├──► Subagent 1: Dossier & Photo Harvester ──► episodes/<EP>/ho_so_tai_lieu/case_dossier.json
  │                                          ──► episodes/<EP>/nan_nhan/ (>=2 faces)        │
  │                                          ──► episodes/<EP>/hung_thu/ (>=2 faces)        │
  │                                          ──► episodes/<EP>/chung_cu_phap_y/ (>=8 items) │
  │                                                                                         │
  └──► Subagent 2: GPU UVR5 Isolation (Kim_Vocal_2.onnx) ───────────────────────────────────┘
       ├──► Isolated Dialogue Stem WAV (44.1kHz, 0.00ms drift)
       └──► Residual Music / Sound Effects Stem WAV

                                         │
                                         ▼
[ STAGE 2: AUDIO SYNTHESIS & EBU R128 MASTERING ]
  Dialogue Stem + SFX + Music Source:
  ├──► Mode A (Batch Backlog): YouTube Audio Library Constant Bed (-11.5 dB, 2000Hz Low-Pass)
  │    OR
  └──► Mode B (Flagship Standalone): Suno 4-Act Score + 5-Defect DSP Remediation
       │
       ▼
  Two-Pass EBU R128 Normalization (`loudnorm`)
  └──► `episodes/<EP>/thanh_pham_kiem_dinh/audio_mastered_isolated_vocals.wav` (-14.5 LUFS, TP <= -2.5 dBTP)

                                         │
                                         ▼
[ STAGE 3: REMOTION COMPOSITION & MCP VISUAL VERIFICATION ]
  Subagent 3: Remotion Manifest Compiler (`compile_remotion_timeline.py`)
  ├──► Compiles `draft_content.json` / `visual_script.json` ➔ `Remotion_Studio/public/timelines/sXXeYY.json`
  ├──► Track V1: Broadcast Video (Conditional DAR Zoom / 16:9 Original)
  ├──► Track V2: Overlay Slots (100% full-bleed, alternating ~2.0%/s Ken Burns, 3-Stage Pacing)
  └──► Track T1: Lower-Thirds & Forensic Badges

  MCP Visual Inspection Loop (`remotion-mcp-studio` via REST `:3123`):
  ├──► Agent calls `POST http://127.0.0.1:3123/api/render/still` at [5.0s, 15.0s, 45.0s, 120.0s, 430.0s]
  └──► Subagent 5 verifies: 0% PIL text cards, 0% black frames, correct DAR, pHash > 10.

  Headless GPU NVENC Render:
  └──► `npx remotion render src/index.ts ForensicFiles-SXXEYY episodes/<EP>/video_xuat/Forensic_Files_SXXEYY_V4.mp4`
       (`--codec=h264 --hardware-acceleration=if-possible --video-bitrate=6000k`)

                                         │
                                         ▼
[ STAGE 4: MARATHON CONCATENATION & PACKAGING ]
  Subagent 4: Marathon Assembly Engine
  ├──► Reads `output_paula_zahn_tail/paula_zahn_usage_ledger.json` ➔ Assigns FF1 + FF2 + Virgin PZ1 + PZ2 Tail Videos
  ├──► Injects 5.0s Branded Bridge Bumpers (Audio Riser + Active Hook Overlap)
  ├──► Generates FFMETADATA chapter index
  ├──► Executes FFmpeg Concat Demuxer (`-c copy -avoid_negative_ts make_zero -fflags +genpts`) in < 45s ➔ `output_marathon_2h/`
  └──► Generates `@AmericanMonster-h7y` 3-Badge Thumbnail (1280x720) + Title + 22 Tags
       └──► SHA-256 Cryptographic Seal ➔ `quality_audit_report.json.sha256`
+=======================================================================================================================+
```

---

### 6.2 Subagent Roles & MCP Communication Protocols

The production ecosystem is orchestrated across 5 specialized subagents communicating via structured files and dedicated MCP tools:

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                   SUBAGENT ORCHESTRATION ROLES                                   │
├────────────────────┬──────────────────────────────────┬──────────────────────────────────────────┤
│ SUBAGENT           │ CORE RESPONSIBILITY              │ MCP & SCRIPT TOOL INTERFACES             │
├────────────────────┼──────────────────────────────────┼──────────────────────────────────────────┤
│ Subagent 1:        │ Legal case dossier extraction,   │ • `forensic-files-mcp-studio`            │
│ CaseDossierService │ real victim/perpetrator portraits│ • `mcp_list_episodes_and_broll`          │
│                    │ and forensic science exhibits    │ • `scripts/harvest_case_photos.py`       │
├────────────────────┼──────────────────────────────────┼──────────────────────────────────────────┤
│ Subagent 2:        │ Vocal isolation, music removal,  │ • `remotion_isolate_vocals_in_segments`  │
│ AudioScriptService │ 5-defect DSP mastering & EBU R128│ • `scripts/detect_and_remove_music_uvr5` │
│                    │ loudness compliance              │ • `core/services/suno_dsp_remediation.py`│
├────────────────────┼──────────────────────────────────┼──────────────────────────────────────────┤
│ Subagent 3:        │ Semantic B-roll matching, noun   │ • `remotion-mcp-studio`                  │
│ VisualMatchService │ lock enforcement, 3-stage pacing │ • `remotion_update_overlay_slot`         │
│                    │ and timeline JSON compilation    │ • `scripts/compile_remotion_timeline.py` │
├────────────────────┼──────────────────────────────────┼──────────────────────────────────────────┤
│ Subagent 4:        │ Headless GPU rendering, marathon │ • `remotion_render_video` via REST :3123 │
│ CompositionService │ concatenation, chapter metadata, │ • `scripts/generate_2hour_marathon.py`   │
│                    │ and 3-badge thumbnail packaging  │ • `scripts/render_portrait_thumbnail.py` │
├────────────────────┼──────────────────────────────────┼──────────────────────────────────────────┤
│ Subagent 5:        │ 8-Gate Adversarial Quality Audit │ • `forensic-adversarial-auditor`         │
│ Supreme Gatekeeper │ with strict binary veto authority│ • `audit_episode_adversarial.py`         │
│                    │ and cryptographic SHA-256 seal   │ • REST HTTP Frame Inspector              │
└────────────────────┴──────────────────────────────────┴──────────────────────────────────────────┘
```

#### Protocol Specification: Decoupled REST HTTP Preview Bridge & MCP Server Refactoring
To permanently eliminate the stdio JSON-RPC protocol corruption bug, `Remotion_Studio/mcp_server.mjs` is refactored at line 382 and line 399:

1. **The In-Process Stdio Bug**:
   Previously, `mcp_server.mjs` directly invoked `renderStillPreview(args)` and `renderVideoSegment(...)` from `core_editor.mjs`. This caused `@remotion/bundler` and Chromium renderer to run inside the MCP server's Node.js process, spewing Webpack compilation progress ("Bundling 100%") to `process.stdout` and corrupting the JSON-RPC framing required by IDE subagents.
2. **Refactored HTTP Client Proxy Implementation**:
   `mcp_server.mjs` now acts strictly as an HTTP client, proxying requests to the background REST daemon running on `http://127.0.0.1:3123`:
   ```javascript
   // Remotion_Studio/mcp_server.mjs (Line 382 refactored)
   server.tool(
     "remotion_render_still_preview",
     "Render preview frame via REST HTTP daemon to shield MCP stdio from bundler logs.",
     StillPreviewInputSchema,
     async (args) => {
       const resp = await fetch("http://127.0.0.1:3123/api/render/still", {
         method: "POST",
         headers: { "Content-Type": "application/json" },
         body: JSON.stringify(args),
       });
       return jsonResult(await resp.json());
     }
   );

   // Remotion_Studio/mcp_server.mjs (Line 399 refactored)
   server.tool(
     "remotion_render_video",
     "Render video segment via REST HTTP daemon with NVENC hardware acceleration.",
     VideoRenderInputSchema,
     async (args) => {
       const resp = await fetch("http://127.0.0.1:3123/api/render/video", {
         method: "POST",
         headers: { "Content-Type": "application/json" },
         body: JSON.stringify({
           ...args,
           hardwareAcceleration: "if-possible",
           videoBitrate: "6000k",
         }),
       });
       return jsonResult(await resp.json());
     }
   );
   ```
3. **Daemon Request / Response Specification**:
   - **Daemon Endpoint**: `http://127.0.0.1:3123/api/render/still`
   - **Request**:
     ```json
     POST /api/render/still HTTP/1.1
     Host: 127.0.0.1:3123
     Content-Type: application/json

     {
       "compositionId": "ForensicFiles-S14E05",
       "timeSec": 7.5,
       "showDebugHud": true
     }
     ```
   - **Response**:
     ```json
     HTTP/1.1 200 OK
     Content-Type: application/json

     {
       "status": "success",
       "compositionId": "ForensicFiles-S14E05",
       "frame": 225,
       "timeSec": 7.5,
       "imagePath": "d:\\True_Crime_Documentary_Full_Package\\Remotion_Studio\\out\\preview_7.5s.jpg",
       "renderDurationMs": 1420
     }
     ```
   - **Benefit**: Zero bundler or compiler output ever touches standard output, completely protecting the MCP client session from crashes or frame corruption.

---

## 7. 47-Episode Season 13 Backlog Migration Roadmap (R3)

### 7.1 Phased Execution Schedule
All 47 trapped Season 13 episodes (`S13E04` through `S13E50`) already have valid `draft_content.json` files and complete canonical asset trees. The 5-phase automated migration executes without human intervention:

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                         5-PHASE S13 BACKLOG AUTOMATED MIGRATION ROADMAP                          │
├─────────┬────────────────────────────┬─────────────────────────────┬─────────────────────────────┤
│ PHASE   │ ACTION & ENGINE            │ THROUGHPUT & DURATION       │ VERIFICATION GATE           │
├─────────┼────────────────────────────┼─────────────────────────────┼─────────────────────────────┤
│ Phase 1 │ Universal Manifest         │ ~1.5s per episode           │ Schema compliance against   │
│         │ Compiler (Python script)   │ Total: ~1.2 minutes         │ `Remotion_Studio/schema.ts` │
├─────────┼────────────────────────────┼─────────────────────────────┼─────────────────────────────┤
│ Phase 2 │ GPU UVR5 Separation +      │ ~65s per episode            │ EBU R128 (-14.5 LUFS),      │
│         │ YouTube Broadcast Bed Mix  │ Total: ~50 minutes          │ True Peak <= -2.5 dBTP      │
├─────────┼────────────────────────────┼─────────────────────────────┼─────────────────────────────┤
│ Phase 3 │ Headless MCP Visual        │ ~2.0s per episode           │ 0% PIL cards, pHash > 10,   │
│         │ Frame Inspection (REST)    │ Total: ~1.5 minutes         │ correct DAR framing         │
├─────────┼────────────────────────────┼─────────────────────────────┼─────────────────────────────┤
│ Phase 4 │ Headless GPU NVENC Batch   │ 4.7–10 fps (avg ~6 fps)     │ 1080p 30fps MP4 in          │
│         │ Render (Remotion 4.0 CLI)  │ ~1.5–2.0 hours per episode  │ `episodes/S13E*/video_xuat/`│
│         │                            │ Total: ~70–90 hours (queue) │ Checkpoint state recorded   │
├─────────┼────────────────────────────┼─────────────────────────────┼─────────────────────────────┤
│ Phase 5 │ 4-Case Marathon Assembly   │ ~45s per compilation        │ Virgin Pool PZ check,       │
│         │ + Competitor Packaging     │ Total: ~35 minutes          │ PASS 8/8 Adversarial Gates  │
└─────────┴────────────────────────────┴─────────────────────────────┴─────────────────────────────┘
```

#### Detailed Phase Execution Instructions:

1. **Phase 1: Universal Manifest Compiler Specification (`scripts/compile_remotion_timeline.py`)**:
   - **Purpose**: Translates CapCut PC v140.0.0 `draft_content.json` into Remotion composition schema (`Remotion_Studio/public/timelines/s13/s13e{XX}.json`), preserving microsecond timings, 4-track layering, and Ken Burns keyframes.
   - **Microsecond Timing Translation**: CapCut tracks record `target_timerange: {start, duration}` in integer microseconds ($\mu\text{s}$). The compiler computes exact floating-point seconds $t = \mu\text{s} / 1,000,000.0$ and frame index $F = \text{round}(t \times 30.0)$.
   - **Track Hierarchy & Z-Index Mapping**:
     - CapCut Track 0 (`Tầng 1`) $\rightarrow$ Remotion `mainTrack`: Maps the primary broadcast video segment, applying Conditional DAR scale and translation parameters (4:3 SD Zoom: `scale=1.3347458, transY=-0.0960452`; 16:9 HD: `scale=1.0, transY=0.0`).
     - CapCut Tracks 1..3 (`Tầng 2..4`) $\rightarrow$ Remotion `overlays` array: Maps B-roll case clips and case photographs. Each overlay receives an explicit `trackIndex` (2 for B-roll, 3 for forensic exhibits, 4 for portraits) to guarantee correct visual stacking.
   - **Ken Burns Bezier Keyframe Translation**:
     - CapCut stores photo animations in `common_keyframes` with property types `KFTypeScaleX`, `KFTypePositionX`, `KFTypePositionY`.
     - The compiler extracts bezier control points and maps them into Remotion CSS transform curves:
       `transform: scale(${scaleX}) translate(${posX}px, ${posY}px)`
       guaranteeing that alternating zoom rates $[1.55\%/\text{s}, 2.45\%/\text{s}]$ ($\Delta z \ge 0.055$) are perfectly preserved.
   - **Transition Translation**:
     - CapCut `materials.transitions` (Dissolve, Dip-to-Black) in Stage 1 ($0.0\text{s} - 20.0\text{s}$) are mapped to Remotion `<TransitionSeries>` crossfade components (`transitionFrames: 15`).
   - **Output Format**: Serializes JSON to `Remotion_Studio/public/timelines/s13/s13e{XX}.json` validated against `Remotion_Studio/src/schema.ts`.

2. **Phase 2: Batch Audio Separation & Bed Replacement**:
   - Executes `separate_full_episode_uvr5` on S13 sources, caching stems in `assets/suno_audio_library/stems_cache/`.
   - Mixes the *Official YouTube Audio Library Constant Broadcast Bed* (-11.5 dB, 2000 Hz low-pass) and applies two-pass EBU R128 normalization (`-14.5 LUFS`, $TP \le -2.50\text{ dBTP}$).

3. **Phase 3: Headless Visual Inspection via MCP REST Client**:
   - Dispatches HTTP requests to `http://127.0.0.1:3123/api/render/still` at seconds `[5.0, 15.0, 45.0, 120.0, 430.0, 900.0]`.
   - Verifies 0% PIL text cards, correct DAR framing, and pHash > 10 before committing GPU render time.

4. **Phase 4: Realistic Headless GPU NVENC Render & Staged Sequential Batch Queue**:
   - **Throughput Calibration**: Empirical benchmarks on the host RTX 2060 GPU show rendering throughput of **4.7–10.0 fps** (average ~6 fps, ~1.5–2.0 hours per 20-minute episode). Bottlenecks reside in Chromium headless DOM evaluation, `<OffthreadVideo>` C++ frame decoding, and Skia canvas compositing (hardware NVENC encodes frames instantaneously once rasterized).
   - **Staged Sequential Batch Queue Plan**:
     - Total workload for 47 episodes: **~70 to 90 hours** (executed as an automated background queue across ~3.5 days).
     - Execution Controller: `scripts/run_s13_batch_render.py` iterates sequentially through `S13E04` through `S13E50`.
     - Checkpoint Management: State is tracked in `episodes/s13_render_checkpoint.json` with fields `{ episode, status, render_duration_sec, output_file, sha256 }`.
     - Process Isolation & V8 Memory Reclamation: Each episode is rendered in a separate OS process via `npx.cmd` or direct Node entrypoint:
       ```bash
       node node_modules/@remotion/cli/remotion-cli.js render src/index.ts ForensicFiles-S13E04 \
         --codec=h264 \
         --hardware-acceleration=if-possible \
         --video-bitrate=6000k \
         --pixel-format=yuv420p \
         --color-space=bt709 \
         --output=episodes/S13E04/video_xuat/Forensic_Files_S13E04_V4_Full16x9.mp4
       ```
       OS process termination ensures 100% reclamation of Chromium tab textures and VRAM allocations between episodes.
     - Watchdog & Error Recovery: Automatically detects hung jobs (> 2.5 hours without frame advancement), terminates the child PID, and retries up to 2 times before logging to `render_failures.log`.

5. **Phase 5: Automated 4-Case Marathon Assembly & Packaging**:
   - Queries `output_paula_zahn_tail/paula_zahn_usage_ledger.json` to assign two virgin Paula Zahn tail episodes (`PZ1`, `PZ2`) paired with two Forensic Files episodes (`FF1`, `FF2`).
   - Slices 5.0-second Dynamic Bridge Bumpers with Active Hook Audio Overlap between episodes.
   - Concatenates losslessly via robust FFmpeg stream copy (`-c copy -avoid_negative_ts make_zero -fflags +genpts`).
   - Renders 1280x720 dynamic entity-styled 3-badge thumbnail, formats ad-friendly title and 22 tags, and runs `scripts/audit_episode_adversarial.py` to seal the release.

---

## 8. Compliance with 8 Quantitative Production Gates & Remotion Audit Adapter

To achieve final release certification, every episode deliverable must pass all 8 Quantitative Production Gates enforced by `scripts/audit_episode_adversarial.py`:

$$\text{Final Release Verdict} = \bigwedge_{i=1}^{8} \text{Gate}_i \equiv \text{PASS}$$

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
│                             THE 8 QUANTITATIVE PRODUCTION GATES                                  │
├────────┬─────────────────────────────────────────┬───────────────────────────────────────────────┤
│ GATE   │ NAME & INVARIANT RULE                   │ QUANTITATIVE ACCEPTANCE CRITERIA              │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 1 │ Provenance & Zero Cannibalization       │ • 0 cannibalized slots (pHash distance > 10)  │
│        │ (`INV-1 / Rule 4`)                      │ • 0 synthetic PIL text cards (100% real photo)│
│        │                                         │ • 0 foreign landmark mismatches               │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 2 │ Conditional DAR V1 Framing              │ • 4:3 SD Source: scale=1.3347, trans_y=-0.096 │
│        │ & Coupled Audio (`INV-1 / Rule 1`)      │ • 16:9 HD Source: scale=1.0, trans_x=y=0.0    │
│        │                                         │ • 0 separate audio tracks, v1_volume = 1.0    │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 3 │ 3-Stage Pacing & Witness Bounds         │ • >= 5 transitions in [0.0s, 20.0s], 0 after  │
│        │ (`INV-3 / Rule 3`)                      │ • 0% generic stock Video_Vu_An in [0, 150s]   │
│        │                                         │ • Stage 3 witness cuts strictly in [1.95,4.05]│
│        │                                         │ • Act 3 (>= 750s) overlay hold >= 3.78s       │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 4 │ Semantic Action-Veto & Active Speaker   │ • 0 unauthorized weapons, crashes, surgeries  │
│        │ (`INV-4 / Rule 4`)                      │ • 0 intra-episode BROLL_VIDEO repeats         │
│        │                                         │ • Unsynced witness face violations == 0       │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 5 │ Alternating ~2.0%/s Photo Zoom          │ • 100% case photos carry zoom keyframes       │
│        │ (`INV-5 / Rule 5`)                      │ • 1.55%/s <= zoom speed <= 2.45%/s            │
│        │                                         │ • >= 14 distinct case photos, max_uses <= 2   │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 6 │ Multi-Track Structural Integrity        │ • 4 video tracks (Tầng 1..4), 0 audio tracks  │
│        │ (`INV-2 / Rule 2 & 5`)                  │ • 100% original brightness (alpha = 1.0)      │
│        │                                         │ • Valid timeline schema & project index       │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 7 │ Canonical 9-Folder Tree & Quotas        │ • nan_nhan/ >= 2 real human faces             │
│        │ (`INV-7 / Rule 7`)                      │ • hung_thu/ >= 2 real human faces             │
│        │                                         │ • chung_cu_phap_y/ >= 8 items                 │
│        │                                         │ • boi_canh/ >= 6, cold_open/ >= 18            │
├────────┼─────────────────────────────────────────┼───────────────────────────────────────────────┤
│ Gate 8 │ YouTube Competitor Packaging & Seal     │ • High-CTR Title (80-88 chars, curiosity gap) │
│        │ (`INV-6 / Rule 6`)                      │ • 1280x720 dynamic entity thumbnail (3.2:1)   │
│        │                                         │ • 22 entity tags, timestamps in description   │
│        │                                         │ • Valid quality_audit_report.json.sha256 seal │
└────────┴─────────────────────────────────────────┴───────────────────────────────────────────────┘
```

#### The Remotion Timeline Audit Adapter Specification:
`scripts/audit_episode_adversarial.py` and `Forensic_Files_iOS27_App/core/services/adversarial_audit_service.py` are extended with a dedicated **Remotion Audit Adapter** allowing native validation of Remotion deliverables alongside legacy CapCut drafts:
1. **Engine Auto-Detection**: When `--engine remotion` is passed or when `Remotion_Studio/public/timelines/{season}/{episode}.json` is discovered, the audit service bypasses `draft_content.json` and evaluates the Remotion timeline JSON.
2. **Gate 2 Verification**: Directly parses `mainTrack` properties, verifying `scale = 1.3347458` and `transY = -0.0960452` for 4:3 SD sources, or `scale = 1.0` for 16:9 HD sources. Verifies that `audio_tracks` array is empty (0 audio tracks, coupled audio only).
3. **Gate 3 Verification**: Iterates through `overlays` array:
   - Verifies $\ge 5$ transitions occur within $[0.0\text{s}, 20.0\text{s}]$, with 0 transitions after 20.0s.
   - Verifies zero generic stock assets (`Video_Vu_An`) in Stage 2 ($[0.0\text{s}, 150.0\text{s}]$).
   - Verifies uncovered witness cutaway gaps on Track V1 fall strictly within $[1.95\text{s}, 4.05\text{s}]$ (minimum 15 cuts, separation $\ge 2.15\text{s}$).
   - Verifies Act 3 ($\ge 750\text{s}$) overlays sustain holds $\ge 3.78\text{s}$.
4. **Gate 5 Verification**: Validates image overlay slots for zoom animation:
   - Verifies that 100% of case photos carry keyframe arrays or zoom rates within $1.55\%/\text{s} \le \text{rate} \le 2.45\%/\text{s}$ with total $\Delta z \ge 0.055$.
   - Confirms video overlays have zero zoom keyframes.
   - Verifies $\ge 14$ distinct case photo assets with maximum usage count $\le 2$.
5. **Gate 6 Verification**: Validates Remotion structural composition:
   - Confirms 4 logical video layers (`mainTrack` as Layer 1, `overlays` partitioned into `trackIndex: 2, 3, 4`).
   - Confirms opacity/alpha $= 1.0$ (100% original brightness).
   - Validates JSON schema against `Remotion_Studio/src/schema.ts`.
6. **Binary Veto Authority**: Any defect across Gates 1–8 issues an immediate release veto and generates a remediation ticket in `remediation_tickets.json`.

---

## 9. Conclusion & Deployment Directives

The transition from Desktop CapCut PC GUI automation to the **Remotion 4.0 + FFmpeg NVENC** architecture resolves the core technical and operational bottlenecks of the True Crime Documentary production pipeline:
1. **100% Headless 0-Click Execution**: Unblocks the 47 trapped Season 13 episodes by eliminating desktop GUI dependencies, dialog traps, and registry race conditions, executing via a robust staged sequential batch queue (~70–90 hours on RTX 2060).
2. **Eradication of Retention Cliffs**: Eliminates the 56.25% drop at 71 seconds via the Universal 3-Tier Procedural Teaser Hook Engine and polysemy-locked semantic alignment, and eliminates the 25% drop at 19:57 via the 4-Case Marathon Architecture (118–120 min) and 4.0–6.0s Dynamic Motion Graphic Bridge Bumpers with Active Hook Audio Overlap.
3. **Studio-Grade Audio Fidelity**: Combines GPU UVR5 complex STFT vocal isolation with a dual-tier music architecture (YouTube Audio Library Bed for batch velocity, Suno 4-Act 5-Defect DSP with verified $15.0\text{ dB/s}$ / $14.0\text{ dB/s}$ slew limiting for flagship releases), delivering EBU R128 (-14.5 LUFS) broadcast compliance.
4. **Instant Verification via MCP & Robust Concat**: Protects protocol communication via the decoupled local REST HTTP API (`:3123/api/render/still`), while robust FFmpeg concat flags (`-avoid_negative_ts make_zero -fflags +genpts`) and $|t_{\text{audio}} - t_{\text{video}}| \le 0.033\text{ s}$ duration alignment guarantee flawless marathon concatenation without DTS corruption.

All production subagents, scripts, and verification suites must implement this architecture specification as the authoritative standard for all subsequent episode releases.
