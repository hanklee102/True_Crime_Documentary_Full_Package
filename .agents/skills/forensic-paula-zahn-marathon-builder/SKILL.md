---
name: forensic-paula-zahn-marathon-builder
description: >-
  Produce, audit, and splice single-episode On the Case with Paula Zahn tail
  documentaries (~40m, 1920x1080@30fps, 856-892 MB) and build ~1h40m (3-Part)
  or ~2h00m (4-Part) Forensic Files + Paula Zahn True Crime Marathon videos
  following the @AmericanMonster-h7y model. Enforces 0% YouTube sources,
  8-photo sub-pixel float32 Ken Burns master loops, YuNet + 6-vector Paula Zahn
  facial embedding veto (cosine < 0.55), phonetic Faster-Whisper host/promo
  purge, pure 2-pass EBU R128 (-14.5 LUFS, TP=-2.7 -> AAC <= -1.5 dBTP), and
  cryptographic anti-repeat pair allocation (paula_zahn_usage_ledger.json).
---

# Forensic Files + Paula Zahn Marathon Builder Skill (`forensic-paula-zahn-marathon-builder`)

Use this skill whenever:
1. Producing or auditing standalone `~40m` *On the Case with Paula Zahn* tail documentary videos (`output_paula_zahn_tail/Paula_Zahn_Tail_<EP>.mp4`), OR
2. Concatenating a rendered *Forensic Files* episode (`Forensic_Files_<EP>_.mp4`) with **2 edited *On the Case with Paula Zahn* tail videos** into a long-form Marathon documentary (`~1h40m` or `~2h00m`).

## 0. Standalone *Paula Zahn* Tail Production Invariants (Phương Án 1 — Static Case Photo Loop)

1. **100% Full Broadcast Video `.mp4` Sources Only (`0%` YouTube, `0%` Audio-Only `.mp3` Podcast RSS)**:
   - Never download *On the Case with Paula Zahn* from YouTube, and **never** use audio-only `.mp3` Podcast RSS files (`Audioboom RSS`), because audio-only sources lack a video stream to extract 8 authentic archival case photos from.
   - Ingest exclusively as full broadcast video `.mp4` files (`video_stream + audio_stream` verified via `ffprobe` in `source_video_audit_report.json`) via `Forensic_Files_iOS27_App/scripts/download_paula_zahn_sources.py` (`--mode okru`, `-f "hls-1080/hd/bestvideo+bestaudio/best" -S "res:1080,height,fps,tbr"`) into `downloads/Paula_Zahn_Original/`.
2. **100% Visual Overlay Coverage & 8 Authentic Case Photos (`force=True`)**:
   - Expose `0%` original Investigation Discovery broadcast video (`0%` studio talking heads, `0%` Paula Zahn host shots, `0%` ID network logos, `0%` hardcoded lower-third chyrons).
   - Harvest **exactly 8 unique authentic archival case photos per episode** (victim portraits, perpetrator mugshots, crime scenes, forensic exhibits; pairwise `dHash > 10`) via `Forensic_Files_iOS27_App/scripts/harvest_paula_zahn_photos.py --force`.
   - **YuNet ONNX + 6-Vector Paula Zahn Facial Embedding Firewall**: Every harvested photo must pass unconstrained full-frame `cy` face checks (never restrict `cy` to `0.46..0.58`, as Paula Zahn studio shots sit at `cy = 0.604–0.614`) and score **`cosine_similarity < 0.55`** against the 6 pure broadcast Paula Zahn reference vectors (`build_clean_paula_zahn_references.py`) under both `1.00x` static and `1.08x` Ken Burns zoom after JPEG/H.264 compression.
   - Format each photo at `1920x1080` (`16:9`) with centered aspect-preserved foreground, darkened Gaussian-blurred/mirrored sidebars (`Blurred Sidebars`), and the bottom-left `FORENSIC | FILES` watermark.
