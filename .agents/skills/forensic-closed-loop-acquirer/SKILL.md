---
name: forensic-closed-loop-acquirer
description: Orchestrate, verify, and troubleshoot the V6.4 4-stage Closed-Loop Upstream Media & Archival Acquisition pipeline (`aria2c` 8x HTTP Range + 402-episode `EpisodeCatalog` + `yt-dlp` unhosted broadcast fallback, `trafilatura` whitelisted archival dossier/portrait enrichment, `PySceneDetect` `AdaptiveDetector` + 1990s cross-dissolve single-shot hygiene, and `Storyblocks MCP` + `imagehash` + `OpenCLIP ViT-B-32` + `Google SigLIP` GPU B-roll auto-top-up). Use whenever acquiring missing raw Forensic Files episodes, enriching case dossiers or portraits from whitelisted legal/archival sites, verifying single-shot cold-open/scene cuts, topping up weak Tầng 4 B-roll slots, or auditing upstream GitHub toolchain readiness (`verify_upstream_toolchain.py`).
---

# Forensic Closed-Loop Acquirer (`V6.4.0`)

Eliminates manual upstream media hunting across all `402` *Forensic Files* catalog episodes while enforcing **0% broadcast cannibalization**, **0% stock/watermark/CAPTCHA violations**, **100% single-shot broadcast motion cuts**, and **RTX 2060 6GB GPU hygiene**.

---

## 1. 4-Stage Closed-Loop Upstream Architecture

```
[Episode ID: S01E01..S14E21 / SP01..SP06]
   │
   ├─► Stage 0A.1: Raw Broadcast Source Acquisition (core/services/closed_loop_acquirer.py)
   │     ├─ Tier 0: Local hit in Forensic_Files_iOS27_App/downloads/*.mp4 (<2ms)
   │     ├─ Tier 1: EpisodeCatalog (397/402 hosted Archive.org MP4s) via aria2c (-x8 -s8 -c)
   │     │          or HTTP 206 Range fallback + MD5/SHA1 + ffprobe >= 600s check
   │     └─ Tier 2: yt-dlp broadcast fallback (1020s..1850s runtime/title gate + h264_nvenc conform)
   │                covering the 5 unhosted catalog episodes or transient archive outages
   │
   ├─► Stage 0A.2: Whitelisted Archival Web Extraction (core/services/archival_web_extractor.py)
   │     ├─ trafilatura JSON extraction strictly across 9 whitelisted public-record/archival domains
   │     ├─ 0% CAPTCHA / Cloudflare Turnstile / bot-gate bypass (immediate SKIPPED_BOT_OR_CAPTCHA_GATE)
   │     └─ Portrait hunter: YuNet human face (>=1) + 0% bottom-right ✦ watermark + 1920x1080 16:9
   │        upper-focal Lanczos4 crop + imagehash (phash/dhash > 10) + ProvenanceAuditor check
   │
   ├─► Stage 0A.3: Broadcast Single-Shot Scene Hygiene (core/services/scene_boundary_detector.py)
   │     ├─ PySceneDetect (AdaptiveDetector + ContentDetector + ThresholdDetector)
   │     ├─ Custom 1990s broadcast gradual cross-dissolve & fade-through-black detector
   │     └─ Guarantees cold_open/ & boi_canh/ clips (>=2.45s) contain 0 internal cuts or dissolves
   │
   └─► Stage 0A.4: Smart Storyblocks MCP + Dual-Vision B-Roll Auto-Top-Up
         ├─ Idiom masking ("smoking gun" -> ballistics lab) + case_dossier proper-noun stripping
         ├─ Storyblocks MCP search -> ActionLevelVetoEngine + 2020s anachronism & cliché filtering
         ├─ FFmpeg GPU conform (-c:v h264_nvenc -preset p4, 1920x1080@30fps CFR, yuv420p, -an)
         ├─ imagehash (phash + dhash Hamming <= 6) perceptual dedup vs Video_Vu_An/ + ProvenanceAuditor
         └─ Incremental <1.0s index update (OpenCLIP ViT-B-32 + Google SigLIP) + CUDA VRAM flush
```

