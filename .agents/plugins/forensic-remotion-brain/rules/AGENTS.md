# Forensic Remotion V6.5 Closed-Loop Brain — Routing & Zero-Leak Contract

When producing, upgrading, auditing, rendering, assembling marathons, or checking publish readiness for *Forensic Files* (`S01..S14`, 402 episodes), follow this contract:

1. **Closed-Loop Single-Command Brain Routing (`v6.5.0`)**:
   - Run `scripts/forensic_brain_cli.py` (`status`, `acquire`, `produce`, `upgrade-v6`, `batch-draft`, `batch-warehouse`, `audit --strict-v6`, `render-approved --turbo`, `batch-render-approved --turbo`, `assemble-marathon`, `publish-check`) via `.venv\Scripts\python.exe -X utf8` (or the 11 `forensic-remotion-brain-mcp` `brain_*` tools).
   - Stage 0A fetches MP4s (`aria2c` 8x + `yt-dlp`), `trafilatura` enriches dossiers, `PySceneDetect` + `RapidOCR` enforces single-shot hygiene, `speaker_classifier_adapter` + `librosa_beat_adapter` + `forensic_noun_disambiguator` + Storyblocks MCP + `OpenCLIP+SigLIP` power Stages 0–4, Step 4.97b backfills 2.5D depth on swapped stills, and Stage 6 scans gavel clips directly while auto-invalidating warm audio when custom `suno_music/*.wav` arrive.

2. **Mandatory Pre-Render Gate, Runtime Locks & Stream-Copy Marathons (`0` Blind Renders)**:
   - Model episodes on **`S13E01` & `S05E01`** (`S13E01` frozen; `S14E05` V6.5 via `v6_visual_hygiene_manifest.json` `version >= 2`): stop at Stage 8 (`<EP>_PreRender_Draft_Player.html`, 2 `.jpg` proofs, `approval_token`), inspect proofs via `read_file`, and present the draft.
   - **Never** run full renders without explicit user `approval_token`. Full renders route via `render_remotion_episode.py` (GPU/episode mutex, timeouts, atomic JSON, fail-fast on `render_verification_report.json != "PASS"`, preserving `vocalIsolationSegments`). Assemble 2H marathons via `assemble-marathon` / `generate_2hour_marathon.py` (SHA-256 Virgin Pool ledger, `0` `TrackV1_Synced`, 2H chapters in `youtube_packaging.json`).

3. **Zero CapCut Mutation, Anonymity & Optical/Audio/GPU Invariants**:
   - Never mutate `CapCut_Drafts/` or `%LOCALAPPDATA%\CapCut\...\com.lveditor.draft\`; never create `Remotion_Studio/public/media/`.
   - Enforce `brightness=1.0`, `opacity=1.0`, `transitionFrames=0` after `20.0s`, `0` `Tang 4` repeats, `RapidOCR` chyrons, `0%` episode-ID/brand/title/`S13E01` leaks, `0.0px` TSX-HTML5 parity, `BELOW_NORMAL_PRIORITY_CLASS`, `torch/cv2 <= 2`, and `Audience + 8/8 + 10/10 V6 PASS`.
