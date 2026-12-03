---
name: forensic-suno-music-generator
description: Generate 4-Act True Crime documentary underscore music on Suno.com via GPM Login Chrome CDP one episode at a time, pause for user download, and automatically collect/organize downloaded tracks from Downloads into episodes/<EPISODE_ID>/suno_music/ and assets/suno_audio_library/<EPISODE_ID>/. Use whenever generating or collecting Suno 4-Act episode music.
---

# Forensic Suno 4-Act Music Generator & Collector

## Overview

Automates the end-to-end creation and organization of 4-Act True Crime underscore music (`Act 1: Cold Open`, `Act 2: Investigation`, `Act 3: Forensic Breakthrough Climax`, `Act 4: Courtroom Verdict`) on `https://suno.com/create?mode=CUSTOM` using an active GPM Login Chrome session over Playwright CDP, working **one episode at a time** in a human-in-the-loop download cycle:

1. **Load Prompt Catalog**: Reads per-episode 4-Act specifications from `episodes/<EPISODE_ID>/ho_so_tai_lieu/suno_4act_prompt_specification.json` and `output_marathon_2h/s14_suno_4act_prompts_master_catalog.json`.
2. **Submit 4 Acts for 1 Episode**: Connects to GPM Chrome via CDP, populates `Lyrics editor`, `Styles`, and `Song Title (Optional)` for `Act 1 .. Act 4`, and triggers `Create song` 4 times.
3. **Auto-Extract 8 Short Share Links & Pause for User Download**: Automatically triggers `Share -> Copy Link` (`POST /a/api/share/link`) to extract all 8 short `https://suno.com/s/<share_id>` links, formats each link in its own 1-click Copy code block in chat, and **stops and waits** for the user to download the tracks to `C:\Users\hanh\Downloads` and reply `"đã tải"`.
4. **Collect & Sync to Episode Folders**: When the user confirms `"đã tải"`, automatically gathers all newly downloaded tracks for that episode (4 files or all 8 variants) from `C:\Users\hanh\Downloads` into `episodes/<EPISODE_ID>/suno_music/` and synchronizes them to `assets/suno_audio_library/<EPISODE_ID>/`, then immediately submits the next episode in the queue.

## Core Invariants & Browser Rules

1. **Strict One-Episode-At-A-Time Pause**:
   - Never submit multiple episodes at once. After submitting the 4 Acts of a single episode, **STOP** and wait for the user's `"đã tải"` message.
2. **Sanctioned Download Boundary**:
   - Never attempt to bypass Suno's download quota/paywall via MSE/SourceBuffer interception or third-party download sites (`sunodown.com`, `usesuno.com`). Rely exclusively on the user downloading the tracks into `C:\Users\hanh\Downloads`.
3. **Anti-Modal DOM Protocol on `suno.com/create?mode=CUSTOM`**:
   - **Never click** `button[aria-label="Clear all form inputs"]` — it triggers a blocking `[role="alertdialog"]` (`Clear all inputs?`) that intercepts pointer events.
   - Always dismiss any stray modal via `page.keyboard.press("Escape")` before interacting with inputs.
   - Remove any promo overlay (`.modal-overlay`, e.g. `"Unlock our best models"`) via DOM evaluation before right-clicking song anchors.
   - Strictly verify `title_box.input_value() == song_title` in a retry loop before clicking `Create song` so React state re-renders never overwrite the Act title.
   - Clear `[aria-label="Lyrics editor"]` using `.click()` -> `Control+A` -> `Backspace` -> `page.keyboard.insert_text(...)`.
   - Convert parenthesized stage directions `( ... )` inside `metatags_lyrics_suno` into square-bracket instrumental tags `[ ... ]` and ensure `Styles` includes `instrumental only, no vocals` so Suno does not sing stage directions as backing ad-libs.
