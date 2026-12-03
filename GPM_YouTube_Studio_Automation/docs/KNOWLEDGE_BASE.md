# GPM YouTube Studio Automation — Complete Knowledge Base & Engineering Manual

> **Version**: 2.0.0  
> **Target Environment**: Windows 11 / GPM Login Anti-Detect Browser / Chromium Core 142 / Playwright CDP  
> **Domain**: YouTube Studio Automation, Channel Creation, Safe-Zone Branding, High-CTR Metadata & Multi-GB Video Uploads  

---

## Table of Contents
1. [System Architecture & Communication Flow](#1-system-architecture--communication-flow)
2. [GPM Login Profile Discovery & Management](#2-gpm-login-profile-discovery--management)
3. [Playwright CDP & Raw Chrome DevTools Protocol](#3-playwright-cdp--raw-chrome-devtools-protocol)
4. [Multi-Channel Gmail Session Routing](#4-multi-channel-gmail-session-routing)
5. [Channel Creation & YouTube Customization Quirks](#5-channel-creation--youtube-customization-quirks)
6. [Safe-Zone Channel Branding Mathematics](#6-safe-zone-channel-branding-mathematics)
7. [High-CTR Packaging & Title UTF-16 Length Contract](#7-high-ctr-packaging--title-utf-16-length-contract)
8. [Chiaroscuro 3-Badge Thumbnail & Watermark Stripping](#8-chiaroscuro-3-badge-thumbnail--watermark-stripping)
9. [YouTube Studio DOM Traps & UI Automation Gotchas](#9-youtube-studio-dom-traps--ui-automation-gotchas)
10. [Phone Verification (Intermediate Features Tier 2) Gate](#10-phone-verification-intermediate-features-tier-2-gate)
11. [Master CLI Command Reference](#11-master-cli-command-reference)

---

## 1. System Architecture & Communication Flow

```
+-----------------------------------------------------------------------------------+
|                            GPM Studio Automation Core                             |
+-----------------------------------------------------------------------------------+
       |                                      |                                |
       v                                      v                                v
+---------------+                     +----------------+              +------------------+
| GPM Client    |                     | Playwright CDP |              | Thumbnail Engine |
| - SQLite DB   |                     | - Session Mgr  |              | - Chiaroscuro    |
| - HTTP 19995  |                     | - Raw DevTools |              | - Watermark Strip|
+---------------+                     +----------------+              | - Hook Compositor|
       |                                      |                       +------------------+
       | Start/Stop Profile                   | Direct DOM manipulation        |
       v                                      v                                v
+-----------------------------------------------------------------------------------+
|                        GPM Chromium Instance (Port 64405)                         |
|  - Tab 1: youtube.com/account & channel_switcher (Brand Account Routing)          |
|  - Tab 2: studio.youtube.com/channel/<ID>/editing/profile (Avatar & Banner)       |
|  - Tab 3: studio.youtube.com/channel/<ID>/videos/upload (Raw DOM Upload)          |
|  - Tab 4: studio.youtube.com/video/<ID>/edit (Metadata & Thumbnail Update)        |
+-----------------------------------------------------------------------------------+
```

---

## 2. GPM Login Profile Discovery & Management

### 2.1 File System Paths
- **SQLite Profile Database**: `C:\Users\hanh\Documents\GPM\profile_data.db` (`Profiles` table)
  - Columns: `id` (UUID), `name` (Email or custom name), `raw` (JSON config).
- **API Port File**: `C:\Users\hanh\AppData\Local\Programs\GPMLogin\api_port.dat` (default `19995`).
- **GPM Browser Executable**: `C:\Users\hanh\AppData\Local\Programs\GPMLogin\gpm_browser\gpm_browser_chromium_core_142\chrome.exe`.

### 2.2 Local HTTP API Endpoints
- `GET /api/v3/profiles/start/<profile_id>`: Launches profile. Returns `remote_debugging_address` (e.g., `127.0.0.1:64405`).
- `GET /api/v3/profiles/close/<profile_id>`: Gracefully terminates the browser process.
- `GET /api/v3/profiles/started`: Returns a dictionary of currently running profile IDs.

### 2.3 Operational Invariants
1. **Never close unrelated user tabs**: Never call `page.close()` or iterate blindly over `context.pages` without checking `pg.url`. Profiles often hold open tabs for `suno.com`, Gmail, or active background downloads.
2. **Clean restart on `ALREADY_OPEN`**: If GPM returns `PROFILE_ALREADY_OPEN` but the CDP port is unresponsive, execute:
   ```python
   client.close_profile(profile_id)
   time.sleep(3.0)
   client.start_profile(profile_id)
   ```

---

## 3. Playwright CDP & Raw Chrome DevTools Protocol

### 3.1 The 50 MB WebSocket Limitation Trap
Standard Playwright method:
```python
await locator.set_input_files("huge_video.mp4") # FAILS if file > 50 MB
```
Throws:
```
playwright._impl._errors.Error: Cannot transfer files larger than 50Mb to a browser not co-located with the server
```

### 3.2 The Raw CDP Solution
Bypass the Playwright file transfer proxy by interacting directly with Chrome's native DevTools Protocol:
```python
cdp = await context.new_cdp_session(page)
await cdp.send("DOM.enable")
doc = await cdp.send("DOM.getDocument", {"depth": -1, "pierce": True})
# Locate node ID of input[type='file']
await cdp.send("DOM.setFileInputFiles", {
    "files": [os.path.abspath(video_path)],
    "nodeId": target_node_id
})
```
This passes the local Windows file path directly to the Chromium engine without WebSocket serialization, enabling instant transfer of 3GB, 5GB, or 10+ GB videos.

---

## 4. Multi-Channel Gmail Session Routing

### 4.1 The Single-Account Multi-Channel Collision
When a single Google profile owns multiple YouTube channels (e.g. Primary channel + Brand Account 1 + Brand Account 2):
- Navigating to bare `https://studio.youtube.com` defaults to whichever channel was last active in the session cookie.
- **Risk**: Overwriting branding or uploading videos to the wrong channel!

### 4.2 The Explicit Routing Protocol
1. **Switch Session via Channel Switcher**:
   Navigate to `https://www.youtube.com/channel_switcher` and click the target channel's `ytd-account-item-renderer`.
2. **Explicit Studio Path**:
   Every YouTube Studio URL MUST explicitly include the target Channel ID:
   ```
   https://studio.youtube.com/channel/<CHANNEL_ID>/...
   ```
3. **Pre-Flight Assertion**:
   Always assert `channel_id in page.url` before executing any DOM mutation.

---

## 5. Channel Creation & YouTube Customization Quirks

### 5.1 Untyped Inputs in Creation Dialog
Inside `ytd-channel-creation-dialog-renderer`:
- The `<input>` elements do **not** have `type="text"`.
- Querying `input[type="text"]` returns 0 results.
- **Solution**: Query `ytd-channel-creation-dialog-renderer input, tp-yt-paper-dialog input` and filter by `await inp.is_visible()`.
  - `vis_inputs[0]` = Channel Name (`Tên kênh`)
  - `vis_inputs[1]` = Handle (`Tên người dùng`)

### 5.2 Category String Name Blocks & Fallbacks
YouTube automatically blocks generic category strings alone (e.g., `"True Crime Documentary"`). The creation button will be permanently disabled (`disabled="true"`).
- **Rule**: Always include a unique brand, persona, or year token (e.g. `Cold Case Detective TV`, `Vance True Crime Files 2026`).
- Provide an automatic fallback name if `is_disabled()` is detected.

### 5.3 The Hidden `#done-button` Ghost Modal Trap
On `editing/profile`:
1. Uploading the Banner (`input#file-selector.nth(0)`) opens a crop dialog and closes it with `ytcp-button#done-button`.
2. YouTube leaves that closed modal's `ytcp-button#done-button` in the DOM as a hidden element.
3. When subsequently uploading the Avatar (`input#file-selector.nth(1)`), querying `page.locator("ytcp-button#done-button").first` clicks the **hidden** first button and hangs indefinitely!
4. **Solution**:
   ```python
   btns = page.locator("ytcp-button#done-button")
   for i in range(await btns.count()):
       b = btns.nth(i)
       if await b.is_visible():
           await b.click()
           break
   ```

---

## 6. Safe-Zone Channel Branding Mathematics

YouTube banners render across Desktop, Mobile, Tablet, and TV screens from a single 2560x1440 master canvas.

```
+---------------------------------------------------------------------------+ 2560 x 1440 (TV)
|                                                                           |
|       +-----------------------------------------------------------+       |
|       |                                                           |       |
|       |   +---------------------------------------------------+   |       |
|       |   |      ALL-DEVICE SAFE ZONE: 1235 x 338             |   |       | 1235 x 338
|       |   |      x: 663 .. 1897  |  y: 551 .. 889             |   |       | (Desktop & Mobile)
|       |   +---------------------------------------------------+   |       |
|       |                                                           |       |
|       +-----------------------------------------------------------+       |
|                                                                           |
+---------------------------------------------------------------------------+
```

### 6.1 Coordinate Guardrails
- **Canvas Size**: Exactly `2560 x 1440` (16:9).
- **Safe Zone (All Devices)**: Center `1235 x 338` (`x = 663..1897`, `y = 551..889`).
- **All typography, logos, badges, and accent pills must reside strictly inside `y = 560..880`**.
- **Avatar Specification**: `1024 x 1024` with circular safe inset of `48px` to prevent circular mask clipping.

---

## 7. High-CTR Packaging & Title UTF-16 Length Contract

### 7.1 Title Character & UTF-16 Code Unit Limit
- YouTube enforces a hard limit of **100 UTF-16 code units**.
- Standard ASCII characters consume 1 unit.
- True Crime emojis (`💀`, `🆘`, `🔴`, `⏱️`) consume **2 UTF-16 code units** each.
- If a title exceeds 100 UTF-16 units (even if character count is 98), YouTube Studio displays the red `101+/100` counter and **silently locks the Save button (`aria-disabled="true"`)**.
- **The Contract**:
  - `char_length <= 96`
  - `utf16_length <= 98`
  - 0% generic `"FULL EPISODE"` strings (damages CTR).
  - Use narrative tension hooks:
    ```
    Forensic Files 2026 💀 [Narrative Hook: Incident — Key Clue] 🆘 True Crime Documentary
    ```

---

## 8. Chiaroscuro 3-Badge Thumbnail & Watermark Stripping

### 8.1 0% AI Star Watermark Stripper
AI-generated portraits often carry a subtle four-point star watermark (✦) in the bottom-right corner.
```python
def strip_bottom_right_corner_wm(img: Image.Image) -> Image.Image:
    w, h = img.size
    crop_w = int(w * 0.955)
    crop_h = int(h * 0.955)
    left = max(0, (w - crop_w) // 3)
    top = max(0, (h - crop_h) // 4)
    return img.crop((left, top, left + crop_w, top + crop_h)).resize((w, h), Image.Resampling.LANCZOS)
```

### 8.2 The 3 Authentic Badges
1. **Top-Left**: Crimson brush `NEW` badge (`0:235, 0:365`).
2. **Top-Right**: 3D metallic gold foil `2026` badge (`0:175, 930:1280`).
3. **Bottom-Left**: Official `FORENSIC | FILES` gradient logo (`520:715, 35:910`).

### 8.3 Hook Banner Occlusion Geometry
- **Single-Portrait Images (1 face on right)**:
  Position hook at `bx = 52, by = 452` (Font size: `64-68px`).
- **Dual-Portrait Images (Victim on left `x=153..419`, Suspect on right `x=856..1133`)**:
  **NEVER** place at `bx = 22` (collides with victim's face).
  Place in center gutter (`center_x ≈ 635, center_y ≈ 440..475`) using 1-line (`68px`) or 2-line stacked (`64px`) on an angled (`1.2°`) crimson slash banner (`#D60C1A`) with yellow accent bar (`#FFD626`).
- **Zero-Occlusion Invariant**: Must maintain `0.0px` overlap with facial bounding boxes.

---

## 9. YouTube Studio DOM Traps & UI Automation Gotchas

### 9.1 Modal Overlay Dismissal
YouTube Studio frequently injects feature announcements or permission popups (e.g. `"Bạn đã có quyền sử dụng tính năng này rồi / Đã hiểu"`, `"Got it"`, `"Welcome to YouTube Studio"`).
These dialogs sit on higher z-indexes and intercept pointer events, causing script timeouts.
- **Rule**: Scan and dismiss all dialog buttons matching `Đã hiểu|Got it|Tiếp tục|Continue|Đóng` before querying input fields.

### 9.2 Edit Page Thumbnail Replacement Pointer Trap
On `https://studio.youtube.com/video/<id>/edit`:
- When a custom thumbnail already exists, the preview button (`button#preview-button`) covers the card area.
- Clicking the 3-dots "Tùy chọn" button directly throws an element click interception error.
- **Rule**:
  1. Hover over the thumbnail card: `await thumb_card.hover()`.
  2. Click the options button with `force=True`: `await options_btn.click(force=True)`.
  3. Capture the native file picker via `async with page.expect_file_chooser(): await change_item.click()`.
  4. Set the new thumbnail file: `await file_chooser.set_files(thumb_path)`.

---

## 10. Phone Verification (Intermediate Features Tier 2) Gate

When a newly created channel attempts to upload a video longer than 15 minutes or add a custom thumbnail, YouTube presents:
> *"Khai thác nhiều tính năng khác trên YouTube: Để có thể đăng tải video dài hơn 15 phút, hãy xác minh số điện thoại của bạn."*

### Resolution Protocol
1. Detect modal dialog containing `xác minh số điện thoại` / `verify_phone_number`.
2. Click the `Xác minh` button to open `https://www.youtube.com/verify_phone_number`.
3. Inform user to complete SMS OTP verification directly in the open GPM profile window.
4. Once verified, refresh Studio upload page:
   `await page.goto("https://studio.youtube.com/channel/<ID>/videos/upload")`.
5. Upload proceeds with full Tier 2 privileges unlocked.

---

## 11. Master CLI Command Reference

All operations are unified under `D:\GPM_YouTube_Studio_Automation\scripts\gpm_cli.py`:

```powershell
# 1. Profile Management
python scripts/gpm_cli.py profile list
python scripts/gpm_cli.py profile start --target "bt40@ichhieu.com"
python scripts/gpm_cli.py profile close --target "bt40@ichhieu.com"

# 2. Channel Creation & Branding
python scripts/gpm_cli.py channel-create --cdp 127.0.0.1:64405 --name "Cold Case Detective TV" --fallback "Cold Case Detective 2026 TV" --handle "ColdCaseDetectiveTV"
python scripts/gpm_cli.py channel-brand --cdp 127.0.0.1:64405 --channel-id "UCPWM6mzTAExYC3TF7U6_jYg" --avatar "path/to/avatar.png" --banner "path/to/banner.png" --description "Channel description..."

# 3. Channel SEO Settings
python scripts/gpm_cli.py channel-seo --cdp 127.0.0.1:64405 --channel-id "UCPWM6mzTAExYC3TF7U6_jYg" --visibility "Unlisted"

# 4. Multi-GB Video Upload
python scripts/gpm_cli.py video-upload --cdp 127.0.0.1:64405 --channel-id "UCPWM6mzTAExYC3TF7U6_jYg" --video "path/to/video.mp4" --thumbnail "path/to/thumb.jpg" --title "Forensic Files 2026 💀 Narrative Hook 🆘 True Crime Documentary" --description-file "path/to/desc.txt" --visibility "PUBLIC"

# 5. Video Metadata & Thumbnail Update
python scripts/gpm_cli.py video-edit --cdp 127.0.0.1:64405 --video-id "cIyT4B07Vcg" --title "Updated Title <= 96 Chars" --thumbnail "path/to/new_thumb.jpg" --visibility "PUBLIC"

# 6. Thumbnail Generation & Title Validation
python scripts/gpm_cli.py thumbnail render --portrait "path/to/face.jpg" --output "path/to/thumb.jpg" --hook "VANISHED JULY 4TH"
python scripts/gpm_cli.py thumbnail validate-title --title "Forensic Files 2026 💀 Hook 🆘 Documentary"
```
