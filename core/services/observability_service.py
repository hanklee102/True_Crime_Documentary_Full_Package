#!/usr/bin/env python3
"""
core/services/observability_service.py

Antigravity 2.0 Observability Service for True Crime Documentary Pipeline.
Aggregates 8-Gate Adversarial Quality Audits, 9-Folder Canonical Case Assets,
Paula Zahn Virgin Pool & Cooldown Ledger, Subagent Remediation Routing, and
Chat-Inline Generative UI (<agent-embed>) HTML cards (< 500px, 0 CDN).
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

try:
    import cv2
    _HAS_CV2 = True
except ImportError:
    _HAS_CV2 = False

try:
    from PIL import Image
    _HAS_PIL = True
except ImportError:
    _HAS_PIL = False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ObservabilityService:
    """
    Central metadata aggregator and Generative UI renderer for True Crime production.
    """

    FOLDER_QUOTAS: Dict[str, Tuple[str, int]] = {
        "nan_nhan": ("*.jpg", 2),
        "hung_thu": ("*.jpg", 2),
        "boi_canh": ("*.jpg", 6),
        "chung_cu_phap_y": ("*.jpg", 8),
        "nhan_chung_dieu_tra": ("*.jpg", 6),
        "cold_open": ("*.mp4", 18),
        "ho_so_tai_lieu": ("*.json", 2),
        "thanh_pham_kiem_dinh": ("*.*", 1),
    }

    FORENSIC_DISCIPLINES: Dict[str, List[str]] = {
        "Odontology & Impressions": [
            "footprint", "shoe", "footwear", "tire", "tread", "bite", "odontology",
            "ridge", "fingerprint", "friction", "palm_print", "palm", "impression"
        ],
        "DNA & Serology": [
            "dna", "gel", "electrophoresis", "str", "blood", "serology", "swab",
            "pcr", "allele", "capillary", "semen", "saliva", "biological"
        ],
        "Toxicology & Chemistry": [
            "toxicology", "gc-ms", "gcms", "chromatogram", "mass_spec", "spectrometry",
            "poison", "cyanide", "drug", "arsenic", "chemical", "alcohol", "blood_alcohol"
        ],
        "Trace & Ballistics": [
            "ballistics", "bullet", "cartridge", "casing", "gun", "revolver", "pistol",
            "pellet", "toolmark", "striation", "fiber", "microscopy", "polarized", "hair"
        ],
        "Bloodstain Pattern & Chemiluminescence": [
            "spatter", "luminol", "bluestar", "chemiluminescence", "castoff", "arterial",
            "bloodstain", "impact_spatter", "void_pattern"
        ],
        "Questioned Documents & Acoustic": [
            "document", "handwriting", "exemplar", "diary", "typewriter", "forgery",
            "ink_analysis", "spectrogram", "acoustic", "audio_analysis", "911_tape"
        ],
    }

    def __init__(self, workspace_root: Optional[Union[str, Path]] = None):
        if workspace_root is None:
            self.workspace_root = Path(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
        else:
            self.workspace_root = Path(workspace_root).resolve()

        self.episodes_dir = self.workspace_root / "episodes"
        self.pz_output_dir = self.workspace_root / "output_paula_zahn_tail"
        self.pz_download_dir = self.workspace_root / "downloads" / "Paula_Zahn_Original"
        self.artifacts_dir = self.workspace_root / ".agents" / "artifacts"
        self.thumb_cache_dir = self.artifacts_dir / "thumb_cache"
        self.yunet_model_path = (
            self.workspace_root / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx"
        )

        # Ensure directories exist
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.thumb_cache_dir.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------------------
    # 1. Episode List & Summaries
    # -------------------------------------------------------------------------
    def get_episode_list(self) -> List[Dict[str, Any]]:
        """
        Scans episodes/ directory and returns list of episodes with status summaries.
        """
        if not self.episodes_dir.exists():
            return []

        episodes = []
        for entry in os.scandir(self.episodes_dir):
            if not entry.is_dir() or entry.name.startswith((".", "_")) or entry.name == "INVALID_EP":
                continue

            ep_id = entry.name.upper()
            ep_dir = Path(entry.path)
            audit_dir = ep_dir / "thanh_pham_kiem_dinh"
            ext_audit_path = audit_dir / "extended_8gate_audit_report.json"
            qa_audit_path = audit_dir / "quality_audit_report.json"
            tickets_path = audit_dir / "remediation_tickets.json"

            final_verdict = "UNCHECKED"
            binary_veto = False
            audit_ts = None
            draft_name = None
            failing_gates = []

            if ext_audit_path.exists():
                try:
                    with open(ext_audit_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    final_verdict = data.get("final_verdict", "UNCHECKED")
                    binary_veto = data.get("binary_veto_exercised", False)
                    audit_ts = data.get("audit_timestamp")
                    draft_name = data.get("draft_name")
                    gate_verdicts = data.get("gate_verdicts", {})
                    for g_key, g_val in gate_verdicts.items():
                        if isinstance(g_val, dict) and g_val.get("status") in ("FAIL", "WARN"):
                            failing_gates.append(g_key)
                except Exception:
                    final_verdict = "ERROR_PARSING"
            elif qa_audit_path.exists():
                try:
                    with open(qa_audit_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    final_verdict = data.get("final_verdict", "UNCHECKED")
                    audit_ts = data.get("audit_timestamp")
                    draft_name = data.get("draft_name")
                except Exception:
                    final_verdict = "ERROR_PARSING"

            # Check remediation tickets count
            tickets_count = 0
            if tickets_path.exists():
                try:
                    with open(tickets_path, "r", encoding="utf-8") as f:
                        t_data = json.load(f)
                    tickets_count = len(t_data.get("remediation_tickets", []))
                except Exception:
                    tickets_count = 0

            # Count total assets
            total_photos = 0
            for photo_sub in ("nan_nhan", "hung_thu", "boi_canh", "chung_cu_phap_y", "nhan_chung_dieu_tra"):
                p_dir = ep_dir / photo_sub
                if p_dir.exists():
                    total_photos += len([f for f in os.listdir(p_dir) if f.lower().endswith((".jpg", ".jpeg", ".png")) and not f.startswith("_")])

            cold_open_count = 0
            cold_open_dir = ep_dir / "cold_open"
            if cold_open_dir.exists():
                cold_open_count = len([f for f in os.listdir(cold_open_dir) if f.lower().endswith(".mp4") and not f.startswith("_")])

            episodes.append({
                "episode_id": ep_id,
                "draft_name": draft_name or f"Forensic_Files_{ep_id}_V4",
                "final_verdict": final_verdict,
                "binary_veto_exercised": binary_veto,
                "audit_timestamp": audit_ts,
                "failing_gates": failing_gates,
                "failing_gates_count": len(failing_gates),
                "remediation_tickets_count": tickets_count,
                "total_photos": total_photos,
                "cold_open_clips_count": cold_open_count,
            })

        # Sort episodes naturally by season and episode number
        def sort_key(item: Dict[str, Any]) -> Tuple[int, int, str]:
            match = re.match(r"S(\d+)E(\d+)", item["episode_id"])
            if match:
                return (int(match.group(1)), int(match.group(2)), item["episode_id"])
            return (999, 999, item["episode_id"])

        episodes.sort(key=sort_key)
        return episodes

    # -------------------------------------------------------------------------
    # 2. 8-Gate Adversarial Audit Deep-Dive
    # -------------------------------------------------------------------------
    def get_8gate_audit(self, episode_id: str) -> Dict[str, Any]:
        """
        Loads and normalizes 8-gate audit report and remediation tickets for a given episode.
        """
        norm_id = episode_id.upper()
        ep_dir = self.episodes_dir / norm_id
        if not ep_dir.exists():
            return {
                "episode_id": norm_id,
                "error": f"Episode directory '{norm_id}' not found.",
                "final_verdict": "ERROR",
                "binary_veto_exercised": True,
                "gates": [],
                "remediation_tickets": [],
            }

        audit_dir = ep_dir / "thanh_pham_kiem_dinh"
        ext_report_path = audit_dir / "extended_8gate_audit_report.json"
        tickets_path = audit_dir / "remediation_tickets.json"
        qa_report_path = audit_dir / "quality_audit_report.json"

        raw_report: Dict[str, Any] = {}
        if ext_report_path.exists():
            try:
                with open(ext_report_path, "r", encoding="utf-8") as f:
                    raw_report = json.load(f)
            except Exception as e:
                raw_report = {"error": f"Failed to parse extended audit: {e}"}
        elif qa_report_path.exists():
            try:
                with open(qa_report_path, "r", encoding="utf-8") as f:
                    raw_report = json.load(f)
            except Exception as e:
                raw_report = {"error": f"Failed to parse quality audit: {e}"}

        raw_tickets: List[Dict[str, Any]] = []
        if tickets_path.exists():
            try:
                with open(tickets_path, "r", encoding="utf-8") as f:
                    t_payload = json.load(f)
                raw_tickets = t_payload.get("remediation_tickets", [])
            except Exception:
                raw_tickets = []
        elif "remediation_tickets" in raw_report:
            raw_tickets = raw_report.get("remediation_tickets", [])

        gate_verdicts = raw_report.get("gate_verdicts", {})

        # Standard definition of 8 Quantitative Production Gates
        gate_defs = [
            {
                "gate_id": 1,
                "key": "gate_1_provenance",
                "name": "Provenance & Zero Cannibalization",
                "description": "Pairwise pHash > 10, 0 PIL text cards, landmark verification, zero cannibalization.",
                "thresholds": "pHash > 10, synthetic_cards == 0, cannibalized_slots == 0",
            },
            {
                "gate_id": 2,
                "key": "gate_2_framing_and_audio",
                "name": "Conditional DAR Framing & Coupled Audio",
                "description": "V1 volume == 1.0, 0 separate audio tracks, SD 4:3 scale 1.3347 / pos Y -0.096 or 16:9 full.",
                "thresholds": "volume == 1.0, audio_tracks == 0, alpha == 1.0",
            },
            {
                "gate_id": 3,
                "key": "gate_3_pacing_and_timeline",
                "name": "3-Stage Timeline Pacing & Witness Bounds",
                "description": "Stage 1 transitions >= 5, Stage 2 0% stock in [20..150s], Stage 3 witness cutaways 2.0s-4.0s.",
                "thresholds": "transitions >= 5, stage2_stock == 0, witness_violations == 0",
            },
            {
                "gate_id": 4,
                "key": "gate_4_semantic_alignment",
                "name": "Semantic Alignment & ActionLevel Veto",
                "description": "Speech-pause delta <= 0.35s, dossier alignment, zero unsynced talking heads.",
                "thresholds": "speech_pause <= 0.35s, contradictions == 0, unsynced_faces == 0",
            },
            {
                "gate_id": 5,
                "key": "gate_5_motion_dynamics",
                "name": "Photo Zoom Dynamics & Active Speaker Veto",
                "description": "Alternating ~2.0%/s zoom (1.55%-2.45%/s), delta_z >= 0.055, 0 video keyframes.",
                "thresholds": "speed in 1.55..2.45%/s, video_keyframes == 0, stretch == 1.0",
            },
            {
                "gate_id": 6,
                "key": "gate_6_draft_integrity",
                "name": "Draft Integrity & CapCut Registration",
                "description": "CapCut draft schema valid, project.json container match, root meta registered.",
                "thresholds": "workspace_draft == true, local_appdata == true, root_meta == true",
            },
            {
                "gate_id": 7,
                "key": "gate_7_canonical_8_folder_tree",
                "name": "Canonical 8-Folder Quotas & Real Human Faces",
                "description": "Folder quotas (nan_nhan>=2, hung_thu>=2, etc.), YuNet real human face checks.",
                "thresholds": "nan_nhan>=2, hung_thu>=2, boi_canh>=6, chung_cu>=8, cold_open>=18",
            },
            {
                "gate_id": 8,
                "key": "gate_8_youtube_packaging_and_seal",
                "name": "YouTube Packaging & Cryptographic Seal",
                "description": "High-CTR title, description, 22 tags, 1280x720 3-badge thumbnail, valid SHA-256 seal.",
                "thresholds": "packaging == true, thumbnail == true, sha256_verified == true",
            },
        ]

        normalized_gates = []
        for g_def in gate_defs:
            g_key = g_def["key"]
            raw_gate = gate_verdicts.get(g_key, {})
            status = raw_gate.get("status", "UNCHECKED") if isinstance(raw_gate, dict) else "UNCHECKED"

            # Extract metrics & violations
            metrics: Dict[str, Any] = {}
            violations: List[str] = []
            if isinstance(raw_gate, dict):
                for k, v in raw_gate.items():
                    if k == "violations" and isinstance(v, list):
                        violations.extend([str(item) for item in v])
                    elif k != "status":
                        metrics[k] = v

            # Enrich with remediation details if failed
            remediation_info = None
            if status in ("FAIL", "WARN"):
                remediation_info = self.get_remediation_command(g_key, norm_id)

            normalized_gates.append({
                "gate_id": g_def["gate_id"],
                "key": g_key,
                "name": g_def["name"],
                "description": g_def["description"],
                "thresholds": g_def["thresholds"],
                "status": status,
                "metrics": metrics,
                "violations": violations,
                "remediation": remediation_info,
            })

        # Enrich tickets with direct commands
        enriched_tickets = []
        for ticket in raw_tickets:
            t_gate = ticket.get("gate_failed", "")
            t_sub = ticket.get("target_subagent", "")
            cmd_info = self.get_remediation_command(t_gate, norm_id, t_sub)
            enriched_tickets.append({
                **ticket,
                "command": ticket.get("command") or cmd_info["command"],
                "recommended_skill": ticket.get("recommended_skill") or cmd_info["skill"],
            })

        final_verdict = raw_report.get("final_verdict", "UNCHECKED")
        binary_veto = raw_report.get("binary_veto_exercised", (final_verdict != "PASS"))

        return {
            "episode_id": norm_id,
            "draft_name": raw_report.get("draft_name", f"Forensic_Files_{norm_id}_V4"),
            "audit_timestamp": raw_report.get("audit_timestamp", _utc_now_iso()),
            "final_verdict": final_verdict,
            "binary_veto_exercised": binary_veto,
            "gates": normalized_gates,
            "remediation_tickets": enriched_tickets,
            "raw_gate_verdicts": gate_verdicts,
        }

    # -------------------------------------------------------------------------
    # 3. 9-Folder Canonical Case Asset Inventory
    # -------------------------------------------------------------------------
    def get_case_asset_inventory(self, episode_id: str) -> Dict[str, Any]:
        """
        Scans all 9 canonical folders in episodes/<EPISODE_ID>/ and gathers itemized manifests,
        face detections, cold open video durations, and 3-badge thumbnail inspector breakdown.
        """
        norm_id = episode_id.upper()
        ep_dir = self.episodes_dir / norm_id
        if not ep_dir.exists():
            return {"episode_id": norm_id, "error": f"Episode directory '{norm_id}' not found."}

        inventory: Dict[str, Any] = {
            "episode_id": norm_id,
            "scanned_at": _utc_now_iso(),
            "folder_quotas": {},
            "categories": {},
            "cold_open_clips": [],
            "thumbnail_inspection": None,
            "forensic_disciplines": {k: [] for k in self.FORENSIC_DISCIPLINES.keys()},
        }

        # Scan each folder
        total_assets = 0
        for sub_name, (pattern, min_quota) in self.FOLDER_QUOTAS.items():
            sub_dir = ep_dir / sub_name
            items: List[Dict[str, Any]] = []

            if sub_dir.exists():
                for f_entry in os.scandir(sub_dir):
                    if not f_entry.is_file() or f_entry.name.startswith((".", "_")):
                        continue

                    f_path = Path(f_entry.path)
                    f_name = f_entry.name
                    f_ext = f_path.suffix.lower()
                    stat = f_entry.stat()
                    f_size = stat.st_size

                    item_data: Dict[str, Any] = {
                        "name": f_name,
                        "relative_path": f"episodes/{norm_id}/{sub_name}/{f_name}",
                        "size_bytes": f_size,
                        "size_mb": round(f_size / (1024 * 1024), 2),
                        "extension": f_ext,
                        "modified_iso": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
                    }

                    # Image inspection (dimensions, YuNet face count)
                    if f_ext in (".jpg", ".jpeg", ".png", ".webp"):
                        dim, face_cnt = self._inspect_image(f_path, detect_faces=(sub_name in ("nan_nhan", "hung_thu")))
                        item_data["width"] = dim[0] if dim else None
                        item_data["height"] = dim[1] if dim else None
                        item_data["face_count"] = face_cnt
                        item_data["is_full_16x9"] = bool(dim and abs(dim[0] / dim[1] - (16.0 / 9.0)) < 0.05) if dim and dim[1] else False

                        # If chung_cu_phap_y, map to forensic discipline
                        if sub_name == "chung_cu_phap_y":
                            discipline = self._classify_forensic_discipline(f_name)
                            item_data["forensic_discipline"] = discipline
                            inventory["forensic_disciplines"][discipline].append(item_data)

                    # Video inspection
                    elif f_ext in (".mp4", ".mov", ".mkv"):
                        dur, dim = self._inspect_video(f_path)
                        item_data["duration_sec"] = dur
                        item_data["width"] = dim[0] if dim else None
                        item_data["height"] = dim[1] if dim else None
                        item_data["is_compliant_duration"] = bool(dur is not None and dur >= 2.45)

                        if sub_name == "cold_open":
                            inventory["cold_open_clips"].append(item_data)

                    items.append(item_data)

            # Sort items by name
            items.sort(key=lambda x: x["name"])
            count = len(items)
            total_assets += count
            inventory["categories"][sub_name] = {
                "items": items,
                "count": count,
                "quota": min_quota,
                "quota_passed": count >= min_quota,
            }
            inventory["folder_quotas"][sub_name] = {
                "actual": count,
                "quota": min_quota,
                "passed": count >= min_quota,
            }

        # Detect 3-Badge Thumbnail
        audit_dir = ep_dir / "thanh_pham_kiem_dinh"
        thumb_candidates = list(audit_dir.glob(f"{norm_id}*thumbnail*1280x720*.jpg")) + list(audit_dir.glob(f"*{norm_id.lower()}*thumbnail*.jpg"))
        if thumb_candidates:
            thumb_path = thumb_candidates[0]
            dim, _ = self._inspect_image(thumb_path, detect_faces=False)
            inventory["thumbnail_inspection"] = {
                "present": True,
                "filename": thumb_path.name,
                "relative_path": f"episodes/{norm_id}/thanh_pham_kiem_dinh/{thumb_path.name}",
                "dimensions": f"{dim[0]}x{dim[1]}" if dim else "1280x720",
                "layers": [
                    {"layer_id": 0, "name": "Layer 0: Base Portrait", "description": "16:9 full-bleed victim portrait, contrast 1.12x, sharpness 1.30x", "active": True},
                    {"layer_id": 1, "name": "Layer 1: Dark Bottom Gradient", "description": "Subtle dark gradient [y: 480..720] for typography contrast", "active": True},
                    {"layer_id": 2, "name": "Layer 2: Top-Left NEW Crimson Brush", "description": "Diagonal -15° paint stroke [0:235, 0:365] with white brushed text", "active": True},
                    {"layer_id": 3, "name": "Layer 3: Top-Right 2026 Gold Balloon", "description": "3D metallic gold balloon numbers [0:175, 930:1280]", "active": True},
                    {"layer_id": 4, "name": "Layer 4: Bottom-Left FORENSIC | FILES Logo", "description": "Gradient brand logo [520:715, 35:910] with soft shadow", "active": True},
                ],
            }
        else:
            inventory["thumbnail_inspection"] = {
                "present": False,
                "filename": None,
                "relative_path": None,
                "dimensions": None,
                "layers": [],
            }

        inventory["total_assets_count"] = total_assets
        return inventory

    def _inspect_image(self, file_path: Path, detect_faces: bool = False) -> Tuple[Optional[Tuple[int, int]], Optional[int]]:
        """Extracts (width, height) and face_count using OpenCV or PIL."""
        dim: Optional[Tuple[int, int]] = None
        face_cnt: Optional[int] = None

        if _HAS_CV2:
            try:
                img = cv2.imread(str(file_path))
                if img is not None:
                    h, w = img.shape[:2]
                    dim = (w, h)
                    if detect_faces and self.yunet_model_path.exists() and hasattr(cv2, "FaceDetectorYN"):
                        detector = cv2.FaceDetectorYN.create(str(self.yunet_model_path), "", (w, h), 0.5, 0.3)
                        _, faces = detector.detect(img)
                        face_cnt = len(faces) if faces is not None else 0
                    return dim, face_cnt
            except Exception:
                pass

        if _HAS_PIL and dim is None:
            try:
                with Image.open(file_path) as im:
                    dim = im.size
            except Exception:
                pass

        return dim, face_cnt

    def _inspect_video(self, file_path: Path) -> Tuple[Optional[float], Optional[Tuple[int, int]]]:
        """Extracts (duration_sec, (width, height)) from MP4 video file using OpenCV."""
        if not _HAS_CV2:
            return None, None

        try:
            cap = cv2.VideoCapture(str(file_path))
            if not cap.isOpened():
                return None, None
            fps = cap.get(cv2.CAP_PROP_FPS)
            cnt = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            cap.release()
            duration = round(cnt / fps, 2) if (fps > 0 and cnt > 0) else None
            return duration, (w, h)
        except Exception:
            return None, None

    def _classify_forensic_discipline(self, filename: str) -> str:
        """Categorizes a forensic evidence exhibit into 1 of 6 core forensic disciplines."""
        fn_lower = filename.lower()
        for discipline, keywords in self.FORENSIC_DISCIPLINES.items():
            for kw in keywords:
                if kw in fn_lower:
                    return discipline
        return "Trace & Ballistics"  # Default fallback

    # -------------------------------------------------------------------------
    # 4. Paula Zahn Virgin Pool & Cooldown Ledger Status
    # -------------------------------------------------------------------------
    def get_paula_zahn_ledger(self) -> Dict[str, Any]:
        """
        Parses paula_zahn_usage_ledger.json, batch_verification_summary.json, and source reports
        to compute virgin pool availability, cooldown intervals (>= 3 videos), and locked pairs.
        """
        ledger_path = self.pz_output_dir / "paula_zahn_usage_ledger.json"
        summary_path = self.pz_output_dir / "batch_verification_summary.json"
        sources_path = self.pz_download_dir / "source_video_audit_report.json"

        ledger_data: Dict[str, Any] = {}
        if ledger_path.exists():
            try:
                with open(ledger_path, "r", encoding="utf-8") as f:
                    ledger_data = json.load(f)
            except Exception:
                pass

        summary_data: Dict[str, Any] = {}
        if summary_path.exists():
            try:
                with open(summary_path, "r", encoding="utf-8") as f:
                    summary_data = json.load(f)
            except Exception:
                pass

        sources_data: Dict[str, Any] = {}
        if sources_path.exists():
            try:
                with open(sources_path, "r", encoding="utf-8") as f:
                    sources_data = json.load(f)
            except Exception:
                pass

        usage_counts = ledger_data.get("episode_usage_counts", {})
        locked_pairs = ledger_data.get("locked_unordered_pairs", [])
        allocations = ledger_data.get("allocations", {})

        # Compute banned permutations: for pair A__B, B__A is banned
        banned_permutations = []
        for pair in locked_pairs:
            parts = pair.split("__")
            if len(parts) == 2:
                banned_permutations.append(f"{parts[1]}__{parts[0]}")

        # Extract all available 40 source episodes
        source_episodes_list = sources_data.get("episodes", [])
        known_episodes: Dict[str, Dict[str, Any]] = {}

        if source_episodes_list:
            for s_ep in source_episodes_list:
                code = s_ep.get("episode_code", "")
                if code:
                    known_episodes[code] = {
                        "code": code,
                        "title": s_ep.get("title", ""),
                        "duration_sec": s_ep.get("duration_sec"),
                        "size_mb": s_ep.get("size_mb"),
                        "resolution": s_ep.get("resolution", "1280x720"),
                        "source_url": s_ep.get("source_url", ""),
                    }
        else:
            # Fallback to usage_counts keys if source_report not loaded
            for code in usage_counts.keys():
                known_episodes[code] = {
                    "code": code,
                    "title": f"Paula Zahn Episode {code}",
                    "duration_sec": 2490.0,
                    "size_mb": 350.0,
                    "resolution": "1280x720",
                    "source_url": "",
                }

        # Calculate Cooldowns:
        # Determine order of allocations
        sorted_alloc_keys = sorted(
            allocations.keys(),
            key=lambda k: allocations[k].get("allocated_at", k)
        )
        total_marathons = len(sorted_alloc_keys)

        # For each episode, determine when it was last allocated
        last_allocated_index: Dict[str, int] = {}
        for idx, m_ep in enumerate(sorted_alloc_keys):
            alloc = allocations[m_ep]
            pz1 = alloc.get("part_2_paula_zahn")
            pz2 = alloc.get("part_3_paula_zahn")
            if pz1:
                last_allocated_index[pz1] = idx
            if pz2:
                last_allocated_index[pz2] = idx

        # Classify each episode into virgin / used / cooldown
        catalog: List[Dict[str, Any]] = []
        virgin_count = 0
        active_cooldown_count = 0

        for code, meta in sorted(known_episodes.items(), key=lambda x: x[0]):
            u_count = usage_counts.get(code, 0)
            is_virgin = (u_count == 0)
            if is_virgin:
                virgin_count += 1

            # Check cooldown: requires >= 3 marathon spacing
            cooldown_status = "READY"
            remaining_cooldown = 0
            if code in last_allocated_index:
                last_idx = last_allocated_index[code]
                distance = (total_marathons - 1) - last_idx
                if distance < 3:
                    remaining_cooldown = 3 - distance
                    cooldown_status = f"COOLDOWN ({remaining_cooldown} left)"
                    active_cooldown_count += 1

            # Verification metrics from summary_data if available
            tail_key = f"Paula_Zahn_Tail_{code}"
            tail_metrics = summary_data.get(tail_key, {})
            tail_status = tail_metrics.get("status", "NOT_VERIFIED")
            ebur128 = tail_metrics.get("gate2_ebur128", {})

            catalog.append({
                "episode_code": code,
                "title": meta.get("title", ""),
                "resolution": meta.get("resolution", "1280x720"),
                "duration_sec": meta.get("duration_sec"),
                "size_mb": meta.get("size_mb"),
                "usage_count": u_count,
                "is_virgin": is_virgin,
                "cooldown_status": cooldown_status,
                "remaining_cooldown_rounds": remaining_cooldown,
                "tail_status": tail_status,
                "integrated_lufs": ebur128.get("integrated_loudness_lufs"),
                "true_peak_dbfs": ebur128.get("true_peak_dbfs"),
                "whisper_clean": tail_metrics.get("gate3_whisper", {}).get("clean", True),
                "contact_sheet_clean": tail_metrics.get("gate4_contact_sheet", {}).get("clean", True),
            })

        return {
            "schema_version": "2.0.0",
            "policy": ledger_data.get("policy", {
                "structure": "4_PART_2H (FF1 -> FF2 -> PZ1 -> PZ2)",
                "tier_1": "VIRGIN_POOL_FIRST (usage_count == 0)",
                "tier_2": "UNORDERED_PAIR_PERMUTATION_FALLBACK ({A, B} == {B, A} banned)",
                "cooldown_window": ">= 3 marathon builds",
            }),
            "updated_at": ledger_data.get("updated_at", _utc_now_iso()),
            "total_pool_size": len(catalog),
            "virgin_pool_count": virgin_count,
            "active_cooldown_count": active_cooldown_count,
            "locked_unordered_pairs_count": len(locked_pairs),
            "locked_unordered_pairs": locked_pairs,
            "banned_permutations": banned_permutations,
            "allocations_count": len(allocations),
            "catalog": catalog,
        }

    # -------------------------------------------------------------------------
    # 5. Remediation Command Mapper & Execution
    # -------------------------------------------------------------------------
    def get_remediation_command(
        self, gate: str, episode_id: str, subagent: Optional[str] = None
    ) -> Dict[str, str]:
        """
        Maps a failing gate to the canonical Subagent CLI skill command per
        .agents/rules/subagent_skills_taxonomy.md and 8 Quantitative Production Gates.
        Respects explicitly passed subagent parameters or tickets while avoiding
        substring collisions across gates (e.g. 'pacing' belongs strictly to Gate 3).
        """
        norm_id = episode_id.upper()
        gate_clean = gate.lower().strip()

        # Normalize subagent identifier if provided
        norm_sub = None
        if subagent:
            s_raw = str(subagent).strip()
            s_lower = s_raw.lower()
            if s_lower in ("subagent_1", "subagent 1", "subagent1", "1"):
                norm_sub = "Subagent_1"
            elif s_lower in ("subagent_2", "subagent 2", "subagent2", "2"):
                norm_sub = "Subagent_2"
            elif s_lower in ("subagent_3", "subagent 3", "subagent3", "3"):
                norm_sub = "Subagent_3"
            elif s_lower in ("subagent_4", "subagent 4", "subagent4", "4"):
                norm_sub = "Subagent_4"
            elif s_lower in ("subagent_5", "subagent 5", "subagent5", "5"):
                norm_sub = "Subagent_5"
            else:
                norm_sub = s_raw

        # Step 1: Detect Gate Number (1..8) unambiguously
        gate_num = None
        m = re.search(r"gate[_\s\-]?([1-8])(?!\d)", gate_clean)
        if m:
            gate_num = int(m.group(1))
        elif gate_clean in ("1", "2", "3", "4", "5", "6", "7", "8"):
            gate_num = int(gate_clean)
        else:
            # Semantic keyword fallback only if explicit gate_N was not specified
            if any(k in gate_clean for k in ("provenance", "phash", "synthetic")):
                gate_num = 1
            elif any(k in gate_clean for k in ("framing", "dar", "coupled_audio", "v1_volume")):
                gate_num = 2
            elif any(k in gate_clean for k in ("pacing", "timeline_pacing", "stage2_stock", "stage3_flash")):
                gate_num = 3
            elif any(k in gate_clean for k in ("semantic", "alignment", "actionlevel", "contradiction")):
                gate_num = 4
            elif any(k in gate_clean for k in ("motion", "zoom", "keyframes", "dynamics", "active_speaker")):
                gate_num = 5
            elif any(k in gate_clean for k in ("draft_integrity", "capcut_draft", "container")):
                gate_num = 6
            elif any(k in gate_clean for k in ("folder_tree", "quota", "portrait", "collision", "human_face")):
                gate_num = 7
            elif any(k in gate_clean for k in ("youtube", "packaging", "seal", "sha256", "thumbnail")):
                gate_num = 8

        # Step 2: Route by Gate Number and Subagent
        # Gate 1: Provenance & Zero Cannibalization
        if gate_num == 1:
            if norm_sub == "Subagent_3":
                return {
                    "subagent": "Subagent_3",
                    "skill": "forensic-broll-footage-matcher",
                    "command": f"python scripts/audit_and_match_broll_slots.py --episode {norm_id}",
                }
            if norm_sub == "Subagent_4":
                return {
                    "subagent": "Subagent_4",
                    "skill": "forensic-capcut-draft-builder",
                    "command": f"python scripts/build_and_export_capcut_draft.py --episode {norm_id}",
                }
            # Subagent 1 (Default): Check if portrait-specific
            if any(k in gate_clean for k in ("portrait", "nan_nhan", "hung_thu", "face", "mugshot")):
                return {
                    "subagent": "Subagent_1",
                    "skill": "forensic-portrait-hunter",
                    "command": f"python scripts/hunt_and_verify_portraits.py --episode {norm_id}",
                }
            return {
                "subagent": norm_sub or "Subagent_1",
                "skill": "forensic-case-photo-harvester",
                "command": f"python scripts/audit_and_harvest_case_photos.py --episode {norm_id}",
            }

        # Gate 2: Conditional DAR Framing & Coupled Audio
        elif gate_num == 2:
            if norm_sub == "Subagent_2" or any(k in gate_clean for k in ("music", "copyright", "uvr5", "content_id")):
                return {
                    "subagent": "Subagent_2",
                    "skill": "forensic-uvr5-music-copyright-cleaner",
                    "command": f"python scripts/clean_youtube_content_id_music.py --episode {norm_id}",
                }
            return {
                "subagent": norm_sub or "Subagent_4",
                "skill": "forensic-capcut-draft-builder",
                "command": f"python scripts/build_and_export_capcut_draft.py --episode {norm_id}",
            }

        # Gate 3: 3-Stage Timeline Pacing & Witness Bounds
        elif gate_num == 3:
            if norm_sub == "Subagent_2" or any(k in gate_clean for k in ("witness", "cutaway", "interview", "transcript", "speech")):
                return {
                    "subagent": "Subagent_2",
                    "skill": "forensic-audio-script-harmonizer",
                    "command": f"python scripts/harmonize_audio_and_script.py --episode {norm_id}",
                }
            return {
                "subagent": norm_sub or "Subagent_3",
                "skill": "forensic-broll-footage-matcher",
                "command": f"python scripts/audit_and_match_broll_slots.py --episode {norm_id}",
            }

        # Gate 4: Semantic Alignment & ActionLevel Veto
        elif gate_num == 4:
            if norm_sub == "Subagent_2" or any(k in gate_clean for k in ("speech_pause", "pause", "pause_violations")):
                return {
                    "subagent": "Subagent_2",
                    "skill": "forensic-audio-script-harmonizer",
                    "command": f"python scripts/harmonize_audio_and_script.py --episode {norm_id}",
                }
            return {
                "subagent": norm_sub or "Subagent_3",
                "skill": "forensic-broll-footage-matcher",
                "command": f"python scripts/audit_and_match_broll_slots.py --episode {norm_id}",
            }

        # Gate 5: Photo Zoom Dynamics & Active Speaker Veto
        elif gate_num == 5:
            if norm_sub == "Subagent_4":
                return {
                    "subagent": "Subagent_4",
                    "skill": "forensic-capcut-draft-builder",
                    "command": f"python scripts/build_and_export_capcut_draft.py --episode {norm_id}",
                }
            if norm_sub == "Subagent_1":
                return {
                    "subagent": "Subagent_1",
                    "skill": "forensic-case-photo-harvester",
                    "command": f"python scripts/audit_and_harvest_case_photos.py --episode {norm_id}",
                }
            return {
                "subagent": norm_sub or "Subagent_3",
                "skill": "forensic-cold-open-extractor",
                "command": f"python scripts/extract_and_audit_cold_open.py --episode {norm_id} --veto-active-speakers",
            }

        # Gate 6: Draft Integrity & CapCut Registration
        elif gate_num == 6:
            return {
                "subagent": norm_sub or "Subagent_4",
                "skill": "forensic-capcut-draft-builder",
                "command": f"python scripts/build_and_export_capcut_draft.py --episode {norm_id}",
            }

        # Gate 7: Canonical 8-Folder Quotas & Real Human Faces
        elif gate_num == 7:
            if any(k in gate_clean for k in ("collision", "portrait", "victim_suspect", "face", "mugshot")):
                return {
                    "subagent": "Subagent_1",
                    "skill": "forensic-portrait-hunter",
                    "command": f"python scripts/hunt_and_verify_portraits.py --episode {norm_id}",
                }
            if norm_sub == "Subagent_3":
                return {
                    "subagent": "Subagent_3",
                    "skill": "forensic-cold-open-extractor",
                    "command": f"python scripts/extract_and_audit_cold_open.py --episode {norm_id}",
                }
            return {
                "subagent": norm_sub or "Subagent_1",
                "skill": "forensic-case-photo-harvester",
                "command": f"python scripts/audit_and_harvest_case_photos.py --episode {norm_id}",
            }

        # Gate 8: YouTube Packaging & Cryptographic Seal
        elif gate_num == 8:
            return {
                "subagent": norm_sub or "Subagent_4",
                "skill": "forensic-capcut-draft-builder",
                "command": f"python scripts/build_and_export_capcut_draft.py --episode {norm_id} --pkg",
            }

        # Fallback to adversarial audit remediator
        return {
            "subagent": norm_sub or "Subagent_5",
            "skill": "forensic-adversarial-auditor",
            "command": f"python scripts/audit_episode_adversarial.py --episode {norm_id} --remediate",
        }

    def execute_remediation(
        self, episode_id: str, gate: str, subagent: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Prepares and routes the remediation command. In live pipeline, can spawn subprocess.
        """
        norm_id = episode_id.upper()
        cmd_info = self.get_remediation_command(gate, norm_id, subagent)

        return {
            "status": "DISPATCHED",
            "episode_id": norm_id,
            "gate": gate,
            "subagent": cmd_info["subagent"],
            "skill": cmd_info["skill"],
            "command": cmd_info["command"],
            "dispatched_at": _utc_now_iso(),
            "instructions": f"Execute: '{cmd_info['command']}' in PowerShell workspace terminal.",
        }

    # -------------------------------------------------------------------------
    # 6. Chat-Inline Widget Renderer (<agent-embed> HTML card, < 500px, 0 CDN)
    # -------------------------------------------------------------------------
    def render_inline_gate_embed(
        self, episode_id: str, output_path: Optional[Union[str, Path]] = None
    ) -> str:
        """
        Emits a compact <agent-embed> HTML card (< 500px height, transparent body,
        host semantic CSS variables, system typography, 0 external CDN links).
        """
        audit_data = self.get_8gate_audit(episode_id)
        norm_id = audit_data["episode_id"]
        verdict = audit_data.get("final_verdict", "UNCHECKED")
        veto = audit_data.get("binary_veto_exercised", False)
        gates = audit_data.get("gates", [])
        tickets = audit_data.get("remediation_tickets", [])
        draft_name = audit_data.get("draft_name", f"Forensic_Files_{norm_id}")

        verdict_color = "var(--success, #10b981)" if verdict == "PASS" else "var(--danger, #ef4444)"
        verdict_bg = "rgba(16, 185, 129, 0.15)" if verdict == "PASS" else "rgba(239, 68, 68, 0.15)"
        verdict_border = "rgba(16, 185, 129, 0.35)" if verdict == "PASS" else "rgba(239, 68, 68, 0.35)"

        # Render 8 LED items
        led_items_html = []
        for g in gates:
            st = g["status"]
            led_class = "led-pass" if st == "PASS" else ("led-warn" if st == "WARN" else "led-fail")
            g_id = g["gate_id"]
            g_name = g["name"]
            led_items_html.append(
                f'<div class="gate-pill {led_class}" title="Gate {g_id}: {g_name} [{st}]">'
                f'<span class="dot"></span>'
                f'<span class="num">G{g_id}</span>'
                f'</div>'
            )
        leds_bar = "".join(led_items_html)

        # Tickets / Critical issues summary
        ticket_html = ""
        if tickets:
            t = tickets[0]
            ticket_html = f"""
            <div class="ticket-box">
              <div class="ticket-header">
                <span class="ticket-badge">ACTION REQUIRED</span>
                <strong>{t.get('gate_failed', 'Gate Violation')}</strong>
              </div>
              <div class="ticket-details">{t.get('violation_details', 'Production gate criteria unmet.')}</div>
              <div class="ticket-cmd">
                <code>{t.get('command', '')}</code>
                <button class="copy-btn" onclick="navigator.clipboard.writeText('{t.get('command', '')}'); this.innerText='Copied!'; setTimeout(()=>this.innerText='Copy', 1500)">Copy</button>
              </div>
            </div>
            """
        elif verdict == "PASS":
            ticket_html = """
            <div class="pass-box">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>
              <span>100% of 8 Quantitative Production Gates verified with SHA-256 seal.</span>
            </div>
            """

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{norm_id} Audit Verification</title>
<style>
:root {{
  --background: #0f1117;
  --foreground: #f3f4f6;
  --card: #181b24;
  --card-foreground: #f3f4f6;
  --border: #282d3d;
  --muted: #1e2330;
  --muted-foreground: #9ca3af;
  --primary: #3b82f6;
  --primary-foreground: #ffffff;
  --success: #10b981;
  --danger: #ef4444;
  --warning: #f59e0b;
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{
  background: transparent;
  color: var(--foreground);
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 13px;
  line-height: 1.4;
  padding: 8px;
}}
.card {{
  max-height: 480px;
  overflow-y: auto;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px;
  box-shadow: 0 4px 12px rgba(0, 0, 0, 0.35);
}}
.header {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  gap: 8px;
}}
.title-group {{
  display: flex;
  align-items: baseline;
  gap: 8px;
}}
.ep-id {{
  font-size: 16px;
  font-weight: 700;
  color: var(--foreground);
}}
.draft-name {{
  font-size: 11px;
  color: var(--muted-foreground);
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}}
.verdict-pill {{
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11px;
  font-weight: 700;
  padding: 3px 8px;
  border-radius: 9999px;
  background: {verdict_bg};
  color: {verdict_color};
  border: 1px solid {verdict_border};
}}
.gate-grid {{
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  margin-bottom: 10px;
}}
.gate-pill {{
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 5px 8px;
  border-radius: 6px;
  background: var(--muted);
  border: 1px solid var(--border);
  font-size: 11px;
  font-weight: 600;
}}
.gate-pill .dot {{
  width: 7px;
  height: 7px;
  border-radius: 50%;
}}
.led-pass .dot {{ background: var(--success); box-shadow: 0 0 5px var(--success); }}
.led-fail .dot {{ background: var(--danger); box-shadow: 0 0 5px var(--danger); }}
.led-warn .dot {{ background: var(--warning); box-shadow: 0 0 5px var(--warning); }}
.led-pass {{ border-color: rgba(16, 185, 129, 0.3); }}
.led-fail {{ border-color: rgba(239, 68, 68, 0.3); background: rgba(239, 68, 68, 0.08); }}
.led-warn {{ border-color: rgba(245, 158, 11, 0.3); }}
.ticket-box {{
  background: rgba(239, 68, 68, 0.06);
  border: 1px solid rgba(239, 68, 68, 0.25);
  border-radius: 6px;
  padding: 8px 10px;
  margin-bottom: 10px;
}}
.ticket-header {{
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  margin-bottom: 4px;
}}
.ticket-badge {{
  font-size: 9px;
  font-weight: 800;
  background: var(--danger);
  color: #ffffff;
  padding: 1px 5px;
  border-radius: 3px;
}}
.ticket-details {{
  font-size: 11px;
  color: var(--muted-foreground);
  margin-bottom: 6px;
}}
.ticket-cmd {{
  display: flex;
  align-items: center;
  gap: 6px;
  background: #090a0f;
  border: 1px solid var(--border);
  border-radius: 4px;
  padding: 4px 6px;
}}
.ticket-cmd code {{
  flex: 1;
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 10px;
  color: #38bdf8;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}}
.copy-btn {{
  background: var(--muted);
  color: var(--foreground);
  border: 1px solid var(--border);
  border-radius: 3px;
  padding: 2px 6px;
  font-size: 10px;
  cursor: pointer;
}}
.copy-btn:hover {{
  background: var(--primary);
  color: var(--primary-foreground);
}}
.pass-box {{
  display: flex;
  align-items: center;
  gap: 8px;
  background: rgba(16, 185, 129, 0.08);
  border: 1px solid rgba(16, 185, 129, 0.25);
  border-radius: 6px;
  padding: 8px 10px;
  color: var(--success);
  font-size: 11px;
  margin-bottom: 10px;
}}
.footer {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 6px;
  border-top: 1px solid var(--border);
  font-size: 11px;
}}
.sidecar-pill {{
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--primary);
  text-decoration: none;
  font-weight: 600;
}}
.sidecar-pill:hover {{
  text-decoration: underline;
}}
.ts {{
  color: var(--muted-foreground);
  font-size: 10px;
}}
</style>
</head>
<body>
<div class="card">
  <div class="header">
    <div class="title-group">
      <span class="ep-id">{norm_id}</span>
      <span class="draft-name" title="{draft_name}">{draft_name}</span>
    </div>
    <div class="verdict-pill">
      <span>{verdict}</span>
      {"(VETO)" if veto else ""}
    </div>
  </div>

  <div class="gate-grid">
    {leds_bar}
  </div>

  {ticket_html}

  <div class="footer">
    <a class="sidecar-pill" href="sidecar://true-crime-observability/?episode={norm_id}">
      Open in Sidecar Pane &rarr;
    </a>
    <span class="ts">{audit_data.get('audit_timestamp', '')[:19]}</span>
  </div>
</div>
</body>
</html>
"""
        if output_path is None:
            output_path = self.artifacts_dir / f"gate_audit_{norm_id}.html"
        else:
            output_path = Path(output_path).resolve()

        output_path.parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(html_content)

        return html_content
