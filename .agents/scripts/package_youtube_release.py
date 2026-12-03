#!/usr/bin/env python3
"""
scripts/package_youtube_release.py
==================================
YouTube Competitor Packaging Generator (Feature 14 — Milestone 5).
Generates schema-compliant, ad-friendly high-CTR metadata following
the @AmericanMonster-h7y / @InsideTrueCrimeTV standard:
  - Ad-friendly High-CTR title (70-90 characters, zero demonetizing death emojis).
  - 1-paragraph gripping synopsis, full chapter timestamps, and legal disclaimer.
  - Exactly 22 entity & competitor tags.
  - Written to `episodes/<EP>/ho_so_tai_lieu/youtube_packaging.json`.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

WORKSPACE_ROOT = Path("d:/True_Crime_Documentary_Full_Package").resolve()


def _load_runtime_guards():
    mod_name = "_root_workflow_runtime_guards"
    existing = sys.modules.get(mod_name)
    if existing is not None:
        return existing
    fp = WORKSPACE_ROOT / "core" / "services" / "workflow_runtime_guards.py"
    spec = importlib.util.spec_from_file_location(mod_name, str(fp))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_GUARDS = _load_runtime_guards()


def _fmt_hhmmss(sec: float) -> str:
    tot = max(0, int(round(float(sec))))
    h, rem = divmod(tot, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _format_chapters_from_marathon_json(chapters_json_path: Path) -> Optional[str]:
    if not chapters_json_path.is_file():
        return None
    try:
        data = json.loads(chapters_json_path.read_text(encoding="utf-8"))
        ch_list = data.get("chapters") if isinstance(data, dict) else None
        if not isinstance(ch_list, list) or len(ch_list) < 2:
            return None
        lines = ["⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:"]
        for ch in ch_list:
            ts = str(ch.get("timestamp") or _fmt_hhmmss(float(ch.get("start_sec", 0.0))))
            ttl = str(ch.get("title") or f"Case {ch.get('index', '')}").strip()
            lines.append(f"{ts} - {ttl}")
        return "\n".join(lines)
    except Exception:
        return None


def _extract_real_standalone_chapters(norm_id: str, ep_title: str, jur_raw: str, sus_raw: str) -> str:
    tl_fp = WORKSPACE_ROOT / "Remotion_Studio" / "public" / "timelines" / f"{norm_id.lower()}.json"
    act_rows: List[tuple[float, str]] = []
    if tl_fp.is_file():
        try:
            tl = json.loads(tl_fp.read_text(encoding="utf-8"))
            for tx in tl.get("textLayers") or []:
                if not isinstance(tx, dict) or tx.get("enabled", True) is False:
                    continue
                if str(tx.get("stylePreset") or "") == "act-chapter-stamp":
                    st = float(tx.get("startSec", 0.0))
                    lbl = str(tx.get("text") or "").strip()
                    sub = str(tx.get("subtext") or "").strip()
                    full_lbl = f"{lbl}: {sub}" if (lbl and sub) else (lbl or sub)
                    if st >= 20.0 and full_lbl:
                        act_rows.append((st, full_lbl))
        except Exception:
            act_rows = []
    act_rows.sort(key=lambda x: x[0])
    if len(act_rows) >= 2:
        lines = [
            "⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:",
            f"00:00:00 - Cold Open & Case Discovery ({ep_title} | {jur_raw})",
        ]
        seen_ts = {"00:00:00"}
        for st, lbl in act_rows:
            ts = _fmt_hhmmss(st)
            if ts in seen_ts:
                continue
            seen_ts.add(ts)
            lines.append(f"{ts} - {lbl}")
        return "\n".join(lines)
    return (
        "⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:\n"
        f"00:00:00 - Cold Open & Crime Discovery ({ep_title} | {jur_raw})\n"
        "00:02:30 - Act I: Initial Investigation & Witness Accounts\n"
        "00:08:00 - Act II: Crime Lab Examination & Microscopic Trace Breakthrough\n"
        f"00:15:00 - Act III: Suspect Identification ({sus_raw}) & Courtroom Resolution"
    )

# Authoritative 22 competitor tags for S14E05 legacy benchmark
COMPETITOR_TAGS_22: List[str] = [
    "Forensic Files",
    "True Crime Documentary",
    "Ari Squire",
    "Justin Newman",
    "Forensic Odontology",
    "Dental Identification",
    "Arson Investigation",
    "Lake Barrington Illinois",
    "Peter Thomas",
    "Cold Case",
    "Full Episode Remastered",
    "True Crime 2026",
    "Medical Examiner",
    "DNA Evidence",
    "Crime Scene Investigation",
    "Courtroom Trial",
    "Detective Testimony",
    "Forensic Science",
    "Staged Crime Scene",
    "Life Insurance Fraud",
    "Body Swap Mystery",
    "American Monster",
]

# Unified @AmericanMonster-h7y 22 competitor tags (`youtube_competitor_packaging.md` §6, 449/500 chars)
AMERICAN_MONSTER_TAGS_22: List[str] = [
    "Forensic Files",
    "Forensic Files full episodes",
    "Forensic Files 2026",
    "Forensic Files true crime",
    "Forensic Files documentary",
    "true crime",
    "true crime documentary",
    "forensic investigation",
    "forensic evidence",
    "criminal investigation",
    "murder investigation",
    "real murder cases",
    "cold cases",
    "criminal forensics",
    "true crime stories",
    "famous murder cases",
    "forensic detective",
    "investigation documentary",
    "true crime series",
    "medical investigation",
    "crime TV shows",
    "Forensic Files episodes",
]

DEFAULT_TIMESTAMPS = """⏱️ EPISODE CHAPTERS & CASE TIMESTAMPS:
00:00:00 - Case 1: The $5,000,000 Body Swap (Justin Newman & Ari Squire | Forensic Odontology & Arson Autopsy)
00:19:57 - Case 2: The Master Key Ambush (Jenna Verhaalen | College Student Homicide & Touch DNA Dragnet)
00:39:52 - Case 3: On The Case Investigation: Vanished in the Night (Cold Case Homicide File Part 1)
01:19:54 - Case 4: On The Case Investigation: Silent Witness (Ballistics & Microscopic Trace Breakdown Part 2)"""

DISCLAIMER_TEXT = (
    "DISCLAIMER: This documentary presentation contains real forensic science case archives, "
    "courtroom evidence, and investigative reconstructions intended for educational, historical, "
    "and public information purposes. All defendants are presumed innocent until proven guilty in a court of law."
)


def _utf16_len(text: str) -> int:
    return len(str(text or "").encode("utf-16-le")) // 2


def _build_unified_high_ctr_title(ep_title: str, ev_summary: str) -> str:
    """
    Builds a `@AmericanMonster-h7y` / GPM Rule #5 compliant title:
      `Forensic Files 2026 💀 [Human Case Hook] 🆘 True Crime Documentary`
      - Strictly `<= 96` chars AND `<= 98` UTF-16 code units (💀 and 🆘 are 2 UTF-16 units each).
      - Strictly `0% "FULL EPISODE"`.
    """
    prefix = "Forensic Files 2026 💀 "
    suffix = " 🆘 True Crime Documentary"
    # Budget for hook so total chars <= 96 and total UTF-16 <= 98 (prefix+suffix = 49 chars, 51 UTF-16)
    max_hook_chars = min(96 - len(prefix) - len(suffix), 98 - _utf16_len(prefix) - _utf16_len(suffix))
    clean_t = re.sub(r"\s*[-–:|]\s*Full\s+Episode.*$", "", str(ep_title or ""), flags=re.IGNORECASE).strip()
    clean_t = re.sub(r"\bfull\s+episode\b", "", clean_t, flags=re.IGNORECASE).strip()
    clean_t = re.sub(r"\s+", " ", clean_t).strip(" -–:|") or "Hidden Clue"

    ev_clue = re.sub(r"\s+", " ", str(ev_summary or "")).strip()
    ev_short = ev_clue.split(",")[0].split("—")[0].strip()
    if len(ev_short) > 18:
        ev_short = "One Tiny Clue"

    candidates = [
        f"The {clean_t} Mystery — {ev_short}",
        f"{clean_t} — {ev_short}",
        f"The {clean_t} Mystery — One Clue",
        f"{clean_t} — One Forensic Clue",
        clean_t,
    ]
    hook = clean_t[:max_hook_chars].rstrip(" -–:,")
    for cand in candidates:
        c = re.sub(r"\s+", " ", cand).strip()
        if 10 <= len(c) <= max_hook_chars and "full episode" not in c.lower():
            hook = c
            break
    title = f"{prefix}{hook}{suffix}"
    if len(title) > 96 or _utf16_len(title) > 98:
        trim_to = max(8, max_hook_chars - max(len(title) - 96, _utf16_len(title) - 98))
        hook = hook[:trim_to].rstrip(" -–:,")
        title = f"{prefix}{hook}{suffix}"
    return title


def _build_bespoke_episode_defaults(norm_id: str, ep_dir: Path) -> Dict[str, Any]:
    """Synthesizes unified `@AmericanMonster-h7y` title, clean description, 22 tags, portrait, and callout from `case_dossier.json`."""
    dossier_fp = ep_dir / "ho_so_tai_lieu" / "case_dossier.json"
    dossier: Dict[str, Any] = {}
    if dossier_fp.is_file():
        try:
            dossier = json.loads(dossier_fp.read_text(encoding="utf-8"))
        except Exception:
            dossier = {}

    case_name = str(dossier.get("case_name") or norm_id)
    m_title = re.search(rf"{re.escape(norm_id)}:\s*(.+?)\s*[—\-]", case_name, re.IGNORECASE)
    ep_title = m_title.group(1).strip() if m_title else case_name.split("—")[0].strip()
    ep_title = re.sub(r"\s*[-–:|]\s*Full\s+Episode.*$", "", ep_title, flags=re.IGNORECASE).strip() or norm_id

    vic_obj = dossier.get("victim")
    sus_obj = dossier.get("suspect")
    vic_raw = str((vic_obj.get("name") if isinstance(vic_obj, dict) else vic_obj) or f"Targeted Subject in {ep_title}").strip()
    sus_raw = str((sus_obj.get("name") if isinstance(sus_obj, dict) else sus_obj) or f"Primary Suspect in {ep_title}").strip()
    jur_raw = str(dossier.get("jurisdiction") or "United States").strip()
    date_raw = str(dossier.get("date_of_incident") or "Archival Record").strip()
    kev_list = [str(x).strip() for x in (dossier.get("key_evidence") or []) if str(x).strip()]

    ev_summary = kev_list[0] if kev_list else "One Tiny Clue"
    default_title = _build_unified_high_ctr_title(ep_title, ev_summary)

    # Unified standalone description repeats the clean video title (matching S13E01 / @AmericanMonster-h7y standard)
    chapters = _extract_real_standalone_chapters(norm_id, ep_title, jur_raw, sus_raw)
    base_portrait: Optional[Path] = None
    for sub_p in ("nan_nhan", "hung_thu"):
        jpgs = sorted(p for p in (ep_dir / sub_p).glob("*.jpg") if not p.name.startswith("_"))
        if jpgs:
            base_portrait = jpgs[0]
            break
    if base_portrait is None:
        base_portrait = ep_dir / "nan_nhan" / f"{norm_id.lower()}_portrait_01.jpg"

    return {
        "title": default_title,
        "synopsis": "",
        "chapters": chapters,
        "tags": list(AMERICAN_MONSTER_TAGS_22),
        "hashtags": "",
        "base_portrait": base_portrait,
        "callout_text": re.sub(r"[^A-Za-z0-9 $'-]+", "", ep_title).upper()[:24].strip() or norm_id,
    }


def generate_youtube_packaging(
    episode_id: str = "S14E05",
    output_path: Optional[str] = None,
    custom_title: Optional[str] = None,
    custom_synopsis: Optional[str] = None,
    tags: Optional[List[str]] = None,
    marathon_chapters_path: Optional[str] = None,
) -> Dict[str, Any]:
    norm_id = episode_id.upper()
    ep_dir = WORKSPACE_ROOT / "episodes" / norm_id

    existing_pkg: Dict[str, Any] = {}
    existing_fp = ep_dir / "ho_so_tai_lieu" / "youtube_packaging.json"
    if existing_fp.is_file():
        try:
            loaded_ex = json.loads(existing_fp.read_text(encoding="utf-8"))
            if isinstance(loaded_ex, dict):
                existing_pkg = loaded_ex
        except Exception:
            existing_pkg = {}

    if norm_id == "S14E05":
        title = custom_title or "The $5,000,000 Body Swap | Forensic Files Remastered True Crime Documentary"
        title = re.sub(r"\s+", " ", title).strip()
        synopsis = custom_synopsis or (
            "In Lake Barrington, Illinois, a charred body is discovered crushed beneath a five-ton diesel truck "
            "inside the burned garage of contractor Ari Squire, initially appearing to be a tragic workplace accident. "
            "However, when forensic odontology analysis disproves the identity through unmatched dental casts and an "
            "autopsy reveals zero carbon monoxide or soot in the victim's lungs, investigators uncover a cold-blooded "
            "$5,000,000 life insurance fraud scheme—exposing how 20-year-old innocent Home Depot employee Justin Newman "
            "was targeted, murdered, and used as a body double. This special 2-hour Forensic Files and True Crime "
            "Documentary Marathon features 4 complete investigation cases solved by cutting-edge forensic science, "
            "microscopic trace evidence, and relentless detective work."
        )
        chapters_block = DEFAULT_TIMESTAMPS
        hashtags = (
            "#ForensicFiles #ForensicFiles2026 #TrueCrime #TrueCrimeDocumentary #ColdCaseFiles "
            "#CrimeDocumentary #MedicalDetectives #AriSquire #JustinNewman #ForensicScience #HomicideInvestigation"
        )
        final_tags = tags if (tags and len(tags) == 22) else list(COMPETITOR_TAGS_22)
        base_portrait = ep_dir / "nan_nhan" / "s14e05_case_25_justin_newman_victim_portrait.jpg"
        callout_text = "THE $5M BODY SWAP"
    else:
        bespoke = _build_bespoke_episode_defaults(norm_id, ep_dir)
        raw_t = custom_title or bespoke["title"]
        raw_t = re.sub(r"\bfull\s+episode\b", "", raw_t, flags=re.IGNORECASE)
        title = re.sub(r"\s+", " ", raw_t).strip()
        synopsis = (custom_synopsis or bespoke["synopsis"]).strip()
        chapters_block = bespoke["chapters"]
        hashtags = bespoke["hashtags"]
        final_tags = tags if (tags and len(tags) == 22) else bespoke["tags"]
        base_portrait = bespoke["base_portrait"]
        callout_text = bespoke["callout_text"]

    # Override chapters with exact 4-case 2-Hour Marathon timestamps whenever available
    marathon_synced = False
    resolved_marathon_ch: Optional[Path] = Path(marathon_chapters_path) if marathon_chapters_path else None
    if resolved_marathon_ch is None:
        season_tag = norm_id[:3]
        for cand_ch in (
            WORKSPACE_ROOT / "output_marathon_2h" / f"Forensic_Files_{norm_id}_Remotion_NVENC_2H_chapters.json",
            WORKSPACE_ROOT / "output_marathon_2h" / season_tag / f"Forensic_Files_{norm_id}_Remotion_NVENC_2H_chapters.json",
        ):
            if cand_ch.is_file():
                resolved_marathon_ch = cand_ch
                break
    if resolved_marathon_ch is not None:
        m_ch_text = _format_chapters_from_marathon_json(resolved_marathon_ch)
        if m_ch_text:
            chapters_block = m_ch_text
            marathon_synced = True

    # Unified Description Formula:
    # - Standalone (non-S14E05 without marathon chapters & without custom synopsis): clean 1-line title repeat (`youtube_competitor_packaging.md` §6)
    # - Marathon 2H mode (`marathon_synced=True`): Title + exact 4-case 2H timestamps
    # - S14E05 / explicit custom synopsis: structured synopsis + chapters + disclaimer
    if norm_id != "S14E05" and not marathon_synced and not custom_synopsis:
        description = title
    elif norm_id != "S14E05" and marathon_synced and not custom_synopsis:
        description = f"{title}\n\n{chapters_block}"
    else:
        description = (
            f"{title}\n\n"
            f"{synopsis}\n\n"
            f"{chapters_block}\n\n"
            f"🔬 FORENSIC SCIENCE DISCIPLINES FEATURED:\n"
            f"• DNA Profiling & Serological Trace Evidence Individualization\n"
            f"• Microscopic Fiber, Hair & Toolmark Comparison\n"
            f"• Questioned Document, Geographic & Digital Forensics\n"
            f"• Crime Scene Reconstruction & Laboratory Criminalistics\n\n"
            f"{DISCLAIMER_TEXT}\n\n"
            f"{hashtags}"
        ).strip()

    thumb_standard = ep_dir / "thanh_pham_kiem_dinh" / f"{norm_id.lower()}_youtube_thumbnail_1280x720.jpg"
    thumb_chiaroscuro = ep_dir / "thanh_pham_kiem_dinh" / "thumbnail_1280x720_chiaroscuro_3badge.jpg"

    packaging_data: Dict[str, Any] = {
        "schema_version": "2.2.0",
        "episode_id": norm_id,
        "title": title,
        "title_utf16_units": _utf16_len(title),
        "description": description,
        "hashtags": hashtags,
        "tags": final_tags,
        "tags_count": len(final_tags),
        "tags_char_length": sum(len(t) for t in final_tags) + len(final_tags) - 1,
        "marathon_chapters_synced": marathon_synced,
        "marathon_chapters_source": str(resolved_marathon_ch.resolve()) if (marathon_synced and resolved_marathon_ch) else None,
        "thumbnail_path": str(thumb_standard),
        "chiaroscuro_thumbnail_path": str(thumb_chiaroscuro),
        "base_portrait_used": str(existing_pkg.get("base_portrait_used") or base_portrait),
        "callout_text": callout_text,
        "callout_font": "Impact",
        "callout_color": "#FFE500",
        "badges": [
            "NEW_crimson_brush",
            "2026_gold_metallic_3d",
            "forensic_files_gradient_logo"
        ],
        "timestamp_safe_zone_preserved": True,
        "competitor_formula": "american_monster_2026_v4_mobile_bold" if norm_id != "S14E05" else "legacy_s14e05_benchmark",
    }
    # Preserve bespoke AI-8K thumbnail lock fields so packaging refreshes never strip thumbnail metadata
    for preserve_k in ("thumbnail_style", "thumbnail_hook", "thumbnail_archetype", "suspect_portrait_used"):
        if existing_pkg.get(preserve_k):
            packaging_data[preserve_k] = existing_pkg[preserve_k]

    target_file = Path(output_path) if output_path else (ep_dir / "ho_so_tai_lieu" / "youtube_packaging.json")
    _GUARDS.atomic_write_json(target_file, packaging_data, indent=2, write_sha256=False)

    # Mirror to thanh_pham_kiem_dinh for gatekeeper parity (atomically)
    audit_target = ep_dir / "thanh_pham_kiem_dinh" / "youtube_packaging.json"
    _GUARDS.atomic_write_json(audit_target, packaging_data, indent=2, write_sha256=False)

    return packaging_data


def normalize_legacy_packaging_files(
    *,
    dry_run: bool = True,
    workspace_root: Path = WORKSPACE_ROOT,
) -> Dict[str, Any]:
    """
    Audits and optionally normalizes legacy `youtube_packaging.json` files containing `"FULL EPISODE"`
    or `> 96` chars / `> 98` UTF-16 units across `episodes/S*` (strictly preserving locked `S13E01` & `S14E05`
    and bespoke `thumbnail_style` / `thumbnail_hook` fields).
    """
    ep_root = Path(workspace_root) / "episodes"
    scanned = 0
    updated: List[Dict[str, Any]] = []
    skipped_locked: List[str] = []
    if not ep_root.is_dir():
        return {"scanned": 0, "updated_count": 0, "dry_run": dry_run, "updated": []}

    for ep_dir in sorted(d for d in ep_root.iterdir() if d.is_dir() and re.fullmatch(r"S\d{2}E\d{2}", d.name, re.I)):
        ep_up = ep_dir.name.upper()
        pkg_fp = ep_dir / "ho_so_tai_lieu" / "youtube_packaging.json"
        if not pkg_fp.is_file():
            continue
        scanned += 1
        if ep_up in ("S13E01", "S14E05"):
            skipped_locked.append(ep_up)
            continue
        try:
            doc = json.loads(pkg_fp.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(doc, dict):
            continue
        old_title = str(doc.get("title") or "").strip()
        needs_fix = ("full episode" in old_title.lower()) or (len(old_title) > 96) or (_utf16_len(old_title) > 98)
        if not needs_fix:
            continue

        # Clean `"FULL EPISODE"` in-place while preserving bespoke human hook & 💀/🆘 framing
        new_title = re.sub(r"\s*\bFULL\s+EPISODE\b\s*", " ", old_title, flags=re.IGNORECASE)
        new_title = re.sub(r"\s+", " ", new_title).strip()
        if len(new_title) > 96 or _utf16_len(new_title) > 98 or "💀" not in new_title:
            bespoke = _build_bespoke_episode_defaults(ep_up, ep_dir)
            new_title = bespoke["title"]

        updated.append(
            {
                "episode_id": ep_up,
                "old_title": old_title,
                "new_title": new_title,
                "new_utf16_units": _utf16_len(new_title),
            }
        )
        if not dry_run:
            doc["title"] = new_title
            doc["title_utf16_units"] = _utf16_len(new_title)
            old_desc = str(doc.get("description") or "").strip()
            if not old_desc or old_desc == old_title:
                doc["description"] = new_title
            elif old_desc.startswith(old_title):
                doc["description"] = new_title + old_desc[len(old_title):]
            _GUARDS.atomic_write_json(pkg_fp, doc, indent=2, write_sha256=False)
            audit_fp = ep_dir / "thanh_pham_kiem_dinh" / "youtube_packaging.json"
            if audit_fp.parent.is_dir():
                _GUARDS.atomic_write_json(audit_fp, doc, indent=2, write_sha256=False)

    return {
        "scanned": scanned,
        "updated_count": len(updated),
        "skipped_locked": skipped_locked,
        "dry_run": dry_run,
        "updated": updated,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate YouTube Competitor Packaging for Episode")
    parser.add_argument("--episode", default="S14E05", help="Episode ID (default: S14E05)")
    parser.add_argument("--output", default=None, help="Target JSON output path")
    parser.add_argument("--title", default=None, help="Custom ad-friendly title")
    parser.add_argument("--synopsis", default=None, help="Custom 1-paragraph case synopsis")
    parser.add_argument("--marathon-chapters", default=None, help="Path to 2-Hour Marathon *_chapters.json for exact 4-case timestamps")
    parser.add_argument("--normalize-all-legacy", action="store_true", help="Audit/fix legacy FULL EPISODE or >96-char titles across non-locked episodes")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files (with --normalize-all-legacy)")
    args = parser.parse_args()

    if args.normalize_all_legacy:
        summary = normalize_legacy_packaging_files(dry_run=bool(args.dry_run))
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    pkg = generate_youtube_packaging(
        episode_id=args.episode,
        output_path=args.output,
        custom_title=args.title,
        custom_synopsis=args.synopsis,
        marathon_chapters_path=args.marathon_chapters,
    )
    print(f"[YouTubePackaging] Generated packaging JSON for {pkg['episode_id']}:")
    print(f"  Title: {pkg['title']} (Length: {len(pkg['title'])})")
    print(f"  Tags: {pkg['tags_count']} tags")
    return 0


if __name__ == "__main__":
    sys.exit(main())