4. **Dual-Folder Synchronization**:
   - Primary episode folder: `episodes/<EPISODE_ID>/suno_music/`
   - Master library mirror: `assets/suno_audio_library/<EPISODE_ID>/`
   - Supports both 4 downloaded files (1 chosen variant per Act) or up to 8 downloaded files (both variants per Act), automatically mapping them to `Act1..Act4` and writing `suno_collection_manifest.json`.
5. **24-Hour Daily Limit Detection & Mid-Episode Account Handover (`Create again in HH:MM:SS`)**:
   - Distinguish between a short concurrent cooldown (`Create again in MM:SS`, < 10 minutes — wait automatically) and the 24-hour daily quota exhaustion (`Create again in HH:MM:SS`, e.g. `Create again in 19:40:08` — `DAILY_LIMIT`).
   - Whenever `DAILY_LIMIT` (`Create again in HH:MM:SS`) appears:
     1. Immediately alert the user that the current Suno account has exhausted its daily free quota and ask the user which GPM profile/email to switch to next.
     2. If the limit occurred mid-episode before all 4 Acts were created (`missing_acts` non-empty), extract the `https://suno.com/s/...` links for the completed Acts first, switch to the new GPM profile (`http://127.0.0.1:19995/api/v3/profiles/start/<id>`), and immediately resume only the missing Acts via `python scripts/suno_browser_generator.py --submit --episode <EP> --only-acts <missing_acts>`.
6. **GPM Profile Switching & Auto-Onboarding Protocol**:
   - List GPM profiles via `GET http://127.0.0.1:19995/api/v3/profiles`.
   - Always call `GET http://127.0.0.1:19995/api/v3/profiles/close/<id>` before `/api/v3/profiles/start/<id>` to clear stale `"ALREADY_OPEN"` locks and obtain the new `remote_debugging_address` port.
   - If a new GPM profile lands on `https://suno.com/auth/birthday`, automatically populate `Month=05`, `Day=15`, `Year=1992` and click `Continue` to reach `https://suno.com/create?mode=CUSTOM`.

## CLI Usage (`scripts/suno_browser_generator.py`)

Always run the generator script using the system Python environment that has `playwright` installed (`python` / `C:\Users\hanh\AppData\Local\Programs\Python\Python314\python.exe`):

### 1. Check Queue & Episode Status
```powershell
python scripts/suno_browser_generator.py --status
```

### 2. Submit 4 Acts for a Specific Episode (or Next Pending Episode)
```powershell
# Submit a specific episode (e.g. S14E03)
python scripts/suno_browser_generator.py --submit --episode S14E03

# Or automatically pick the next episode without collected music
python scripts/suno_browser_generator.py --submit --next
```

### 3. Collect Downloaded Tracks After User Replies `"đã tải"`
```powershell
# Collect downloaded MP3/WAV files from C:\Users\hanh\Downloads for S14E03
python scripts/suno_browser_generator.py --collect --episode S14E03

# Or collect for S14E03 and immediately submit the next episode (S14E04) in one step
python scripts/suno_browser_generator.py --collect --episode S14E03 --and-submit-next
```

## Standard Turn-by-Turn Agent Workflow

1. **Initial Turn**:
   - Run `python scripts/suno_browser_generator.py --submit --episode <EPISODE_ID>` for the first pending episode (`S14E03`).
   - Present the 4 generated Act titles and direct Suno song links (`https://suno.com/song/<id>`) to the user.
   - Stop and wait for the user to download the tracks and reply `"đã tải"`.
2. **Each Subsequent `"đã tải"` Turn**:
   - Run `python scripts/suno_browser_generator.py --collect --episode <CURRENT_EP> --and-submit-next`.
   - Report the collected files in `episodes/<CURRENT_EP>/suno_music/` and `assets/suno_audio_library/<CURRENT_EP>/`, display the 4 newly generated Act titles/links for `<NEXT_EP>`, and stop to wait for the next `"đã tải"`.
