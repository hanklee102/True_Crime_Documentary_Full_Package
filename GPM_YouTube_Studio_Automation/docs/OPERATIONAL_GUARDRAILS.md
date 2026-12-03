# GPM YouTube Studio Automation — Operational Guardrails Checklist

Every agent and engineer must verify these 6 guardrails before executing YouTube Studio operations:

### [Guardrail 1] Profile Tab & Session Safety
- [ ] Profile ID resolved via `profile_data.db` (`Profiles` table).
- [ ] GPM API port checked from `api_port.dat` (default `19995`).
- [ ] Never close unrelated tabs (`suno.com`, Gmail, downloads).
- [ ] If profile is `ALREADY_OPEN` without reachable CDP, call `/close`, wait 3s, then call `/start`.

### [Guardrail 2] Multi-Channel Session Routing
- [ ] Navigated via `https://www.youtube.com/channel_switcher` when targeting Brand Accounts.
- [ ] Explicit `/channel/<CHANNEL_ID>/...` included in every Studio URL.
- [ ] Confirmed target `UC...` ID matches `page.url` before any DOM edit.

### [Guardrail 3] Raw CDP File Transfer (>50MB)
- [ ] Never use `locator.set_input_files()` for videos >50MB.
- [ ] Use `attach_large_file_via_cdp()` (`DOM.setFileInputFiles`) for 50MB to 10+ GB videos.

### [Guardrail 4] Title Length & UTF-16 Limits
- [ ] Title length `<= 96` characters.
- [ ] UTF-16 code units `<= 98` (emojis `💀`, `🆘` count as 2 units each).
- [ ] 0% generic `"FULL EPISODE"` in title.
- [ ] Verified Save button does not show red `101+/100` error.

### [Guardrail 5] High-CTR Watermark-Free Thumbnails
- [ ] 0% bottom-right AI star watermark (✦) (run `strip_bottom_right_corner_wm()`).
- [ ] 3 Badges present: NEW top-left, 2026 gold top-right, FORENSIC | FILES bottom-left.
- [ ] Single-portrait hook at `bx = 52, by = 452` (64-68px font).
- [ ] Dual-portrait hook in center gutter (`center_x ≈ 635, center_y ≈ 440..475`).
- [ ] 0.0px face occlusion verified on all faces.

### [Guardrail 6] YouTube Studio UI Traps Handled
- [ ] Dismissed notification popups (`button:has-text('Đã hiểu')` / `button:has-text('Got it')`).
- [ ] On `/video/<id>/edit`, hovered thumbnail card before force-clicking options and file chooser.
- [ ] On `editing/profile`, iterated `ytcp-button#done-button` and clicked only visible element.
- [ ] Confirmed Save button transition to `aria-disabled == "true"`.
