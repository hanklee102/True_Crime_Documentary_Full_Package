"""
core/services/forensic_evidence_grounder.py
===========================================
Deliverable 2: GroundingDINO + SAM Forensic Evidence Auto-Focus & Callout Grounder.

Features:
- Pure-PyTorch HuggingFace CUDA `IDEA-Research/grounding-dino-tiny` (`AutoModelForZeroShotObjectDetection`)
  paired with `facebook/sam2.1-hiera-tiny` (`Sam2Model`, with `SamModel` fallback) on NVIDIA GeForce RTX 2060
  (`torch.set_num_threads(2)`, `cv2.setNumThreads(2)`).
- Grounds all `Tầng 3` (`trackIndex == 3`) still images in `<ep>.json`:
  * Portraits in `nan_nhan/` and `hung_thu/`: enforces `YuNet` human face priority (`isPortrait: True`)
    and `0` callout boxes over human faces (`evidenceCallout = None`).
  * Forensic exhibits, documents, vehicles, bridges, and crime-scene stills (`chung_cu_phap_y/`,
    `boi_canh/`, `nhan_chung_dieu_tra/`): extracts target noun phrases from the overlapping Whisper
    transcript window + filename/dossier hints + OpenCLIP pixel-level forensic concept pre-screening,
    runs GroundingDINO + SAM mask refinement (`confidence >= 0.28`), and computes Gate-5-compliant
    `focalOrigin`, `panXStart/End`, `panYStart/End`, `zoomStart/End`.
  * Emits structured `evidenceCallout: { cx, cy, w, h, label, confidence }` (`0..1` normalized) for the
    top `6–12` high-confidence (`confidence >= 0.34`), face-free physical evidence exhibits across the episode.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import cv2
import numpy as np
from PIL import Image
import torch
import transformers

from core.services.openclip_visual_matcher import (
    PKG_ROOT,
    OpenCLIPVisualMatcher,
    resolve_timeline_src_to_disk,
)

# Enforce workspace CPU thread caps & quiet benign HF checkpoint warnings
torch.set_num_threads(2)
cv2.setNumThreads(2)
transformers.logging.set_verbosity_error()

FORENSIC_VISUAL_CONCEPT_BANK: Tuple[Tuple[str, str], ...] = (
    ("black plastic garbage bag", "plastic bag"),
    ("police crime scene van badge crest", "police badge"),
    ("laboratory pipette dropper and foil dish", "pipette dropper"),
    ("bloodstain spatter on floor or wall", "bloodstain"),
    ("sweater garment sleeve or collar", "sweater garment"),
    ("leather work glove evidence", "leather glove"),
    ("metal hammer hand tool", "hammer"),
    ("forged bank check or financial document", "financial document"),
    ("commercial storefront building sign", "storefront sign"),
    ("parked SUV car or pickup truck", "vehicle"),
    ("snowy bridge over frozen river ice", "river bridge"),
    ("yellow crime scene tape or evidence marker", "evidence marker"),
    ("laboratory microscope optical lens", "microscope"),
    ("laboratory fume hood cabinet with evidence", "evidence bag"),
    ("chemical reagent bottle or test tube", "reagent bottle"),
    ("cotton swab DNA sample collection", "dna swab"),
    ("wooden award plaque or certificate", "plaque"),
    ("woman purse handbag identification card", "purse"),
    ("office doorway entrance glass door", "office door"),
    ("office desk computer monitor telephone", "office desk"),
    ("filing cabinet and paper ledger folders", "ledger files"),
    ("boot footprint or tire tread impression", "impression"),
)

BANNED_HUMAN_LABELS: frozenset[str] = frozenset(
    {
        "person",
        "man",
        "woman",
        "people",
        "human",
        "face",
        "head",
        "boy",
        "girl",
        "scientist",
        "officer",
        "detective",
        "police officer",
        "worker",
        "employee",
        "partner",
        "suspect",
        "victim",
        "witness",
        "hand",
        "hands",
    }
)

ABSTRACT_STOP_NOUNS: frozenset[str] = frozenset(
    {
        "time",
        "day",
        "morning",
        "night",
        "year",
        "years",
        "work",
        "life",
        "way",
        "fact",
        "thing",
        "things",
        "lot",
        "bit",
        "point",
        "option",
        "murder",
        "robbery",
        "cover-up",
        "alibi",
        "motive",
        "stress",
        "breakdown",
        "thought",
        "pair",
        "business",
        "company",
        "money",
        "pocket",
        "salary",
        "fruits",
        "labor",
        "attention",
        "area",
        "areas",
        "source",
        "return",
        "month",
        "minimum",
        "minutes",
        "altercations",
        "injuries",
        "blows",
        "clues",
        "evidence",
        "scene",
        "items",
        "belongings",
        "products",
        "maintenance",
        "crew",
        "employees",
        "employee",
        "partner",
        "partners",
        "owner",
        "police",
        "investigators",
        "scientists",
        "prosecutors",
        "paramedics",
        "clients",
        "suspects",
    }
)

EXHIBIT_BADGE_MAP: Tuple[Tuple[str, str], ...] = (
    ("bag", "EVIDENCE EXHIBIT · RECOVERY BAG"),
    ("badge", "CRIME SCENE UNIT · LOVES PARK PD"),
    ("pipette", "SEROLOGY LAB · DNA EXTRACTION"),
    ("dropper", "SEROLOGY LAB · DNA EXTRACTION"),
    ("dish", "TRACE LAB · SAMPLE ANALYSIS"),
    ("reagent", "CRIME LAB · REAGENT TESTING"),
    ("bottle", "CRIME LAB · REAGENT SPECIMEN"),
    ("swab", "TRACE DNA · EPITHELIAL SWAB"),
    ("blood", "BLOODSTAIN PATTERN · SCENE EVIDENCE"),
    ("sweater", "KEY EXHIBIT · STAINED GARMENT"),
    ("garment", "KEY EXHIBIT · STAINED GARMENT"),
    ("collar", "TRACE DNA · COLLAR SWAB ZONE"),
    ("sleeve", "SPATTER EXHIBIT · RIGHT SLEEVE"),
    ("glove", "TRACE EXHIBIT · LEATHER GLOVES"),
    ("hammer", "WEAPON EXHIBIT · BLUNT INSTRUMENT"),
    ("check", "QUESTIONED DOC · FORGED CHECK"),
    ("document", "FINANCIAL RECORD · LEDGER EXHIBIT"),
    ("ledger", "FINANCIAL RECORD · LEDGER EXHIBIT"),
    ("plaque", "PERSONAL EFFECT · RECOVERED PLAQUE"),
    ("purse", "PERSONAL EFFECT · VICTIM PURSE"),
    ("bridge", "RECOVERY SITE · ROCK RIVER BRIDGE"),
    ("sign", "CRIME SCENE · ZULLO SHOWROOM"),
    ("door", "POINT OF ATTACK · OFFICE ENTRY"),
    ("vehicle", "VEHICLE EXHIBIT · SCENE TRANSPORT"),
    ("car", "VEHICLE EXHIBIT · SUSPECT TRANSPORT"),
    ("truck", "VEHICLE EXHIBIT · SCENE TRANSPORT"),
    ("van", "CRIME SCENE UNIT · MOBILE LAB"),
    ("marker", "EVIDENCE MARKER · CRIME SCENE"),
    ("microscope", "FORENSIC LAB · MICROSCOPY"),
    ("desk", "CRIME SCENE · OFFICE WORKSTATION"),
)


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def _box_iou_xyxy(a: Sequence[float], b: Sequence[float]) -> float:
    ix0 = max(float(a[0]), float(b[0]))
    iy0 = max(float(a[1]), float(b[1]))
    ix1 = min(float(a[2]), float(b[2]))
    iy1 = min(float(a[3]), float(b[3]))
    iw = max(0.0, ix1 - ix0)
    ih = max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(1e-9, (float(a[2]) - float(a[0])) * (float(a[3]) - float(a[1])))
    area_b = max(1e-9, (float(b[2]) - float(b[0])) * (float(b[3]) - float(b[1])))
    return inter / (area_a + area_b - inter + 1e-9)


def _format_callout_badge(raw_label: str, subfolder: str) -> str:
    low = str(raw_label or "").lower().strip()
    for key, badge in EXHIBIT_BADGE_MAP:
        if key in low:
            return badge
    clean = re.sub(r"[^a-zA-Z0-9\s\-]", "", raw_label).strip().upper()
    if not clean:
        clean = "PHYSICAL CLUE"
    prefix = "FORENSIC EXHIBIT" if subfolder == "chung_cu_phap_y" else "SCENE EVIDENCE"
    return f"{prefix} · {clean[:26]}"


class YuNetPortraitFaceDetector:
    """
    Wraps OpenCV `FaceDetectorYN` (`face_detection_yunet_2023mar.onnx`) + Haar Cascade fallback
    to detect human faces (`[x0, y0, x1, y1]` in pixel coords) so portraits maintain face-locked
    framing and `0` forensic callout boxes ever overlap a human face.
    """

    def __init__(self, pkg_root: Path = PKG_ROOT) -> None:
        self._yunet = None
        self._frontal = None
        self._profile = None

        candidates = (
            pkg_root / "assets" / "models" / "face_detection_yunet_2023mar.onnx",
            pkg_root / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx",
            pkg_root / "models" / "face_detection_yunet_2023mar.onnx",
        )
        for cand in candidates:
            if cand.is_file() and hasattr(cv2, "FaceDetectorYN"):
                try:
                    self._yunet = cv2.FaceDetectorYN.create(str(cand), "", (640, 360), 0.52, 0.3, 5000)
                    break
                except Exception:
                    self._yunet = None

        try:
            if hasattr(cv2, "CascadeClassifier"):
                f_xml = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
                if os.path.isfile(f_xml):
                    self._frontal = cv2.CascadeClassifier(f_xml)
                p_xml = os.path.join(cv2.data.haarcascades, "haarcascade_profileface.xml")
                if os.path.isfile(p_xml):
                    self._profile = cv2.CascadeClassifier(p_xml)
        except Exception:
            pass

    def detect_faces_xyxy(self, pil_img: Image.Image) -> List[Dict[str, float]]:
        rgb = np.asarray(pil_img.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        h, w = bgr.shape[:2]
        scale = 1.0
        if max(w, h) > 960:
            scale = 960.0 / float(max(w, h))
            small = cv2.resize(bgr, (int(round(w * scale)), int(round(h * scale))), interpolation=cv2.INTER_AREA)
        else:
            small = bgr
        sh, sw = small.shape[:2]

        out: List[Dict[str, float]] = []
        if self._yunet is not None:
            try:
                self._yunet.setInputSize((sw, sh))
                _, faces = self._yunet.detect(small)
                if faces is not None:
                    for row in faces:
                        fx, fy, fw, fh, score = (
                            float(row[0]) / scale,
                            float(row[1]) / scale,
                            float(row[2]) / scale,
                            float(row[3]) / scale,
                            float(row[-1]),
                        )
                        if fw >= 28.0 and fh >= 28.0:
                            out.append(
                                {
                                    "x0": _clamp(fx, 0.0, float(w)),
                                    "y0": _clamp(fy, 0.0, float(h)),
                                    "x1": _clamp(fx + fw, 0.0, float(w)),
                                    "y1": _clamp(fy + fh, 0.0, float(h)),
                                    "score": round(score, 4),
                                    "area_ratio": round((fw * fh) / max(1.0, float(w * h)), 5),
                                }
                            )
            except Exception:
                pass

        if not out and self._frontal is not None:
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
            for fx, fy, fw, fh in self._frontal.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=(36, 36)
            ):
                rx, ry, rw, rh = float(fx) / scale, float(fy) / scale, float(fw) / scale, float(fh) / scale
                out.append(
                    {
                        "x0": _clamp(rx, 0.0, float(w)),
                        "y0": _clamp(ry, 0.0, float(h)),
                        "x1": _clamp(rx + rw, 0.0, float(w)),
                        "y1": _clamp(ry + rh, 0.0, float(h)),
                        "score": 0.65,
                        "area_ratio": round((rw * rh) / max(1.0, float(w * h)), 5),
                    }
                )

        out.sort(key=lambda d: d["area_ratio"], reverse=True)
        return out


class ForensicEvidenceGrounder:
    """
    GPU-accelerated GroundingDINO + SAM2 Forensic Evidence Auto-Focus & Callout Grounder.
    """

    def __init__(
        self,
        dino_model_id: str = "IDEA-Research/grounding-dino-tiny",
        sam_model_id: str = "facebook/sam2.1-hiera-tiny",
        pkg_root: Path | str = PKG_ROOT,
        device: Optional[str] = None,
        require_cuda: bool = True,
        openclip_matcher: Optional[OpenCLIPVisualMatcher] = None,
    ) -> None:
        torch.set_num_threads(2)
        cv2.setNumThreads(2)

        if device is None:
            if require_cuda and not torch.cuda.is_available():
                raise RuntimeError(
                    "CUDA is required for ForensicEvidenceGrounder (AGENTS.md Rule #7/#9), "
                    "but torch.cuda.is_available() is False!"
                )
            device = "cuda" if torch.cuda.is_available() else "cpu"
        elif device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError("Requested CUDA device for ForensicEvidenceGrounder, but CUDA is unavailable!")

        self.device = device
        self.dino_model_id = dino_model_id
        self.sam_model_id = sam_model_id
        self.pkg_root = Path(pkg_root).resolve()

        self._dino_proc = None
        self._dino_model = None
        self._sam_proc = None
        self._sam_model = None
        self._sam_is_v2 = "sam2" in sam_model_id.lower()
        self._spacy_nlp = None
        self._spacy_checked = False
        self._face_detector = YuNetPortraitFaceDetector(pkg_root=self.pkg_root)
        self._openclip = openclip_matcher
        self._concept_embs: Optional[np.ndarray] = None

    def _ensure_models(self) -> None:
        if self._dino_model is None:
            from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor

            self._dino_proc = AutoProcessor.from_pretrained(self.dino_model_id)
            self._dino_model = (
                AutoModelForZeroShotObjectDetection.from_pretrained(self.dino_model_id)
                .to(self.device)
                .eval()
            )

        if self._sam_model is None:
            if self._sam_is_v2 and hasattr(transformers, "Sam2Model"):
                from transformers import Sam2Model, Sam2Processor

                self._sam_proc = Sam2Processor.from_pretrained(self.sam_model_id)
                self._sam_model = Sam2Model.from_pretrained(self.sam_model_id).to(self.device).eval()
            else:
                from transformers import SamModel, SamProcessor

                fallback_id = (
                    "facebook/sam-vit-base" if self._sam_is_v2 else self.sam_model_id
                )
                self._sam_is_v2 = False
                self._sam_proc = SamProcessor.from_pretrained(fallback_id)
                self._sam_model = SamModel.from_pretrained(fallback_id).to(self.device).eval()

    def _get_spacy(self):
        if self._spacy_checked:
            return self._spacy_nlp
        self._spacy_checked = True
        try:
            import spacy

            self._spacy_nlp = spacy.load("en_core_web_sm")
        except Exception:
            self._spacy_nlp = None
        return self._spacy_nlp

    def _get_openclip(self) -> OpenCLIPVisualMatcher:
        if self._openclip is None:
            self._openclip = OpenCLIPVisualMatcher(
                pkg_root=self.pkg_root,
                device=self.device,
                require_cuda=self.device.startswith("cuda"),
            )
        return self._openclip

    def extract_candidate_labels(
        self,
        pil_img: Image.Image,
        transcript_text: str,
        filename: str = "",
        subfolder: str = "",
        dossier: Optional[Dict[str, Any]] = None,
    ) -> List[str]:
        """
        Extracts concise, physical-object candidate phrases for GroundingDINO combining:
        1. `spaCy` noun phrases from the overlapping Whisper transcript window (filtered of person/abstract nouns)
        2. Filename & subfolder hints
        3. Top-4 OpenCLIP pixel-verified forensic visual concepts present in the image itself.
        """
        phrases: List[str] = []
        seen: set[str] = set()

        def _add_phrase(raw: str) -> None:
            p = re.sub(r"[^a-z0-9\s\-]", " ", str(raw or "").lower())
            p = re.sub(r"^(the|a|an|this|that|these|those|some|her|his|their|our|my|its)\s+", "", p.strip())
            p = re.sub(r"\s+", " ", p).strip()
            if not p or len(p) < 3 or len(p) > 34:
                return
            words = p.split()
            if len(words) > 4:
                p = " ".join(words[-3:])
                words = p.split()
            if p in BANNED_HUMAN_LABELS or any(w in BANNED_HUMAN_LABELS for w in words):
                return
            if all(w in ABSTRACT_STOP_NOUNS for w in words):
                return
            if words[-1] in ABSTRACT_STOP_NOUNS:
                return
            if p not in seen:
                seen.add(p)
                phrases.append(p)

        nlp = self._get_spacy()
        if nlp is not None and transcript_text:
            doc = nlp(transcript_text)
            ent_texts = {ent.text.lower() for ent in doc.ents if ent.label_ in ("PERSON", "GPE", "DATE", "TIME", "CARDINAL", "MONEY")}
            for chunk in doc.noun_chunks:
                if chunk.root.pos_ == "PRON":
                    continue
                if chunk.text.lower() in ent_texts:
                    continue
                _add_phrase(chunk.text)

        # Filename keyword hints
        fn_tokens = re.sub(r"[^a-z0-9]+", " ", filename.lower()).split()
        for kw in ("check", "glove", "sweater", "hammer", "bag", "bridge", "car", "truck", "van", "blood", "door", "sign", "plaque", "purse"):
            if kw in fn_tokens:
                _add_phrase(kw)

        # OpenCLIP pixel-level forensic concept pre-screening (top 4 concepts actually visible in the image)
        try:
            matcher = self._get_openclip()
            if self._concept_embs is None:
                self._concept_embs = matcher.encode_texts([c[0] for c in FORENSIC_VISUAL_CONCEPT_BANK])
            im_emb = matcher.encode_pil_images([pil_img])[0]  # (D,)
            sims = im_emb @ self._concept_embs.T
            top_indices = np.argsort(-sims)[:4]
            for idx_c in top_indices:
                if float(sims[int(idx_c)]) >= 0.165:
                    _add_phrase(FORENSIC_VISUAL_CONCEPT_BANK[int(idx_c)][1])
        except Exception:
            pass

        # Subfolder domain defaults so GroundingDINO always has concrete physical anchors
        if subfolder == "chung_cu_phap_y":
            for fallback in ("evidence bag", "document", "garment", "laboratory bottle"):
                _add_phrase(fallback)
        elif subfolder == "boi_canh":
            for fallback in ("storefront sign", "vehicle", "office door", "river bridge"):
                _add_phrase(fallback)
        else:
            for fallback in ("document", "vehicle", "building sign"):
                _add_phrase(fallback)

        return phrases[:12]

    def _verify_crop_badge_with_openclip(
        self,
        pil_img: Image.Image,
        crop_xyxy: Tuple[float, float, float, float],
        raw_label: str,
        subfolder: str,
    ) -> Dict[str, Any]:
        """
        Verifies the exact pixels inside a candidate callout box with OpenCLIP so:
        1. Purple/blue surgical nitrile technician hands (`veto_technician_hand = True`) are skipped in favor
           of true physical crime-scene / forensic exhibits.
        2. Multi-token GroundingDINO prompt collisions are resolved to the exact visual object inside the crop.
        """
        crop_concepts: Tuple[Tuple[str, str, str], ...] = (
            ("crimson red blood droplet stain on wood floor", "bloodstain droplet", "BLOODSTAIN PATTERN · SCENE EVIDENCE"),
            ("printed paper insurance certificate or bank check document", "financial document", "FINANCIAL RECORD · LEDGER EXHIBIT"),
            ("magnifying glass over black and white fingerprint ridge lines", "fingerprint comparison", "LATENT PRINT · RIDGE COMPARISON"),
            ("tan or brown sweater garment collar and zipper tag", "garment collar", "TRACE DNA · COLLAR SWAB ZONE"),
            ("commercial storefront sign on building exterior", "storefront sign", "CRIME SCENE · ZULLO SHOWROOM"),
            ("glass office entrance door", "office door", "POINT OF ATTACK · OFFICE ENTRY"),
            ("brass or wooden wall plaque sign indoors", "wall plaque", "CASE RECORD · MUNICIPAL PLAQUE"),
            ("SUV car or truck vehicle outdoors", "suspect vehicle", "VEHICLE EXHIBIT · SUSPECT TRANSPORT"),
            ("police crime scene van shield badge", "police badge", "CRIME SCENE UNIT · LOVES PARK PD"),
            ("laboratory pipette dropper over aluminum foil dish", "pipette dropper", "SEROLOGY LAB · DNA EXTRACTION"),
            ("black plastic trash garbage bag", "plastic evidence bag", "EVIDENCE EXHIBIT · RECOVERY BAG"),
            ("dark brown or black leather work glove", "leather glove", "TRACE EXHIBIT · LEATHER GLOVES"),
            ("purple or blue disposable nitrile rubber surgical lab glove on hand", "nitrile technician glove", "VETO_NITRILE_HAND"),
        )
        try:
            w, h = pil_img.size
            x0 = int(_clamp(crop_xyxy[0] - 0.03 * w, 0.0, float(w - 2)))
            y0 = int(_clamp(crop_xyxy[1] - 0.03 * h, 0.0, float(h - 2)))
            x1 = int(_clamp(crop_xyxy[2] + 0.03 * w, float(x0 + 2), float(w)))
            y1 = int(_clamp(crop_xyxy[3] + 0.03 * h, float(y0 + 2), float(h)))
            crop_im = pil_img.crop((x0, y0, x1, y1))
            matcher = self._get_openclip()
            c_embs = matcher.encode_texts([c[0] for c in crop_concepts])
            im_emb = matcher.encode_pil_images([crop_im])[0]
            crop_im.close()
            sims = im_emb @ c_embs.T
            best_i = int(np.argmax(sims))
            best_sim = float(sims[best_i])
            _, refined_lbl, badge_str = crop_concepts[best_i]
            if badge_str == "VETO_NITRILE_HAND" and best_sim >= 0.21:
                return {"veto_technician_hand": True}
            if best_sim >= 0.215:
                return {
                    "veto_technician_hand": False,
                    "refined_label": refined_lbl,
                    "badge": badge_str,
                }
        except Exception:
            pass
        return {
            "veto_technician_hand": False,
            "refined_label": raw_label,
            "badge": _format_callout_badge(raw_label, subfolder),
        }

    def _refine_box_with_sam(
        self,
        pil_img: Image.Image,
        box_xyxy: Sequence[float],
    ) -> Dict[str, Any]:
        """
        Runs SAM2 / SAM on `box_xyxy = [x0, y0, x1, y1]` to extract pixel-accurate mask centroid
        and tight mask bounding box.
        """
        self._ensure_models()
        assert self._sam_proc is not None and self._sam_model is not None

        w, h = pil_img.size
        b_list = [[float(box_xyxy[0]), float(box_xyxy[1]), float(box_xyxy[2]), float(box_xyxy[3])]]
        inputs = self._sam_proc(images=pil_img, input_boxes=[b_list], return_tensors="pt").to(self.device)

        use_amp = self.device.startswith("cuda")
        with torch.no_grad():
            if use_amp:
                with torch.amp.autocast("cuda", dtype=torch.float16):
                    outputs = self._sam_model(**inputs, multimask_output=False)
            else:
                outputs = self._sam_model(**inputs, multimask_output=False)

        if self._sam_is_v2:
            masks_t = self._sam_proc.post_process_masks(outputs.pred_masks.cpu(), inputs["original_sizes"])[0]
        else:
            masks_t = self._sam_proc.image_processor.post_process_masks(
                outputs.pred_masks.cpu(),
                inputs["original_sizes"].cpu(),
                inputs["reshaped_input_sizes"].cpu(),
            )[0]

        mask_np = masks_t.squeeze().numpy() > 0
        iou_score = float(outputs.iou_scores.squeeze().float().cpu().item())

        ys, xs = np.nonzero(mask_np)
        if xs.size < 32:
            cx = 0.5 * (float(box_xyxy[0]) + float(box_xyxy[2])) / float(w)
            cy = 0.5 * (float(box_xyxy[1]) + float(box_xyxy[3])) / float(h)
            bw = (float(box_xyxy[2]) - float(box_xyxy[0])) / float(w)
            bh = (float(box_xyxy[3]) - float(box_xyxy[1])) / float(h)
            return {
                "cx": _clamp(cx, 0.05, 0.95),
                "cy": _clamp(cy, 0.05, 0.95),
                "w": _clamp(bw, 0.06, 0.75),
                "h": _clamp(bh, 0.06, 0.75),
                "sam_iou": round(iou_score, 4),
                "mask_pixel_ratio": 0.0,
            }

        # Robust 2nd..98th percentile tight mask bounding box + true pixel mask centroid
        mx0 = float(np.percentile(xs, 2))
        mx1 = float(np.percentile(xs, 98))
        my0 = float(np.percentile(ys, 2))
        my1 = float(np.percentile(ys, 98))
        mask_cx = float(np.mean(xs)) / float(w)
        mask_cy = float(np.mean(ys)) / float(h)

        # Blend tight mask box with GroundingDINO box when SAM IoU is moderate
        alpha = 0.75 if iou_score >= 0.65 else 0.45
        rx0 = alpha * mx0 + (1.0 - alpha) * float(box_xyxy[0])
        ry0 = alpha * my0 + (1.0 - alpha) * float(box_xyxy[1])
        rx1 = alpha * mx1 + (1.0 - alpha) * float(box_xyxy[2])
        ry1 = alpha * my1 + (1.0 - alpha) * float(box_xyxy[3])

        cx_norm = 0.5 * (rx0 + rx1) / float(w)
        cy_norm = 0.5 * (ry0 + ry1) / float(h)
        # Anchor focal point strongly on the SAM mask mass center
        focal_cx = 0.65 * mask_cx + 0.35 * cx_norm
        focal_cy = 0.65 * mask_cy + 0.35 * cy_norm

        w_norm = (rx1 - rx0) / float(w)
        h_norm = (ry1 - ry0) / float(h)

        return {
            "cx": round(_clamp(cx_norm, 0.06, 0.94), 4),
            "cy": round(_clamp(cy_norm, 0.06, 0.94), 4),
            "focal_cx": round(_clamp(focal_cx, 0.12, 0.88), 4),
            "focal_cy": round(_clamp(focal_cy, 0.12, 0.88), 4),
            "w": round(_clamp(w_norm, 0.08, 0.68), 4),
            "h": round(_clamp(h_norm, 0.08, 0.68), 4),
            "sam_iou": round(iou_score, 4),
            "mask_pixel_ratio": round(float(xs.size) / max(1.0, float(w * h)), 5),
        }

    @staticmethod
    def compute_camera_motion_params(
        focal_cx: float,
        focal_cy: float,
        duration_sec: float,
        ken_burns_dir: str,
        *,
        is_portrait: bool = False,
        is_document: bool = False,
    ) -> Dict[str, Any]:
        """
        Computes Gate-5-compliant (`delta_scale >= 0.058`, `1.40 <= speed_pct <= 2.38%/s`)
        and Remotion `OverlayClipItem`-safe (`|panX| <= (scale - 1) * 900`, `|panY| <= (scale - 1) * 500`)
        camera framing parameters targeting `(focal_cx, focal_cy)`.
        """
        kb = ken_burns_dir if ken_burns_dir in ("zoom-in", "zoom-out") else "zoom-in"
        dur = max(2.4, float(duration_sec))

        if is_portrait:
            ox = _clamp(focal_cx * 100.0, 32.0, 68.0)
            oy = _clamp(focal_cy * 100.0, 22.0, 38.0)
            focal_origin = f"{ox:.1f}% {oy:.1f}%"
            target_rate = 0.0195
        else:
            ox = _clamp(focal_cx * 100.0, 18.0, 82.0)
            oy = _clamp(focal_cy * 100.0, 18.0, 82.0)
            focal_origin = f"{ox:.1f}% {oy:.1f}%"
            target_rate = 0.0165 if is_document else 0.0195

        # Guarantee Gate 5 bounds: delta_scale >= 0.0585 and 1.40% <= speed_pct <= 2.40%
        raw_delta = dur * target_rate
        min_delta = max(0.0585, dur * 0.0142)
        max_delta = min(0.135, dur * 0.0238)
        if min_delta > max_delta:
            max_delta = min_delta + 0.002
        delta_scale = round(_clamp(raw_delta, min_delta, max_delta), 4)

        if is_portrait:
            peak_pan_x = round(_clamp((0.5 - focal_cx) * 30.0, -10.0, 10.0), 2)
            peak_pan_y = round(_clamp((0.32 - focal_cy) * 20.0, -8.0, 8.0), 2)
        else:
            max_safe_x = min(32.0 if not is_document else 18.0, delta_scale * 720.0)
            max_safe_y = min(18.0 if not is_document else 12.0, delta_scale * 400.0)
            peak_pan_x = round(_clamp((0.5 - focal_cx) * 80.0, -max_safe_x, max_safe_x), 2)
            peak_pan_y = round(_clamp((0.5 - focal_cy) * 48.0, -max_safe_y, max_safe_y), 2)

        if kb == "zoom-in":
            zoom_start = 1.0
            zoom_end = round(1.0 + delta_scale, 4)
            pan_x_start, pan_x_end = 0.0, peak_pan_x
            pan_y_start, pan_y_end = 0.0, peak_pan_y
        else:
            zoom_start = round(1.0 + delta_scale, 4)
            zoom_end = 1.0
            pan_x_start, pan_x_end = peak_pan_x, 0.0
            pan_y_start, pan_y_end = peak_pan_y, 0.0

        return {
            "kenBurns": kb,
            "focalOrigin": focal_origin,
            "zoomStart": zoom_start,
            "zoomEnd": zoom_end,
            "panXStart": pan_x_start,
            "panXEnd": pan_x_end,
            "panYStart": pan_y_start,
            "panYEnd": pan_y_end,
            "zoomSpeedPctPerSec": round((delta_scale * 100.0) / dur, 3),
        }

    def ground_single_image(
        self,
        image_path: Path | str,
        transcript_text: str = "",
        *,
        slot: int = 0,
        slot_id: str = "",
        public_src: str = "",
        start_sec: float = 0.0,
        end_sec: float = 4.0,
        ken_burns_dir: str = "zoom-in",
        dossier: Optional[Dict[str, Any]] = None,
        min_dino_confidence: float = 0.28,
    ) -> Dict[str, Any]:
        """
        Grounds a single `Tầng 3` case photograph using `YuNet` (for portraits & face protection)
        + `GroundingDINO` (`IDEA-Research/grounding-dino-tiny`) + `SAM` (`facebook/sam2.1-hiera-tiny`).
        """
        fp = Path(image_path)
        if not fp.is_file():
            raise FileNotFoundError(f"Case image not found: {fp}")

        pil_img = Image.open(fp).convert("RGB")
        w, h = pil_img.size
        src_str = public_src or fp.as_posix()
        src_low = src_str.replace("\\", "/").lower()
        subfolder = fp.parent.name.lower()
        is_portrait_folder = ("/nan_nhan/" in src_low) or ("/hung_thu/" in src_low) or subfolder in ("nan_nhan", "hung_thu")
        dur = max(0.5, float(end_sec) - float(start_sec))

        faces = self._face_detector.detect_faces_xyxy(pil_img)
        max_face_area = max((f["area_ratio"] for f in faces), default=0.0)

        # Rule 1: Portrait folders (`nan_nhan/` & `hung_thu/`) ALWAYS enforce YuNet human face priority & 0 callouts
        if is_portrait_folder:
            if faces:
                top_f = faces[0]
                fcx = 0.5 * (top_f["x0"] + top_f["x1"]) / float(w)
                fey = (top_f["y0"] + 0.36 * (top_f["y1"] - top_f["y0"])) / float(h)
            else:
                fcx, fey = 0.50, 0.28

            cam = self.compute_camera_motion_params(
                fcx, fey, dur, ken_burns_dir, is_portrait=True, is_document=False
            )
            pil_img.close()
            return {
                "slot": slot,
                "id": slot_id,
                "src": src_str,
                "subfolder": subfolder,
                "startSec": round(float(start_sec), 3),
                "endSec": round(float(end_sec), 3),
                "durationSec": round(dur, 3),
                "isPortrait": True,
                "groundingMethod": "YuNet_Human_Face_Priority",
                "detectedFacesCount": len(faces),
                "maxFaceAreaRatio": round(max_face_area, 5),
                "groundedLabel": "human_portrait_face",
                "groundingConfidence": round(float(faces[0]["score"]) if faces else 1.0, 4),
                "samIoU": None,
                "candidateLabels": [],
                **cam,
                "calloutCandidate": None,
                "evidenceCallout": None,
            }

        # Rule 2: Non-portrait case photos (`chung_cu_phap_y/`, `boi_canh/`, `nhan_chung_dieu_tra/`)
        self._ensure_models()
        assert self._dino_proc is not None and self._dino_model is not None

        cand_labels = self.extract_candidate_labels(
            pil_img=pil_img,
            transcript_text=transcript_text,
            filename=fp.name,
            subfolder=subfolder,
            dossier=dossier,
        )
        prompt_str = ". ".join(cand_labels) + "."

        inputs = self._dino_proc(images=pil_img, text=prompt_str, return_tensors="pt").to(self.device)
        with torch.no_grad():
            outputs = self._dino_model(**inputs)

        det = self._dino_proc.post_process_grounded_object_detection(
            outputs,
            inputs.input_ids,
            threshold=0.18,
            text_threshold=0.16,
            target_sizes=[(h, w)],
        )[0]

        raw_boxes = det["boxes"].detach().cpu().numpy()
        raw_scores = det["scores"].detach().cpu().numpy()
        raw_labels = det.get("text_labels") or det.get("labels") or []

        valid_hits: List[Dict[str, Any]] = []
        img_area = float(w * h)
        for bx, sc, lbl in zip(raw_boxes, raw_scores, raw_labels):
            lbl_str = str(lbl or "").strip().lower()
            if not lbl_str or lbl_str in BANNED_HUMAN_LABELS:
                continue
            if any(tok in BANNED_HUMAN_LABELS for tok in lbl_str.split()):
                continue

            x0, y0, x1, y1 = (
                _clamp(float(bx[0]), 0.0, float(w)),
                _clamp(float(bx[1]), 0.0, float(h)),
                _clamp(float(bx[2]), 0.0, float(w)),
                _clamp(float(bx[3]), 0.0, float(h)),
            )
            bw_px = max(0.0, x1 - x0)
            bh_px = max(0.0, y1 - y0)
            area_r = (bw_px * bh_px) / max(1.0, img_area)
            if area_r < 0.005 or area_r > 0.78:
                continue

            # Never ground onto or place a callout box over a YuNet-detected human face!
            overlaps_face = False
            for fb in faces:
                f_box = (fb["x0"], fb["y0"], fb["x1"], fb["y1"])
                if _box_iou_xyxy((x0, y0, x1, y1), f_box) > 0.04:
                    overlaps_face = True
                    break
                fcx_px = 0.5 * (fb["x0"] + fb["x1"])
                fcy_px = 0.5 * (fb["y0"] + fb["y1"])
                if x0 <= fcx_px <= x1 and y0 <= fcy_px <= y1:
                    overlaps_face = True
                    break
            if overlaps_face:
                continue

            # Prefer crisp localized objects (`0.02 .. 0.40` of frame) away from extreme borders
            area_bonus = 1.08 if 0.015 <= area_r <= 0.42 else 0.88
            cx_n = 0.5 * (x0 + x1) / float(w)
            cy_n = 0.5 * (y0 + y1) / float(h)
            margin_bonus = 1.05 if (0.10 <= cx_n <= 0.90 and 0.10 <= cy_n <= 0.90) else 0.90
            rank_score = float(sc) * area_bonus * margin_bonus

            valid_hits.append(
                {
                    "box_xyxy": [x0, y0, x1, y1],
                    "confidence": float(sc),
                    "rank_score": rank_score,
                    "label": lbl_str,
                    "area_ratio": area_r,
                }
            )

        valid_hits.sort(key=lambda d: d["rank_score"], reverse=True)

        # If a non-portrait investigative photo has a large prominent human face (`>= 3.8%` area) and no strong object hit
        has_prominent_face = max_face_area >= 0.038
        best_hit = valid_hits[0] if valid_hits else None

        if best_hit is not None and best_hit["confidence"] >= min_dino_confidence:
            sam_res = self._refine_box_with_sam(pil_img, best_hit["box_xyxy"])
            focal_cx = sam_res["focal_cx"]
            focal_cy = sam_res["focal_cy"]
            is_doc = any(k in best_hit["label"] for k in ("document", "check", "ledger", "plaque", "sign"))
            cam = self.compute_camera_motion_params(
                focal_cx, focal_cy, dur, ken_burns_dir, is_portrait=False, is_document=is_doc
            )
            method = "GroundingDINO_SAM2_MaskRefined" if self._sam_is_v2 else "GroundingDINO_SAM_MaskRefined"
            grounded_label = best_hit["label"]
            conf = round(best_hit["confidence"], 4)
            sam_iou = sam_res["sam_iou"]

            # Eligible for Netflix-style forensic reticle callout if confidence >= 0.34, zero prominent face, clean box geometry
            box_area = sam_res["w"] * sam_res["h"]
            x_left = sam_res["cx"] - 0.5 * sam_res["w"]
            x_right = sam_res["cx"] + 0.5 * sam_res["w"]
            y_top = sam_res["cy"] - 0.5 * sam_res["h"]
            y_bot = sam_res["cy"] + 0.5 * sam_res["h"]

            callout_eligible = bool(
                conf >= 0.34
                and not has_prominent_face
                and len(faces) == 0
                and 0.012 <= box_area <= 0.46
                and x_left >= 0.03
                and x_right <= 0.97
                and y_top >= 0.04
                and y_bot <= 0.95
            )
            verified_badge = _format_callout_badge(grounded_label, subfolder)
            if callout_eligible:
                crop_verify = self._verify_crop_badge_with_openclip(
                    pil_img,
                    (x_left * w, y_top * h, x_right * w, y_bot * h),
                    grounded_label,
                    subfolder,
                )
                if crop_verify.get("veto_technician_hand"):
                    callout_eligible = False
                elif crop_verify.get("badge"):
                    verified_badge = str(crop_verify["badge"])
                    grounded_label = str(crop_verify.get("refined_label") or grounded_label)

            callout_cand = (
                {
                    "cx": sam_res["cx"],
                    "cy": sam_res["cy"],
                    "w": sam_res["w"],
                    "h": sam_res["h"],
                    "label": verified_badge,
                    "confidence": conf,
                    "raw_label": grounded_label,
                    "sam_iou": sam_iou,
                    "eligible": callout_eligible,
                }
                if callout_eligible
                else None
            )
        elif has_prominent_face and faces:
            top_f = faces[0]
            fcx = 0.5 * (top_f["x0"] + top_f["x1"]) / float(w)
            fey = (top_f["y0"] + 0.38 * (top_f["y1"] - top_f["y0"])) / float(h)
            cam = self.compute_camera_motion_params(
                fcx, fey, dur, ken_burns_dir, is_portrait=True, is_document=False
            )
            method = "YuNet_Investigative_Face_Safe"
            grounded_label = "investigative_subject_face_protected"
            conf = round(float(top_f["score"]), 4)
            sam_iou = None
            callout_cand = None
        else:
            # Saliency / Sobel edge-energy centroid fallback when below 0.28 confidence
            gray = np.asarray(pil_img.convert("L"), dtype=np.float32)
            gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
            mag = np.sqrt(gx * gx + gy * gy)
            # Suppress outer 10% border artifacts
            bh_m, bw_m = int(0.10 * h), int(0.10 * w)
            roi = np.zeros_like(mag)
            roi[bh_m : h - bh_m, bw_m : w - bw_m] = mag[bh_m : h - bh_m, bw_m : w - bw_m]
            total_e = float(np.sum(roi))
            if total_e > 1e-3:
                yy, xx = np.indices(roi.shape, dtype=np.float32)
                fcx = float(np.sum(xx * roi)) / (total_e * float(w))
                fcy = float(np.sum(yy * roi)) / (total_e * float(h))
            else:
                fcx, fcy = 0.50, 0.48
            if best_hit is not None:
                bx0, by0, bx1, by1 = best_hit["box_xyxy"]
                fcx = 0.5 * fcx + 0.5 * (0.5 * (bx0 + bx1) / float(w))
                fcy = 0.5 * fcy + 0.5 * (0.5 * (by0 + by1) / float(h))
            cam = self.compute_camera_motion_params(
                fcx, fcy, dur, ken_burns_dir, is_portrait=False, is_document=(subfolder == "nhan_chung_dieu_tra")
            )
            method = "GroundingDINO_SubThreshold_EdgeCentroid"
            grounded_label = best_hit["label"] if best_hit is not None else "scene_focal_region"
            conf = round(float(best_hit["confidence"]), 4) if best_hit is not None else 0.0
            sam_iou = None
            callout_cand = None

        pil_img.close()
        return {
            "slot": slot,
            "id": slot_id,
            "src": src_str,
            "subfolder": subfolder,
            "startSec": round(float(start_sec), 3),
            "endSec": round(float(end_sec), 3),
            "durationSec": round(dur, 3),
            "isPortrait": False,
            "groundingMethod": method,
            "detectedFacesCount": len(faces),
            "maxFaceAreaRatio": round(max_face_area, 5),
            "groundedLabel": grounded_label,
            "groundingConfidence": conf,
            "samIoU": sam_iou,
            "candidateLabels": cand_labels,
            **cam,
            "calloutCandidate": callout_cand,
            "evidenceCallout": None,
        }

    def ground_episode_tang3_photos(
        self,
        episode_id: str = "S13E01",
        *,
        target_callouts_min: int = 6,
        target_callouts_max: int = 12,
        min_callout_spacing_sec: float = 24.0,
    ) -> Dict[str, Any]:
        """
        Runs GroundingDINO + SAM2 + YuNet across all `Tầng 3` (`IMAGE`) overlays in `<ep>.json`
        and selects the top `6–12` temporally spaced, high-confidence (`>= 0.34`), face-free
        physical evidence exhibits to carry `evidenceCallout: { cx, cy, w, h, label, confidence }`.
        """
        t0 = time.perf_counter()
        ep_up = episode_id.upper()
        ep_low = episode_id.lower()
        tl_path = self.pkg_root / "Remotion_Studio" / "public" / "timelines" / f"{ep_low}.json"
        tr_path = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / f"{ep_low}_whisper_transcript.json"
        dos_path = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / "case_dossier.json"

        tl = json.loads(tl_path.read_text(encoding="utf-8"))
        tr_doc = json.loads(tr_path.read_text(encoding="utf-8"))
        segments = tr_doc.get("segments", []) if isinstance(tr_doc, dict) else tr_doc
        dossier = json.loads(dos_path.read_text(encoding="utf-8")) if dos_path.is_file() else None
        text_layers = [t for t in (tl.get("textLayers") or []) if t.get("enabled", True)]

        image_overlays = [
            ov for ov in (tl.get("overlays") or []) if str(ov.get("type", "")).upper() == "IMAGE"
        ]

        results: List[Dict[str, Any]] = []
        for idx_i, ov in enumerate(image_overlays):
            s_sec = float(ov.get("startSec", 0.0))
            e_sec = float(ov.get("endSec", 0.0))
            src = str(ov.get("src", ""))
            disk_fp = resolve_timeline_src_to_disk(src, pkg_root=self.pkg_root)
            if disk_fp is None or not disk_fp.is_file():
                raise FileNotFoundError(f"Missing Tầng 3 image on disk for slot {ov.get('slot')}: {src}")

            ctx_text = " ".join(
                str(seg.get("text", "")).strip()
                for seg in segments
                if float(seg.get("end", 0.0)) > s_sec - 1.2 and float(seg.get("start", 0.0)) < e_sec + 1.2
            ).strip()

            kb_dir = str(ov.get("kenBurns") or ("zoom-in" if idx_i % 2 == 0 else "zoom-out"))
            if kb_dir not in ("zoom-in", "zoom-out"):
                kb_dir = "zoom-in" if idx_i % 2 == 0 else "zoom-out"

            g_item = self.ground_single_image(
                image_path=disk_fp,
                transcript_text=ctx_text,
                slot=int(ov.get("slot", idx_i + 1)),
                slot_id=str(ov.get("id", f"slot-{idx_i + 1:03d}")),
                public_src=src,
                start_sec=s_sec,
                end_sec=e_sec,
                ken_burns_dir=kb_dir,
                dossier=dossier,
            )
            g_item["transcriptContext"] = ctx_text

            # Check if an active `forensic-hud` textLayer overlaps this photo so callout selection avoids HUD clutter
            overlaps_hud = any(
                str(tl_item.get("stylePreset", "")) == "forensic-hud"
                and float(tl_item.get("endSec", 0.0)) > s_sec
                and float(tl_item.get("startSec", 0.0)) < e_sec
                for tl_item in text_layers
            )
            g_item["overlapsForensicHud"] = overlaps_hud
            results.append(g_item)

        # Select top 6..12 high-confidence physical evidence callouts with clean temporal spacing
        eligible_indices: List[Tuple[float, int]] = []
        for i, item in enumerate(results):
            cand = item.get("calloutCandidate")
            if not cand or item.get("isPortrait"):
                continue
            # Strongly prioritize `chung_cu_phap_y/` physical exhibits and crime-scene `boi_canh/` exhibits
            sub_weight = 1.18 if item["subfolder"] == "chung_cu_phap_y" else (1.05 if item["subfolder"] == "boi_canh" else 0.90)
            hud_weight = 0.82 if item.get("overlapsForensicHud") else 1.0
            sam_bonus = 1.05 if (cand.get("sam_iou") or 0.0) >= 0.72 else 1.0
            priority = float(cand["confidence"]) * sub_weight * hud_weight * sam_bonus
            eligible_indices.append((priority, i))

        eligible_indices.sort(key=lambda x: x[0], reverse=True)
        selected_slots: List[int] = []
        selected_times: List[float] = []
        target_cap = min(int(target_callouts_max), 10)

        for _, idx_res in eligible_indices:
            if len(selected_slots) >= target_cap:
                break
            mid_t = 0.5 * (results[idx_res]["startSec"] + results[idx_res]["endSec"])
            if any(abs(mid_t - prev_t) < min_callout_spacing_sec for prev_t in selected_times):
                continue
            selected_slots.append(idx_res)
            selected_times.append(mid_t)

        # If spacing was tight and we have < target_callouts_min but more eligible candidates exist, relax spacing to 10s
        if len(selected_slots) < target_callouts_min:
            for _, idx_res in eligible_indices:
                if len(selected_slots) >= target_callouts_min:
                    break
                if idx_res in selected_slots:
                    continue
                mid_t = 0.5 * (results[idx_res]["startSec"] + results[idx_res]["endSec"])
                if any(abs(mid_t - prev_t) < 10.0 for prev_t in selected_times):
                    continue
                selected_slots.append(idx_res)
                selected_times.append(mid_t)

        for idx_sel in selected_slots:
            cand = results[idx_sel]["calloutCandidate"]
            assert cand is not None
            results[idx_sel]["evidenceCallout"] = {
                "cx": cand["cx"],
                "cy": cand["cy"],
                "w": cand["w"],
                "h": cand["h"],
                "label": cand["label"],
                "confidence": cand["confidence"],
            }

        # Strip internal `calloutCandidate` scratch dict before persisting clean schema
        for item in results:
            item.pop("calloutCandidate", None)

        portraits_count = sum(1 for r in results if r["isPortrait"])
        dino_sam_count = sum(1 for r in results if "GroundingDINO_SAM" in r["groundingMethod"])
        callouts_count = sum(1 for r in results if r["evidenceCallout"] is not None)
        portrait_callout_violations = sum(
            1 for r in results if r["isPortrait"] and r["evidenceCallout"] is not None
        )

        return {
            "episode_id": ep_up,
            "dino_model_id": self.dino_model_id,
            "sam_model_id": self.sam_model_id,
            "total_tang3_photos": len(results),
            "portraits_yunet_locked": portraits_count,
            "dino_sam_mask_grounded_count": dino_sam_count,
            "evidence_callouts_emitted": callouts_count,
            "portrait_callout_violations": portrait_callout_violations,
            "elapsed_sec": round(time.perf_counter() - t0, 3),
            "photo_groundings": results,
        }