3. **Sub-Pixel `float32` Ken Burns Master Loop & Stream-Copy Multiplexing (`700 MB – 1.1 GB`)**:
   - Never use FFmpeg's integer-rounded `zoompan` filter (causes staircase pixel jitter). Render slow Ken Burns zoom (`1.00x -> 1.08x`) using OpenCV `cv2.warpAffine` with `float32` coordinates and `cv2.INTER_CUBIC` interpolation + cyclic cosine crossfades into a `~80–104s` master loop (`master_loop_<ep>.mp4`, encoded at `-crf 22 -maxrate 3000k -bufsize 6000k`).
   - Multiplex across the full `~40m` episode via `ffmpeg -stream_loop -1 -c:v copy -movflags +faststart` (`moov` atom at byte offset 36), keeping every deliverable strictly between **`700 MB` and `1.1 GB`** (`~856–892 MB`).
4. **Phonetic Faster-Whisper Host Purge & Pure 2-Pass EBU R128 (`TP=-2.7`)**:
   - Excise 100% of opening/closing Paula Zahn monologues and ID network promos (`investigationdiscovery.com`) via `Forensic_Files_iOS27_App/scripts/batch_trim_and_normalize_audio.py` using expanded phonetic regex (`Paul(?:a)?\s+(?:Zahn|Son|Asan|Lozon|Ison|Zon)`) and the strict outro safety cutoff `round(min(host_start - 0.5, prev_end + 0.1), 3)`.
   - Normalize audio using pure 2-pass `loudnorm=I=-14.5:TP=-2.7:LRA=11` **without** a chained discrete `alimiter` (prevents Gibbs ringing / MDCT reconstruction peak overshoot in the AAC encoder), guaranteeing post-AAC Integrated Loudness of **`-14.5 ± 0.5 LUFS`** and **True Peak `<= -1.50 dBTP`** (`AAC 48kHz Stereo`).
5. **4-Gate Non-Facade Verification (`verify_paula_zahn_deliverables.py --all`)**:
   - Every deliverable in `output_paula_zahn_tail/` must pass Gate 1 (Container/Streams/Size `700MB–1.1GB`/AV sync `<= 0.15s`), Gate 2 (Direct AAC EBU R128 `-14.5 ± 0.5 LUFS`, `True Peak <= -1.0 dBTP`), Gate 3 (Faster-Whisper `0` brand/host violations), and Gate 4 (Synchronous dual-tier `*_Visual_Audit.jpg` `3072x1416` contact sheet + YuNet/embedding `0` violations) recorded atomically in `output_paula_zahn_tail/batch_verification_summary.json`.

## 1. Core Production & Anti-Repeat Invariants

1. **Zero-Repeat Virgin Pool First + Unordered Pair-Permutation Fallback (`paula_zahn_usage_ledger.json`)**:
   - **Intra-Video Lock**: `Part 2` and `Part 3` MUST NEVER be the same episode (`P2 != P3`).
   - **Tier 1 — Virgin Pool Priority (`usage_count == 0`)**: Always selects *On the Case with Paula Zahn* episodes with `usage_count == 0` first (prioritizing native `1280x720` HD sources `S29E01..S29E11`, `S28E07`, `S28E09`, then `S28E01..S28E06`, `S28E08`). Across the first 10 *Forensic Files* marathon videos, all 20 *Paula Zahn* episodes are used exactly once (`0%` repeat).
   - **Tier 2 — Unordered Pair-Permutation Fallback (`{A, B}` Lock + Cooldown `>= 3` Videos)**: Only after all 20 episodes in `output_paula_zahn_tail/` have been used at least once (`usage_count >= 1`), the allocator selects `(A, B)` minimizing `usage_count[A] + usage_count[B]` such that:
     - The unordered set `{A, B}` (canonical key `min(A,B)__max(A,B)`) has **never** been used in any prior marathon video (`(B, A)` is treated as identical to `(A, B)` and strictly blocked).
     - Neither `A` nor `B` appeared in the `3` most recently built marathon videos (`cooldown >= 3`).
   - **Idempotent Re-Run Protection**: Re-running the builder for the same `<EP>` reuses its already-assigned `(Part 2, Part 3)` pair from `paula_zahn_usage_ledger.json` unless `--force-new-pair` is explicitly passed.
   - **Atomic Ledger Commit**: A pair allocation is written to `d:\True_Crime_Documentary_Full_Package\output_paula_zahn_tail\paula_zahn_usage_ledger.json` (+ `.sha256`) **only after** the concatenated `.mp4` and `12-frame Visual Audit Contact Sheet` pass all `ffprobe` and boundary-decode checks.

