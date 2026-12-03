---
description: Standardized 9-folder episode taxonomy (nan_nhan, hung_thu, boi_canh, chung_cu_phap_y, nhan_chung_dieu_tra, cold_open, ho_so_tai_lieu, thanh_pham_kiem_dinh, video_xuat), folder quotas, and NTFS hardlink synchronization.
trigger: model_decision
globs: "**/episodes/**|**/core/adapters/episode_path_resolver.py"
---

# Standardized Per-Episode Folder Taxonomy (`episodes/<EPISODE_ID>/`)

Always enforce the canonical episode directory structure via `core/adapters/episode_path_resolver.py` (`EpisodePathResolver.ensure_episode_structure` and `EpisodePathResolver.sync_episode_to_canonical_tree`):

## 7. Standardized Per-Episode Folder Taxonomy (`episodes/<EPISODE_ID>/`)
Whenever creating, harvesting, or rebuilding any episode video (`S11E27`, `S13E01`, `S14E01..S14E21`, or any unseen episode), always enforce the canonical episode directory structure:
- **Root path**: `d:\True_Crime_Documentary_Full_Package\episodes\<EPISODE_ID>\` (normalized uppercase `SxxExx`, e.g., `episodes/S14E01/`).
- Every episode folder **MUST** contain and populate the **9 standardized subdirectories**:
  1. `nan_nhan/` — Ảnh chân dung có mặt thật của nạn nhân (`>= 2–3` ảnh rõ mặt thật `VICTIM_PORTRAIT`, cấm để trống hoặc chỉ chứa ảnh nghĩa trang không có mặt người).
  2. `hung_thu/` — Ảnh mugshot/chân dung có mặt thật của nghi phạm/hung thủ (`>= 2–3` ảnh rõ mặt thật `SUSPECT_MUGSHOT`, cấm chỉ chứa ảnh cổng nhà tù không có mặt người).
  3. `boi_canh/` — Ảnh hiện trường vụ án, nhà cửa, phương tiện, bản đồ, địa danh thành phố, nghĩa trang/nhà tù bên ngoài (`CRIME_SCENE` / `LOCATION_ESTABLISHING` / `CASE_MAP`).
  4. `chung_cu_phap_y/` — Ảnh vật chứng pháp y, xét nghiệm ADN, vân tay, vết máu, hung khí, vi kính (`FORENSIC_EXHIBIT`).
  5. `nhan_chung_dieu_tra/` — Ảnh điều tra viên, chuyên gia pháp y, tòa án, thẩm phán, hồ sơ xét xử (`COURT_EXHIBIT` / `INVESTIGATION`).
  6. `cold_open/` — Các đoạn video thật của vụ án (`COLD_OPEN_CASE_VIDEO` `1920x1080` `16:9` full-bleed, `0%` nhân chứng nói chuyện, `0%` phụ đề/băng tên lower-third; đáp ứng hạn ngạch chuyển động 2 tầng: `cold_open >= 3` clip mở đầu và tổng `cold_open + case_motion_broll >= 18` clip đơn cảnh) kèm manifest nhịp cắt mở đầu.
  7. `ho_so_tai_lieu/` — Hồ sơ vụ án (`case_dossier.json`), lời thoại (`*_transcript.json`), kịch bản hình ảnh (`visual_script.json`), và manifest ghép cảnh (`footage_manifest.json` / `*_slot_manifest.json`).
  8. `thanh_pham_kiem_dinh/` — Ảnh bảng kiểm định trực quan (`*_Visual_Audit.jpg`, `*_contact_sheet.jpg`) và báo cáo kiểm định chất lượng (`quality_audit_report.json` + `.sha256`).
  9. `video_xuat/` — Video thành phẩm `.mp4` độc lập ~20 phút xuất từ Remotion NVENC (`Forensic_Files_<EPISODE_ID>_Remotion_NVENC.mp4`, `timescale=15360`) hoặc CapCut PC (`Forensic_Files_<EPISODE_ID>_<CaseSlug>_V4_Full16x9.mp4`) kèm `export_manifest.json`.
- **NTFS Hardlinks**: Maintain NTFS hardlinks (`EpisodePathResolver.safe_link_or_copy`) between `episodes/<EPISODE_ID>/` and `Forensic_Files_iOS27_App/assets/broll_cache/` so both the canonical per-episode folder tree and legacy CapCut draft paths remain 100% synchronized without duplicating disk usage.
- **One-Way Canonical Authority & Anti-Resurrection Hygiene**: `episodes/<EPISODE_ID>/` is the single source of truth. Once `episodes/<EPISODE_ID>/{nan_nhan,hung_thu}` contains `>= 2` verified portraits passing `PortraitIdentityVerifier`, `EpisodePathResolver.sync_episode_to_canonical_tree()` and batch scripts MUST NEVER copy stale/deleted `.jpg` files from legacy `broll_cache/` folders (`public_case_photos_*`, `<ep_low>/case_photos`) back into `episodes/<EPISODE_ID>/`. Always prune extra unverified (`>2`) portrait files that fail intra-folder identity or cross-folder SFace separation (`< 0.28`).
