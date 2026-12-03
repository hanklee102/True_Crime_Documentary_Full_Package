#!/usr/bin/env python3
"""
CLI Tool for `.agents/skills/forensic-specialized-science-resolver`:
Maps and audits specialized forensic science exhibits across the 6 core forensic
disciplines against `episodes/<EPISODE_ID>/chung_cu_phap_y/`.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from typing import Any, Dict, List, Tuple

import cv2

WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
APP_ROOT = os.path.join(WORKSPACE_ROOT, "Forensic_Files_iOS27_App")
if APP_ROOT not in sys.path:
    sys.path.insert(0, APP_ROOT)

from core.adapters.episode_path_resolver import EpisodePathResolver  # noqa: E402
from core.adapters.provenance_verifier_adapter import detect_synthetic_pil_card  # noqa: E402
from core.services.schemas import normalize_episode_id, utc_now_iso  # noqa: E402

SCIENCE_DISCIPLINE_ONTOLOGY: Dict[str, Tuple[str, ...]] = {
    "FORENSIC_ODONTOLOGY_IMPRESSION": (
        "bitemark", "dental", "tooth", "cast", "footprint", "bare_footprint", "palm_print",
        "fingerprint", "latent", "friction_ridge", "hamburger_bun", "shoe", "sneaker", "tire",
    ),
    "DNA_SEROLOGY_ELECTROPHORESIS": (
        "dna", "electrophoresis", "pcr", "str", "paternity", "swab", "serology", "genetic",
        "autorad", "pipette", "profile",
    ),
    "TOXICOLOGY_GCMS_SPECTROMETRY": (
        "toxicology", "gcms", "chromatography", "carbon_monoxide", "carboxyhemoglobin",
        "soot", "poison", "autopsy", "xray",
    ),
    "TRACE_FIBERS_TAPES_TOOLMARKS": (
        "duct_tape", "chainsaw", "frying_pan", "hammer", "claw_hammer", "utility_knife",
        "blade", "ruger", "pistol", "cartridge", "casing", "bullet", "striation", "rifling",
        "ballistics", "fiber", "paint", "wiring", "accelerant", "arson",
    ),
    "CHEMILUMINESCENCE_BLOOD_SPATTER": (
        "luminol", "bluestar", "chemiluminescence", "blood", "spatter", "stain", "sink",
    ),
    "QUESTIONED_DOCUMENTS_DIGITAL_ACOUSTIC": (
        "esda", "pager", "tty", "wiretap", "cassette", "recorder", "cctv", "surveillance",
        "hard_drive", "diary", "notebook", "telecommunications",
    ),
}


def _classify_disciplines(text: str) -> List[str]:
    low = (text or "").lower().replace("-", "_")
    matched: List[str] = []
    for disc, tokens in SCIENCE_DISCIPLINE_ONTOLOGY.items():
        if any(tok in low for tok in tokens):
            matched.append(disc)
    return matched or ["GENERAL_FORENSIC_LABORATORY"]


def resolve_and_audit_science_assets(episode_id: str) -> Dict[str, Any]:
    norm_id = normalize_episode_id(episode_id)
    resolver = EpisodePathResolver(prefer_canonical=True)
    resolver.ensure_episode_structure(norm_id)

    ho_so_dir = resolver.get_subfolder_str(norm_id, "ho_so_tai_lieu")
    forensic_dir = resolver.get_subfolder_str(norm_id, "chung_cu_phap_y")
    os.makedirs(ho_so_dir, exist_ok=True)

    dossier_path = os.path.join(ho_so_dir, "case_dossier.json")
    dossier: Dict[str, Any] = {}
    if os.path.isfile(dossier_path):
        with open(dossier_path, "r", encoding="utf-8") as f:
            dossier = json.load(f)

    exhibits = sorted(
        f for f in glob.glob(os.path.join(forensic_dir, "*.jpg"))
        if not os.path.basename(f).startswith("_")
    )

    issues: List[str] = []
    if len(exhibits) < 8:
        issues.append(f"chung_cu_phap_y/ requires >= 8 forensic exhibits, found {len(exhibits)}")

    exhibit_records: List[Dict[str, Any]] = []
    discipline_to_files: Dict[str, List[str]] = {k: [] for k in SCIENCE_DISCIPLINE_ONTOLOGY}
    discipline_to_files["GENERAL_FORENSIC_LABORATORY"] = []

    for fpath in exhibits:
        fname = os.path.basename(fpath)
        img = cv2.imread(fpath)
        if img is None:
            issues.append(f"Unreadable forensic exhibit: {fname}")
            continue
        h, w = img.shape[:2]
        syn_res = detect_synthetic_pil_card(fpath)
        is_syn = bool(syn_res.get("is_synthetic_card", False))
        if w != 1920 or h != 1080 or is_syn:
            issues.append(f"Invalid exhibit geometry or synthetic card: {fname} ({w}x{h}, syn={is_syn})")

        discs = _classify_disciplines(fname)
        for d in discs:
            discipline_to_files.setdefault(d, []).append(fname)

        exhibit_records.append(
            {
                "filename": fname,
                "resolution": f"{w}x{h}",
                "disciplines": discs,
                "is_synthetic_card": is_syn,
            }
        )

    evidence_mappings: List[Dict[str, Any]] = []
    for ev_item in dossier.get("key_evidence", []):
        req_discs = _classify_disciplines(ev_item)
        matched_files: List[str] = []
        for d in req_discs:
            matched_files.extend(discipline_to_files.get(d, []))
        if not matched_files and exhibits:
            matched_files = [os.path.basename(exhibits[0])]
        evidence_mappings.append(
            {
                "evidence_statement": ev_item,
                "disciplines": req_discs,
                "resolved_exhibits": sorted(set(matched_files)),
            }
        )

    report = {
        "schema_version": "1.0.0",
        "episode_id": norm_id.upper(),
        "generated_at": utc_now_iso(),
        "status": "PASS" if not issues else "FAIL",
        "chung_cu_phap_y_count": len(exhibits),
        "active_disciplines": {k: v for k, v in discipline_to_files.items() if v},
        "dossier_evidence_mappings": evidence_mappings,
        "exhibits": exhibit_records,
        "issues": issues,
    }

    out_path = os.path.join(ho_so_dir, "specialized_science_resolution_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    report["report_path"] = out_path
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Resolve and audit specialized forensic science exhibits")
    parser.add_argument("--episode", required=True, help="Episode ID (e.g. S14E01)")
    parser.add_argument("--audit", action="store_true", help="Audit chung_cu_phap_y/ against 6 forensic disciplines")
    args = parser.parse_args()

    res = resolve_and_audit_science_assets(args.episode)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
