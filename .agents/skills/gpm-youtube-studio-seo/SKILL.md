---
name: gpm-youtube-studio-seo
description: >-
  Automate GPM Login browser profiles via Playwright CDP to configure YouTube Studio
  channel SEO (branding, US country, 18+ audience, English US language, unlisted
  upload defaults) and update Forensic Files video metadata (title, description,
  tags, and custom thumbnail) matching the @InsideTrueCrimeTV and @kibkipzz4112
  reference formula. Use when controlling GPM profiles or editing YouTube channels
  and videos.
---

# GPM Login & YouTube Studio True Crime SEO Skill

## 1. Connect to GPM Profile via Local API & Playwright CDP

1. **Resolve Profile ID from Email or Name**:
   Query `C:\Users\hanh\Documents\GPM\profile_data.db` (`Profiles` table, columns `Id, Name, ProfilePath`) to find the target profile UUID.
2. **Start Profile with Remote Debugging Enabled**:
   - Read the GPM API port from `C:\Users\hanh\AppData\Local\Programs\GPMLogin\api_port.dat` (default `19995`).
   - If the profile was opened manually from the GPM GUI without `--remote-debugging-port`, call `/api/v3/profiles/close/<profile_id>` followed by `/api/v3/profiles/start/<profile_id>`:
     ```powershell
     Invoke-RestMethod -Uri "http://127.0.0.1:19995/api/v3/profiles/close/<profile_id>"
     Start-Sleep -Seconds 2
     Invoke-RestMethod -Uri "http://127.0.0.1:19995/api/v3/profiles/start/<profile_id>"
     ```
   - Connect Playwright using the returned `data.remote_debugging_address`:
     ```python
     browser = await p.chromium.connect_over_cdp(f"http://{remote_debugging_address}")
     page = browser.contexts[0].pages[0]
     ```

## 2. Channel Customization & Settings SEO (`studio.youtube.com`)

1. **Customization (`editing/profile`)**:
   - **Banner (`2560x1440`)**: Keep all text/logos strictly inside the centered `1235x338` safe zone (`x: 680..1880, y: 560..880`). Upload via `locator('input[type="file"]#file-selector').nth(0)`.
   - **Avatar (`1024x1024`)**: Upload via `locator('input[type="file"]#file-selector').nth(1)`.
   - **Crop Modal `#done-button` Gotcha**: After closing the Banner crop modal, its `ytcp-button#done-button` remains hidden in the DOM. Always iterate over `locator("ytcp-button#done-button")` and click the instance where `await btn.is_visible()` is `True`.
   - **Channel Name Restriction Gotcha**: YouTube rejects generic category strings like `"True Crime Documentary"` as the channel name. Always prefix with the persona/brand name (e.g., `Grayson True Crime Documentary`).
   - **Channel Description Limit**: Keep under `950` characters (hard limit `1000` chars).
   - **Publish Verification**: Click `ytcp-button#publish-button`, wait 5 seconds, and confirm `await pub_btn.get_attribute("aria-disabled") == "true"`.
2. **Channel & Upload Default Settings (`Cài đặt`)**:
   - **Kênh -> Thông tin cơ bản**: Set `Quốc gia cư trú` to `Hoa Kỳ` and populate `Từ khóa` (`true crime documentary, true crime, forensic files, cold case documentary, crime documentary, real crime stories, detective investigation, unsolved mysteries, homicide investigation, interrogation tapes, full documentary, forensic investigation, crime scene investigation, true crime stories, american true crime`).
   - **Kênh -> Cài đặt nâng cao**: Select `Không, đặt kênh này là không dành cho trẻ em` (`tp-yt-paper-radio-button[name="NOT_MADE_FOR_KIDS"]`).
   - **Chế độ mặc định cho video tải lên -> Thông tin cơ bản**: Set `Chế độ hiển thị` to `Không công khai` (`Unlisted`).
   - **Chế độ mặc định cho video tải lên -> Cài đặt nâng cao**: Set both `Ngôn ngữ video` and `Ngôn ngữ của tiêu đề và nội dung mô tả` to `Tiếng Anh (Hoa Kỳ)`. Click `get_by_role("button", name="Lưu").first`.

