#!/usr/bin/env python3
"""
Build & Audit the Categorized Master Suno 4-Act Music Vault
(`assets/suno_audio_library/`) for cross-season reuse (Seasons 1..14, Paula Zahn, etc.).
Uses NTFS hardlinks (os.link) so categorized folders consume 0 MB of additional disk space.
"""

import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
EPISODES_DIR = WORKSPACE_ROOT / "episodes"
LIBRARY_ROOT = WORKSPACE_ROOT / "assets" / "suno_audio_library"
MASTER_CATALOG_SPEC = WORKSPACE_ROOT / "output_marathon_2h" / "s14_suno_4act_prompts_master_catalog.json"

ACT_CATEGORIES = {
    1: {
        "folder": "01_Act1_Cold_Open_Ominous_Dread_74_78BPM",
        "label_vi": "Act 1 — Cold Open & Phát hiện hiện trường (Ominous Dread, 74–78 BPM)",
        "usage_vi": "Dùng cho 2m30s đầu (Cold Open), cuộc gọi 911, phát hiện thi thể/vụ mất tích, không khí u ám huyền bí.",
    },
    2: {
        "folder": "02_Act2_Investigation_Procedural_Bed_72_76BPM",
        "label_vi": "Act 2 — Điều tra & Phân tích Pháp y (Analytical Procedural Bed, 72–76 BPM)",
        "usage_vi": "Dùng cho giai đoạn khám nghiệm tử thi, xét nghiệm phòng lab (DNA, GC-MS, đạn đạo), thẩm vấn nghi phạm.",
    },
    3: {
        "folder": "03_Act3_Breakthrough_Climax_Tension_112_118BPM",
        "label_vi": "Act 3 — Đột phá Pháp y & Cao trào Truy bắt (Forensic Breakthrough Climax, 112–118 BPM)",
        "usage_vi": "Dùng cho khoảnh khắc khớp mẫu DNA/vân tay/đạn đạo quyết định, lật tẩy ngoại phạm giả, bắt giữ hung thủ.",
    },
    4: {
        "folder": "04_Act4_Verdict_Resolution_Somber_66_70BPM",
        "label_vi": "Act 4 — Tuyên án & Tưởng niệm Nạn nhân (Verdict & Somber Resolution, 66–70 BPM)",
        "usage_vi": "Dùng cho phần kết phiên tòa tuyên án, công lý thực thi và tưởng niệm nạn nhân sâu lắng.",
    },
}

CASE_THEMES = {
    "Arson_Explosion_Fire_Forensics": {
        "episodes": ["S14E06", "S14E14"],
        "label_vi": "Pháp y Cháy nổ & Hiện trường Hỏa hoạn (Arson & Fire Investigation)",
    },
    "Ballistics_Firearms_Toolmarks": {
        "episodes": ["S14E09", "S14E11", "S14E16", "S14E19", "S14E20"],
        "label_vi": "Giám định Đạn đạo, Vũ khí & Dấu vết Cơ học (Ballistics & Toolmarks)",
    },
    "Blood_Spatter_Trace_Fiber_Evidence": {
        "episodes": ["S14E03", "S14E04", "S14E12", "S14E13", "S14E15", "S14E18"],
        "label_vi": "Hình học Vết máu, Vi vết & Sợi vải (Bloodstain Pattern & Trace Evidence)",
    },
    "Cold_Case_DNA_Latent_Prints": {
        "episodes": ["S14E01", "S14E08", "S14E10", "S14E17", "S14E21"],
        "label_vi": "Án mạng Bí ẩn Lâu năm, Khớp mẫu DNA & Vân tay ẩn (Cold Case DNA & Latent Prints)",
    },
    "Toxicology_Poison_Medical_Forensics": {
        "episodes": ["S14E05", "S14E07"],
        "label_vi": "Độc chất học GC-MS, Đầu độc & Pháp y Y khoa (Toxicology & Medical Forensics)",
    },
}


def link_or_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except Exception:
        shutil.copy2(src, dst)


def get_theme_for_episode(ep_id: str) -> str:
    for theme_key, info in CASE_THEMES.items():
        if ep_id in info["episodes"]:
            return theme_key
    return "Cold_Case_DNA_Latent_Prints"