---

## 2. Diagnostic & Production CLI Reference

Always invoke commands with `.venv\Scripts\python.exe -X utf8`. Every script automatically injects `PKG_ROOT` at `sys.path[0]`, prepends `.venv\Scripts` to `PATH` (resolving `.venv\Scripts\aria2c.exe`), runs at `BELOW_NORMAL_PRIORITY_CLASS` (`0x00004000`), and caps `torch.set_num_threads(2)` / `cv2.setNumThreads(2)`.

### A. Verify Full Upstream Toolchain (`verify_upstream_toolchain.py`)
Audits every upstream GitHub tool, GPU provider, and workspace invariance guard in one JSON pass:
```powershell
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-closed-loop-acquirer\scripts\verify_upstream_toolchain.py --json
```
Checks performed:
1. `aria2c` (`1.37.0+` binary at `.venv\Scripts\aria2c.exe`, HTTP/HTTPS multi-connection support)
2. `yt_dlp` + `EpisodeCatalog` (`397` hosted -> `archive_org_aria2c`, `5` unhosted -> `ytdlp_broadcast_fallback` dry-run)
3. `trafilatura` offline structured HTML extraction + `archival_web_extractor.py` domain whitelist & CAPTCHA-skip guards
4. `scenedetect` (`AdaptiveDetector`, `ContentDetector`, `ThresholdDetector`) + `scene_boundary_detector.py` single-shot check
5. `imagehash` (`phash` + `dhash` 64-bit Hamming distance & `Video_Vu_An` dedup hook)
6. `open_clip` (`ViT-B-32` + `Google SigLIP` on CUDA `float16` AMP, `<1.0s` warm index reload + `torch.cuda.empty_cache()`)
7. `RapidOCR` DirectML (`DmlExecutionProvider` active via `det_use_dml=True, cls_use_dml=True, rec_use_dml=True`)
8. `Faster-Whisper` / `CTranslate2` CUDA (`get_cuda_device_count() > 0`, `float16` compute support)
9. `Storyblocks MCP` bridge (`C:\Users\hanh\.gemini\config\storyblocks_mcp_bridge.py` syntax + idiom-masking query distiller)
10. `CapCutAndMediaInvarianceGuard` (`CapCut_Drafts` untouched, `Remotion_Studio/public/media/` `0` bytes)

### B. Fast `<25ms` Brain Status & Plugin Parity Probe
```powershell
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py status --episode S05E01 --json
```
Inspect `toolchain_capabilities.all_upstream_links_ready == true` and `raw_source_availability` (`local_exists`, `hosted_on_archive`, `aria2c_available`, `ytdlp_fallback_available`).

### C. Acquire Missing Episode Source or Top-Up B-Roll
```powershell
# Plan acquisition tier without network writes (--dry-run)
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py acquire --episode S05E01 --dry-run --json

# Auto-fetch raw broadcast MP4 into Forensic_Files_iOS27_App/downloads/
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py acquire --episode S05E01 --json

# Search, filter, NVENC-conform, imagehash-dedup & index 1 Storyblocks clip for a forensic concept
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py acquire `
  --storyblocks-query "gas chromatography laboratory vial pipette macro" --episode S05E01 --max-downloads 1 --json
```

### D. Extract Whitelisted Archival Facts & Human Portraits
```powershell
# Dry-run whitelisted URL discovery & domain validation
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\core\services\archival_web_extractor.py --episode S05E01 --dry-run

# Extract structured case facts (victim, suspect, state, citation, dates, forensic evidence)
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\core\services\archival_web_extractor.py --episode S05E01 --extract-facts