2. **3-Part (`~1h40m`) Default & 4-Part (`~2h00m`) Optional Timeline Structure**:
   - **Default 3-Part (`~1h40m`)**:
     - `Part 1 (00:00 – ~20:00)`: 1 *Forensic Files* V4 episode (`Forensic_Files_<EP>_.mp4`).
     - `Part 2 (~20:00 – ~60:00)`: *On the Case with Paula Zahn* Episode #1 (`Paula_Zahn_Tail_<PZ1>.mp4`).
     - `Part 3 (~60:00 – ~100:00)`: *On the Case with Paula Zahn* Episode #2 (`Paula_Zahn_Tail_<PZ2>.mp4`).
   - **Optional 4-Part (`--ff2 <EP2_OR_PATH>`, `~2h00m`)**:
     - `Part 1 (00:00 – ~20:00)`: *Forensic Files* Episode #1.
     - `Part 2 (~20:00 – ~40:00)`: *Forensic Files* Episode #2.
     - `Part 3 (~40:00 – ~80:00)`: *On the Case with Paula Zahn* Episode #1.
     - `Part 4 (~80:00 – ~120:00)`: *On the Case with Paula Zahn* Episode #2.

3. **2-Pass EBU R128 Audio Mastering (`-14.5 LUFS @ 48000 Hz AAC 192 kbps Stereo`)**:
   - Exported CapCut *Forensic Files* videos default to `44100 Hz` at `~ -25.5 LUFS`, whereas `Paula_Zahn_Tail_*.mp4` deliverables are mastered to `48000 Hz` at `-14.5 LUFS` (`True Peak <= -1.4 dBTP`, `AAC 192k`).
   - Before concatenation, every *Forensic Files* video is normalized via 2-pass `loudnorm=I=-14.5:TP=-2.5:LRA=11,aresample=48000` with a `0.55s` boundary fade-out (`afade=t=out`) so sample rates, channel layouts, and loudness match 100% across all parts with zero audio pop or A/V drift.

4. **Canonical Per-Episode Deliverable Paths (`episodes/<EP>/thanh_pham_kiem_dinh/`)**:
   - **Marathon MP4**: `d:\True_Crime_Documentary_Full_Package\episodes\<EP>\thanh_pham_kiem_dinh\Forensic_Files_<EP>_Marathon_PaulaZahn.mp4`
   - **12-Frame Visual Audit Contact Sheet (`1920x810`, `4x3` grid)**: `d:\True_Crime_Documentary_Full_Package\episodes\<EP>\thanh_pham_kiem_dinh\<ep>_marathon_paula_zahn_visual_audit.jpg`
   - **Episode Marathon Manifest**: `d:\True_Crime_Documentary_Full_Package\episodes\<EP>\ho_so_tai_lieu\marathon_paula_zahn_manifest.json` (+ `.sha256`)

---

## 2. One-Command CLI Workflow (`scripts/build_paula_zahn_marathon.py`)

Always run commands with `$env:PYTHONIOENCODING='utf-8'`. Do **not** write ad-hoc concatenation scripts in `scratch/`:

### Step 1: Inspect Ledger Status & Next Recommended Non-Repeating Pair
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-paula-zahn-marathon-builder\scripts\build_paula_zahn_marathon.py --status
```

### Step 2: Build 3-Part Marathon (`~1h40m`: 1 Forensic Files + 2 Non-Repeating Paula Zahn)
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-paula-zahn-marathon-builder\scripts\build_paula_zahn_marathon.py --episode S14E03
```
*(Optional: pass `--ff-video "C:\Users\hanh\Videos\record\Forensic_Files_S14E03_.mp4"` to specify a custom input path, or `--ff2 S14E04` to build a 4-Part `~2h00m` marathon).*

### Step 3: Audit Existing Marathon Deliverable & Ledger Integrity
```powershell
$env:PYTHONIOENCODING='utf-8'
python d:\True_Crime_Documentary_Full_Package\.agents\skills\forensic-paula-zahn-marathon-builder\scripts\build_paula_zahn_marathon.py --episode S14E03 --audit
```
