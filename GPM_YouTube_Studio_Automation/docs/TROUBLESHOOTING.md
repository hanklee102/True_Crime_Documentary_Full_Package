# GPM YouTube Studio Automation — Troubleshooting Guide

### Issue 1: `Cannot transfer files larger than 50Mb`
- **Cause**: Playwright's `locator.set_input_files()` proxies files across the CDP WebSocket connection, which enforces a 50MB hard limit.
- **Fix**: Use `core.cdp_helper.attach_large_file_via_cdp()` which calls native Chrome DevTools Protocol `DOM.setFileInputFiles` using local file paths.

### Issue 2: Save button disabled (`aria-disabled="true"`) even though text was entered
- **Causes**:
  1. Title exceeds 100 UTF-16 code units (emojis count as 2 units each). Check character length and emojis.
  2. Textbox was filled via `locator.fill()` without dispatching `input` and `change` events.
- **Fix**: Run `core.thumbnail_engine.validate_youtube_title(title)` and use `core.cdp_helper.fill_textbox()`.

### Issue 3: Clicking `#options-button` on Thumbnail Edit throws element click interception
- **Cause**: YouTube places `<button id="preview-button">` over the thumbnail card, intercepting pointer clicks.
- **Fix**: Hover over `ytcp-thumbnail-editor` first, click `#options-button` with `force=True`, and intercept file choice via `page.expect_file_chooser()`.

### Issue 4: Script hangs when uploading Avatar after Banner
- **Cause**: Closing the Banner crop modal leaves a hidden `#done-button` element in the DOM. Selecting the first button clicks the hidden button.
- **Fix**: Iterate over all `ytcp-button#done-button` elements and click only where `await btn.is_visible()` is `True`.

### Issue 5: Upload blocked by "Xác minh số điện thoại" (Phone Verification)
- **Cause**: Channel was recently created and requires YouTube Intermediate Features (Tier 2) to upload videos >15 minutes or add custom thumbnails.
- **Fix**: Click `Xác minh` to open `https://www.youtube.com/verify_phone_number` in the active GPM profile, complete SMS verification, and refresh the Studio upload page.