# Hunt verified 1920x1080 human face portraits into nan_nhan/ and hung_thu/
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\core\services\archival_web_extractor.py --episode S05E01 --hunt-portraits --role both
```

### E. Audit Single-Shot Scene Boundaries on Broadcast Video
```powershell
# Verify an extracted cold_open/ or boi_canh/ clip has 0 internal cuts and 0 cross-dissolves
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\core\services\scene_boundary_detector.py `
  --video d:\True_Crime_Documentary_Full_Package\episodes\S13E01\cold_open\s13e01_cold_01.mp4 --json
```

### F. Batch Warehouse Discovery Across All `402` Catalog Episodes
```powershell
# Keep default --all-unfinished scoped to local disk cohorts, or add --include-catalog (--seasons S05)
# to queue undownloaded catalog episodes automatically:
d:\True_Crime_Documentary_Full_Package\.venv\Scripts\python.exe -X utf8 `
  d:\True_Crime_Documentary_Full_Package\scripts\forensic_brain_cli.py batch-warehouse `
  --include-catalog --seasons S05 --dry-run --output "$env:TEMP\s05_plan.json" --json
```

---

## 3. Non-Negotiable Guardrails & Veto Rules

1. **Whitelisted Archival Domains Only (`0%` CAPTCHA Bypass)**:
   - `archival_web_extractor.py` ONLY fetches `forensicfilesnow.com`, `law.justia.com`, `justia.com`, `courtlistener.com`, `murderpedia.org`, `findagrave.com`, `thecinemaholic.com`, `wikipedia.org`, and `wikimedia.org`.
   - Any non-whitelisted URL is rejected (`REJECTED_NON_WHITELISTED_DOMAIN`). Any HTTP `401/403/429/503` or Cloudflare/reCAPTCHA/hCaptcha/Turnstile challenge stops immediately (`SKIPPED_BOT_OR_CAPTCHA_GATE`)—never attempt to bypass or wait out a challenge.
2. **Portrait & Evidence Provenance (`0%` Synthetic Cards / `0%` Watermarks)**:
   - Every harvested portrait must contain `>= 1` real `YuNet`-verified human face (`0%` cemetery headstones, statues, or building exteriors), `0%` bottom-right AI/Gemini `✦` watermark, full-bleed `1920x1080` (`16:9`, `0%` pillarbox bars), and `imagehash` (`phash` + `dhash`) Hamming distance `> 10` against existing episode photos and broadcast keyframes.
3. **Single-Shot Motion Integrity**:
   - Every extracted `cold_open/` and `boi_canh/` clip (`>= 2.45s` physical duration, `0` loops) must pass `verify_clip_is_clean_single_shot()` (`hard_cuts == 0`, `dissolves == 0`, `black_flashes == 0`) alongside `4-Tier ActiveSpeakerDetectorAdapter` veto.
4. **Storyblocks Idiom Masking & Perceptual Dedup**:
   - Never pass raw idioms (`"smoking gun"`, `"paper trail"`, `"skeletons in the closet"`) or case proper nouns directly to stock search; always route through `distill_storyblocks_forensic_queries(..., case_dossier=...)`.
   - Reject candidate clips with `mean_luma < 20.0` (`< 13.5` nocturnal), `imagehash` Hamming `<= 6` vs `Video_Vu_An/`, or `ProvenanceAuditor` `min_distance <= 10`.
5. **RTX 2060 6GB VRAM & Workspace Isolation**:
   - Flush CUDA cache (`gc.collect(); torch.cuda.empty_cache()`) between `GroundingDINO`, `Depth-Anything-V2`, and `OpenCLIP + SigLIP` stages before DirectML `RapidOCR` runs.
   - Never touch `CapCut_Drafts/`, `%LOCALAPPDATA%\CapCut\User Data\Projects\com.lveditor.draft\`, `Remotion_Studio/public/media/`, or locked `S13E01` / `S14E05` deliverables.