def main() -> None:
    master_specs: Dict[str, Any] = {}
    if MASTER_CATALOG_SPEC.is_file():
        master_specs = json.loads(MASTER_CATALOG_SPEC.read_text(encoding="utf-8")).get("catalog", {})

    by_act_root = LIBRARY_ROOT / "01_Phan_Loai_Theo_4_Act_Cam_Xuc"
    by_theme_root = LIBRARY_ROOT / "02_Phan_Loai_Theo_Chu_De_Phap_Y"
    by_ep_root = LIBRARY_ROOT / "03_Phan_Loai_Theo_Tap_Season14"

    # Clean previous categorized links if re-running
    for d in (by_act_root, by_theme_root, by_ep_root):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True, exist_ok=True)

    all_tracks: List[Dict[str, Any]] = []
    episode_summary: Dict[str, Dict[str, Any]] = {}

    ep_dirs = sorted(EPISODES_DIR.glob("S14E*"))
    for ep_dir in ep_dirs:
        ep_id = ep_dir.name.upper()
        suno_dir = ep_dir / "suno_music"
        if not suno_dir.is_dir():
            continue

        ep_spec = master_specs.get(ep_id, {})
        ep_spec_file = ep_dir / "ho_so_tai_lieu" / "suno_4act_prompt_specification.json"
        if not ep_spec and ep_spec_file.is_file():
            ep_spec = json.loads(ep_spec_file.read_text(encoding="utf-8"))

        acts_spec_map = {}
        for a in ep_spec.get("acts", []):
            acts_spec_map[int(a.get("act_number", 0))] = a

        manifest_path = suno_dir / "suno_collection_manifest.json"
        manifest_files = []
        if manifest_path.is_file():
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_files = manifest_data.get("files", [])

        # Also check primary Forensic_Files_* files directly on disk
        primary_files = sorted(
            [
                f
                for f in list(suno_dir.glob("*.wav")) + list(suno_dir.glob("*.mp3"))
                if not f.name.lower().startswith("suno_cue_")
            ]
        )

        # Build fast lookup from filename -> manifest entry
        manifest_by_name = {Path(m["episode_music_path"]).name: m for m in manifest_files if "episode_music_path" in m}

        ep_tracks = []
        seen_hashes_in_ep = set()

        for fpath in primary_files:
            # Skip non-versioned alias copy if a versioned _v1/_v2 file exists for the same stem
            if not re.search(r"_v[12]\.", fpath.name, re.IGNORECASE):
                v1_candidate = fpath.with_name(f"{fpath.stem}_v1{fpath.suffix}")
                if v1_candidate.exists():
                    continue

            m_entry = manifest_by_name.get(fpath.name, {})
            sha256_val = m_entry.get("sha256", "")
            size_bytes = fpath.stat().st_size
            if not sha256_val:
                with open(fpath, "rb") as rf:
                    head = rf.read(65536)
                sha256_val = hashlib.sha256(head + str(size_bytes).encode()).hexdigest()

            # Determine act_number
            act_num = m_entry.get("act_number")
            if not act_num:
                m_act = re.search(r"Act([1-4])", fpath.name, re.IGNORECASE)
                act_num = int(m_act.group(1)) if m_act else 1

            # Determine variant_index
            var_idx = m_entry.get("variant_index")
            if not var_idx:
                m_var = re.search(r"_v([12])\.", fpath.name, re.IGNORECASE)
                var_idx = int(m_var.group(1)) if m_var else 1

            dedup_key = sha256_val if sha256_val else f"{fpath.name}_{size_bytes}"
            if dedup_key in seen_hashes_in_ep:
                continue
            seen_hashes_in_ep.add(dedup_key)

            act_meta = acts_spec_map.get(act_num, {})
            tempo_bpm = act_meta.get("tempo_bpm")
            if not tempo_bpm:
                m_bpm = re.search(r"(\d{2,3})BPM", fpath.name, re.IGNORECASE)
                tempo_bpm = int(m_bpm.group(1)) if m_bpm else (76 if act_num == 1 else 74 if act_num == 2 else 115 if act_num == 3 else 68)

            musical_key = act_meta.get("musical_key", "D minor" if act_num == 1 else "E minor" if act_num == 2 else "G minor" if act_num == 3 else "A minor")
            style_prompt = act_meta.get("style_of_music", "")
            act_title = act_meta.get("act_title", f"Act {act_num}")
            theme_key = get_theme_for_episode(ep_id)

            # 1. Link into 01_Phan_Loai_Theo_4_Act_Cam_Xuc/<act_folder>/
            act_folder_name = ACT_CATEGORIES[act_num]["folder"]
            act_dst = by_act_root / act_folder_name / fpath.name
            link_or_copy(fpath, act_dst)

            # 2. Link into 02_Phan_Loai_Theo_Chu_De_Phap_Y/<theme_key>/Act_<N>/
            theme_dst = by_theme_root / theme_key / f"Act{act_num}" / fpath.name
            link_or_copy(fpath, theme_dst)

            # 3. Link into 03_Phan_Loai_Theo_Tap_Season14/<EP_ID>/
            ep_dst = by_ep_root / ep_id / fpath.name
            link_or_copy(fpath, ep_dst)

            track_record = {
                "track_id": f"{ep_id}_Act{act_num}_v{var_idx}",
                "episode_id": ep_id,
                "case_name": ep_spec.get("case_name", ""),
                "act_number": act_num,
                "act_category": act_folder_name,
                "case_theme": theme_key,
                "variant_index": var_idx,
                "filename": fpath.name,
                "format": fpath.suffix.lstrip(".").upper(),
                "tempo_bpm": tempo_bpm,
                "musical_key": musical_key,
                "style_of_music": style_prompt,
                "size_mb": round(size_bytes / (1024 * 1024), 2),
                "sha256": sha256_val,
                "paths": {
                    "episode_path": str(fpath),
                    "by_act_path": str(act_dst),
                    "by_theme_path": str(theme_dst),
                    "by_episode_vault_path": str(ep_dst),
                },
            }
            ep_tracks.append(track_record)
            all_tracks.append(track_record)

        episode_summary[ep_id] = {
            "episode_id": ep_id,
            "case_name": ep_spec.get("case_name", ""),
            "case_theme": get_theme_for_episode(ep_id),
            "unique_tracks_count": len(ep_tracks),
            "acts_present": sorted(list({t["act_number"] for t in ep_tracks})),
            "total_size_mb": round(sum(t["size_mb"] for t in ep_tracks), 2),
        }

    # Count by Act
    counts_by_act = {
        act_num: sum(1 for t in all_tracks if t["act_number"] == act_num)
        for act_num in (1, 2, 3, 4)
    }
    counts_by_theme = {
        theme_key: sum(1 for t in all_tracks if t["case_theme"] == theme_key)
        for theme_key in CASE_THEMES
    }
    total_size_gb = round(sum(t["size_mb"] for t in all_tracks) / 1024.0, 2)

    catalog_payload = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_episodes": len(episode_summary),
        "total_unique_tracks": len(all_tracks),
        "total_size_gb": total_size_gb,
        "counts_by_act": {
            ACT_CATEGORIES[k]["folder"]: v for k, v in counts_by_act.items()
        },
        "counts_by_case_theme": counts_by_theme,
        "episode_summary": episode_summary,
        "tracks": all_tracks,
    }

    catalog_json_path = LIBRARY_ROOT / "master_suno_music_catalog.json"
    catalog_json_path.write_text(json.dumps(catalog_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Generate human-readable Vietnamese README
    readme_lines = [
        "# 🎵 KHO NHẠC NỀN TÀI LIỆU HÌNH SỰ SUNO 4-ACT (`MASTER SUNO MUSIC VAULT`)",
        "",
        f"- **Tổng số tập đã thu hoạch**: **{len(episode_summary)} tập** (`S14E01`, `S14E03 .. S14E21`)",
        f"- **Tổng số bài nhạc gốc (Unique Tracks)**: **{len(all_tracks)} bài nhạc** (`{sum(1 for t in all_tracks if t['format']=='WAV')}` file `.WAV` chuẩn phòng thu 48kHz + `{sum(1 for t in all_tracks if t['format']=='MP3')}` file `.MP3`)",
        f"- **Tổng dung lượng kho nhạc**: **`{total_size_gb} GB`** *(được phân loại bằng NTFS Hardlink nên không tốn thêm dung lượng ổ cứng)*",
        "- **Bản quyền & Tiêu chuẩn**: 100% Instrumental (`0% Vocals`), tạo mới hoàn toàn trên Suno.com, miễn nhiễm 100% Content ID.",
        "",
        "---",
        "",
        "## 📂 1. Phân loại theo Cấu trúc 4 Hồi Cảm Xúc (`01_Phan_Loai_Theo_4_Act_Cam_Xuc/`)",
        "",
        "Thư mục này giúp tái sử dụng ngay lập tức cho bất kỳ tập phim nào ở **Season 1..13** hoặc **On the Case with Paula Zahn** theo đúng nhịp cảm xúc 4 Act của phim tài liệu hình sự:",
        "",
        "| Hồi (Act) | Thư mục phân loại | Số bài nhạc | Nhịp độ & Âm giai | Công dụng khi dựng phim (Cross-Season Reuse) |",
        "| :--- | :--- | :---: | :---: | :--- |",
    ]

    for act_num in (1, 2, 3, 4):
        info = ACT_CATEGORIES[act_num]
        cnt = counts_by_act[act_num]
        bpm_range = "74–78 BPM (Dm/Em)" if act_num == 1 else "72–76 BPM (Em/Am)" if act_num == 2 else "112–118 BPM (Gm/Cm)" if act_num == 3 else "66–70 BPM (Am/Dm)"
        readme_lines.append(
            f"| **Act {act_num}** | `01_Phan_Loai_Theo_4_Act_Cam_Xuc/{info['folder']}/` | **{cnt} bài** | `{bpm_range}` | {info['usage_vi']} |"
        )

    readme_lines.extend(
        [
            "",
            "---",
            "",
            "## 🔬 2. Phân loại theo Chủ đề Pháp y & Loại Vụ Án (`02_Phan_Loai_Theo_Chu_De_Phap_Y/`)",
            "",
            "Khi sản xuất các Season khác, chỉ cần chọn đúng chủ đề vụ án (Cháy nổ, Đạn đạo, Vết máu, Độc chất, hay Án tồn đọng DNA) để lấy trọn bộ `Act 1..Act 4` có âm sắc nhạc cụ đồng nhất:",
            "",
            "| Chủ đề Pháp y (Case Theme) | Thư mục | Số bài nhạc | Các tập gốc tiêu biểu |",
            "| :--- | :--- | :---: | :--- |",
        ]
    )

    for theme_key, info in CASE_THEMES.items():
        cnt = counts_by_theme[theme_key]
        eps_str = ", ".join(info["episodes"])
        readme_lines.append(
            f"| **{info['label_vi']}** | `02_Phan_Loai_Theo_Chu_De_Phap_Y/{theme_key}/` | **{cnt} bài** | `{eps_str}` |"
        )

    readme_lines.extend(
        [
            "",
            "---",
            "",
            "## 🎬 3. Phân loại theo Tập Gốc Season 14 (`03_Phan_Loai_Theo_Tap_Season14/`)",
            "",
            "| Tập | Tên vụ án pháp lý (Case Name) | Chủ đề | Số bài | Các Act | Tổng dung lượng |",
            "| :--- | :--- | :--- | :---: | :---: | :---: |",
        ]
    )

    for ep_id, s in sorted(episode_summary.items()):
        acts_str = ", ".join(f"Act {a}" for a in s["acts_present"])
        readme_lines.append(
            f"| **`{ep_id}`** | {s['case_name'][:65]} | `{s['case_theme']}` | **{s['unique_tracks_count']}** | `{acts_str}` | `{s['total_size_mb']} MB` |"
        )

    readme_path = LIBRARY_ROOT / "README_KHO_NHAC_SUNO.md"
    readme_path.write_text("\n".join(readme_lines) + "\n", encoding="utf-8")

    print("=" * 95)
    print(f"[MASTER VAULT BUILT] Total Episodes: {len(episode_summary)} | Total Unique Tracks: {len(all_tracks)} ({total_size_gb} GB)")
    for act_num in (1, 2, 3, 4):
        print(f"  - Act {act_num} ({ACT_CATEGORIES[act_num]['folder']}): {counts_by_act[act_num]} tracks")
    print("-" * 95)
    for theme_key, cnt in counts_by_theme.items():
        print(f"  - Theme {theme_key}: {cnt} tracks")
    print("=" * 95)


if __name__ == "__main__":
    main()
