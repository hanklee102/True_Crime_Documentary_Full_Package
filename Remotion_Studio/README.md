# Forensic Files — Remotion Studio & Antigravity 2.0 MCP / REST API

Hệ thống chỉnh sửa và render video lập trình bằng **Remotion 4.0.539**, kết nối trực tiếp với **Antigravity 2.0** qua cả hai giao thức **MCP (`remotion-mcp-studio`)** và **REST HTTP API (`http://127.0.0.1:3123`)**.

---

## 1. Khởi chạy nhanh

- **Cách 1 (1-Click trên Windows)**: Nháy đúp file `d:\True_Crime_Documentary_Full_Package\Start_Remotion_Studio_&_API.bat`
  - **Remotion Studio Live UI**: `http://localhost:3000`
  - **Remotion REST HTTP API**: `http://127.0.0.1:3123/api/health`
- **Cách 2 (Điều khiển trực tiếp từ Antigravity 2.0)**: Yêu cầu Antigravity gọi tool `remotion_studio_control(action="start")` hoặc gửi `POST http://127.0.0.1:3123/api/studio/control`.

---

## 2. Danh sách Compositions đã đồng bộ sẵn

| Composition ID | Thời lượng | FPS / Độ phân giải | File Timeline JSON | Cấu trúc Track |
|---|---|---|---|---|
| `ForensicFiles-Ep1-Full21m` | `1260s` (21m00s) | `30fps` • `1920x1080` | `public/timelines/ep1_full_21m.json` | Track V1 (`S11E27`, khớp khẩu hình `trimBeforeSec: 5.383`) + Track V2 (`164` B-roll & Google Lens overlays) + Track T1 (Text/Lower-Thirds) |
| `ForensicFiles-Replica-360s` | `360s` (6m00s) | `30fps` • `1920x1080` | `public/timelines/replica_360s.json` | Part 1 (`0–270s`, `33` overlays) + Part 2 (`270–360s` ảnh nền tĩnh skyscraper + âm thanh tập phụ) |
| `ForensicFiles-Full-2Hours` | `7210s` (2h00m10s) | `30fps` • `1920x1080` | `public/timelines/full_2hours.json` | Part 1 (`0–270s`, `33` overlays) + Part 2 (`270–7210s` ảnh tĩnh skyscraper + chuỗi âm thanh liên tục) |

> Toàn bộ 103+ tập phim và kho tư liệu media gốc (`downloads/`, `broll_cache/`, `storyblocks_pack/`, `templates/`, `shared_audio/`) được stream trực tiếp qua giao thức **HTTP 206 Partial Content Byte-Range** tại `http://127.0.0.1:3123/media/...` — **không sao chép file tạm, không tốn thêm 1 byte dung lượng ổ cứng, tốc độ bundle & khởi động Studio dưới 3 giây**.

---

## 3. Danh sách 15 MCP Tools (`remotion-mcp-studio`)

Đã đăng ký sẵn trong `C:\Users\hanh\.gemini\config\mcp_config.json`:

1. `remotion_get_project_status` — Kiểm tra trạng thái Studio (`:3000`), REST API (`:3123`), mounts và compositions.
2. `remotion_list_compositions` — Liệt kê thông số toàn bộ compositions.
3. `remotion_get_timeline` — Đọc timeline JSON (hỗ trợ lọc khoảng thời gian `startSec`..`endSec`).
4. `remotion_list_media_assets` — Tìm kiếm kho video B-roll, ảnh Google Lens, tập phim và templates.
5. `remotion_update_overlay_slot` — Sửa thời gian, nguồn video/ảnh, hiệu ứng Ken Burns, độ mờ, chuyển cảnh của bất kỳ slot nào trên Track V2.
6. `remotion_add_overlay_slot` — Chèn thêm B-roll/ảnh mới vào khoảng `[startSec, endSec]`.
7. `remotion_delete_overlay_slot` — Xóa một slot khỏi Track V2.
8. `remotion_upsert_text_layer` — Thêm/sửa tiêu đề vụ án (Lower-third), phụ đề hoặc watermark trên Track T1.
9. `remotion_delete_text_layer` — Xóa text layer khỏi Track T1.
10. `remotion_isolate_vocals_in_segments` — **Tách bỏ nhạc nền bản quyền CHỈ ở những đoạn chỉ định `[startSec, endSec]`** bằng AI **`UVR5 Kim_Vocal_2.onnx` (GPU RTX 2060 DirectML)**, giữ nguyên 100% giọng nói khớp khẩu hình (`0.00ms` drift), các đoạn còn lại giữ nguyên âm thanh gốc.
11. `remotion_remove_vocal_isolation_segment` — Xóa một đoạn tách nhạc theo ID hoặc truyền `'all'` để khôi phục 100% âm thanh gốc.
12. `remotion_set_main_track_and_effects` — Chỉnh video gốc Track V1 (`trimBeforeSec`, `volume`, `playbackRate`) và màu sắc/hiệu ứng (`brightness`, `contrast`, `saturation`, `vignetteIntensity`, `globalZoom`, `globalTiltDeg`).
13. `remotion_render_still_preview` — Chụp nhanh 1 frame `1920x1080` tại giây `timeSec` để kiểm tra trực quan.
14. `remotion_render_video` — Xuất video MP4 H.264/AAC cho một đoạn cắt (`startSec`..`endSec`) hoặc toàn bộ dự án.
15. `remotion_studio_control` — Bật/tắt Studio & API hoặc reset timeline về trạng thái gốc từ manifest.

---

## 4. Các Endpoint REST HTTP API (`http://127.0.0.1:3123`)

- `GET /api/health`
- `GET /api/compositions`
- `GET /api/assets?category=all&query=&limit=50`
- `GET /api/timelines/:compositionId?startSec=0&endSec=60`
- `PATCH /api/timelines/:compositionId/settings`
- `POST /api/timelines/:compositionId/overlays`
- `PATCH /api/timelines/:compositionId/overlays/:slotOrId`
- `DELETE /api/timelines/:compositionId/overlays/:slotOrId`
- `POST /api/timelines/:compositionId/texts`
- `DELETE /api/timelines/:compositionId/texts/:textId`
- `POST /api/timelines/reset`
- `POST /api/render/still`
- `POST /api/render/video` (hỗ trợ `"async": true` + theo dõi tiến độ qua `GET /api/render/jobs/:jobId`)