## 3. Video Metadata & Thumbnail Packaging (`@AmericanMonster-h7y` & `@InsideTrueCrimeTV` Formula)

1. **Title (`FULL EPISODE` Competitor Formula)**:
   ```text
   Forensic Files 2026 FULL EPISODE 💀 [3–5 Word Case Hook / Episode Title] 🆘 True Crime Documentary
   ```
2. **Description**:
   ```text
   Forensic Files 2026 FULL EPISODE 💀 [3–5 Word Case Hook / Episode Title] 🆘 True Crime Documentary

   [1-paragraph factual case summary]

   #ForensicFiles #ForensicFiles2026 #TrueCrime #TrueCrimeDocumentary #ColdCaseFiles #CrimeDocumentary
   ```
3. **Tags (`22` Exact Competitor Tags from `@AmericanMonster-h7y`, `449/500` chars)**:
   ```text
   Forensic Files, Forensic Files full episodes, Forensic Files 2026, Forensic Files true crime, Forensic Files documentary, true crime, true crime documentary, forensic investigation, forensic evidence, criminal investigation, murder investigation, real murder cases, cold cases, criminal forensics, true crime stories, famous murder cases, forensic detective, investigation documentary, true crime series, medical investigation, crime TV shows, Forensic Files episodes
   ```
   Clear existing tags via `#tags-container #clear-button`, fill the comma-separated string into `input[aria-label="Thẻ"]`, and press `Enter`.
4. **Thumbnail (`1280x720` 3-Badge `@AmericanMonster-h7y` Layout)**:
   - Use a single real portrait of the case victim/subject (sharpened/enhanced, with **zero AI/Gemini `✦` watermark** in the bottom-right corner) and subtle bottom dark gradient (`y = 480..720`).
   - Composite the 3 exact overlays from `d:\True_Crime_Documentary_Full_Package\channel_branding_niedergrayson\american_monster_2026_overlays.npz` via `build_american_monster_thumbnail.py`:
     - **Top-left (`x: 0..365, y: 0..235`)**: Diagonal crimson red paint-brush stroke with white `NEW` text.
     - **Top-right (`x: 930..1280, y: 0..175`)**: 3D metallic gold balloon `2026` numbers with drop shadow.
     - **Bottom-left (`x: 35..910, y: 520..715`)**: `FORENSIC | FILES` gradient logo with soft black drop shadow.
   - Upload directly via `locator('input#file-loader[type="file"]').first.set_input_files(thumb_path)`, then click `ytcp-button#save`.
5. **Large Video Upload (`> 50 MB`) over Playwright CDP (from `episodes/<EPISODE_ID>/video_xuat/`)**:
   - Always resolve the exported episode MP4 from `d:\True_Crime_Documentary_Full_Package\episodes\<EPISODE_ID>\video_xuat\` (`EpisodePathResolver().resolve_primary_exported_video(episode_id)` or `episodes/<EPISODE_ID>/video_xuat/export_manifest.json`).
   - Calling Playwright's `locator.set_input_files(video_path)` over `connect_over_cdp` fails with `Cannot transfer files larger than 50Mb to a browser not co-located with the server`.
   - Always attach a raw CDP session (`cdp = await context.new_cdp_session(page)`) and pass the local path directly via `DOM.setFileInputFiles`:
     ```python
     cdp = await context.new_cdp_session(page)
     await cdp.send("DOM.enable")
     res = await cdp.send("Runtime.evaluate", {"expression": 'document.querySelector(\'input[type="file"]\')'})
     await cdp.send("DOM.setFileInputFiles", {"files": [video_path], "objectId": res["result"]["objectId"]})
     ```
