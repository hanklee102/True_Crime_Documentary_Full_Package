"""
core/services/depth_parallax_grounder.py
========================================
Wave 2 V6 Deliverable: `Depth-Anything-V2-Small-hf` 2.5D Dual-Plane RGBA Depth Matte Grounder.

Generates `960x540` lossless RGBA PNG depth mattes in
`episodes/<EP>/ho_so_tai_lieu/depth_maps/<photo_stem>_depth.png` (with SHA1/size/mtime disk
caching so warm reruns after timeline repacing complete in `<0.3s`), enforcing the 3-class
optical geometry taxonomy:
1. `3d_exhibit`: `Depth-Anything-V2` + `SAM2` mask fusion, `parallaxIntensity = 0.34..0.42`,
   `enableMicroDof = True`, zero-slip `reticlePlane: "foreground" | "background"`.
2. `portrait_yunet_locked`: `YuNet` head+torso planar foreground lock (`Alpha = 255` uniformly
   across `1.25x` face core -> `0%` nose/eye warp, `0` callouts), `parallaxIntensity = 0.24`,
   `enableMicroDof = False`.
3. `flat_document_or_sign`: Auto-damped `parallaxIntensity = 0.06`, `enableMicroDof = False`
   so archival documents, bank checks, ledgers, plaques, and signs remain razor-sharp.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import cv2
import numpy as np
from PIL import Image
import torch
import transformers
from transformers import AutoImageProcessor, AutoModelForDepthEstimation

torch.set_num_threads(2)
cv2.setNumThreads(2)
transformers.logging.set_verbosity_error()

PKG_ROOT = Path(__file__).resolve().parents[2]
DEPTH_MODEL_ID = "depth-anything/Depth-Anything-V2-Small-hf"
OUT_WIDTH = 960
OUT_HEIGHT = 540

DOCUMENT_SIGN_KEYWORDS: Tuple[str, ...] = (
    "document",
    "check",
    "ledger",
    "letter",
    "plaque",
    "sign",
    "newspaper",
    "headline",
    "chart",
    "quote",
    "certificate",
    "form",
    "report",
    "electrophoresis",
    "screen",
    "policy",
    "insurance",
    "beneficiary",
    "receipt",
    "invoice",
    "bank",
    "statement",
    "autopsy",
    "toxicology",
    "warrant",
    "affidavit",
    "subpoena",
    "verdict",
    "indictment",
    "printout",
    "fax",
    "diary",
    "note",
    "record",
    "log",
)


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    span = max(1e-5, float(edge1) - float(edge0))
    t = np.clip((x - float(edge0)) / span, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _compute_file_sha1(fp: Path) -> str:
    h = hashlib.sha1()
    with fp.open("rb") as f:
        for chunk in iter(lambda: f.read(131072), b""):
            h.update(chunk)
    return h.hexdigest()


class DepthParallaxGrounder:
    """
    GPU-accelerated `Depth-Anything-V2-Small-hf` RGBA 2.5D Matte Generator with
    `SAM2` exhibit fusion, `YuNet` planar face-anti-warp lock, and `<0.3s` SHA1/mtime cache.
    """

    CACHE_SCHEMA_VERSION = "1.0.1"

    def __init__(
        self,
        model_id: str = DEPTH_MODEL_ID,
        pkg_root: Path | str = PKG_ROOT,
        device: Optional[str] = None,
        require_cuda: bool = True,
        sam_model: Any = None,
        sam_processor: Any = None,
    ) -> None:
        torch.set_num_threads(2)
        cv2.setNumThreads(2)

        if device is None:
            if require_cuda and not torch.cuda.is_available():
                raise RuntimeError(
                    "CUDA is required for DepthParallaxGrounder (AGENTS.md Rule #7/#9), "
                    "but torch.cuda.is_available() is False!"
                )
            device = "cuda" if torch.cuda.is_available() else "cpu"
        elif device.startswith("cuda") and not torch.cuda.is_available():
            raise RuntimeError("Requested CUDA device for DepthParallaxGrounder, but CUDA is unavailable!")

        self.device = device
        self.model_id = model_id
        self.pkg_root = Path(pkg_root).resolve()
        self._processor = None
        self._model = None
        self._sam_model = sam_model
        self._sam_processor = sam_processor
        self._yunet = self._init_yunet()

    def _init_yunet(self):
        for cand in (
            self.pkg_root / "assets" / "models" / "face_detection_yunet_2023mar.onnx",
            self.pkg_root / "Forensic_Files_iOS27_App" / "assets" / "models" / "face_detection_yunet_2023mar.onnx",
        ):
            if cand.is_file() and hasattr(cv2, "FaceDetectorYN"):
                try:
                    return cv2.FaceDetectorYN.create(str(cand), "", (640, 360), 0.50, 0.3, 5000)
                except Exception:
                    pass
        return None

    def _ensure_depth_model(self) -> None:
        if self._model is not None and self._processor is not None:
            return
        self._processor = AutoImageProcessor.from_pretrained(self.model_id)
        self._model = AutoModelForDepthEstimation.from_pretrained(self.model_id).to(self.device).eval()

    def _detect_primary_face_norm(self, pil_img: Image.Image) -> Optional[Tuple[float, float, float, float]]:
        """Returns `(x0, y0, x1, y1)` normalized in `[0..1]` for the primary portrait face."""
        rgb = np.asarray(pil_img.convert("RGB"))
        h, w = rgb.shape[:2]
        if w <= 0 or h <= 0:
            return None
        bgr_640 = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), (640, 360), interpolation=cv2.INTER_AREA)
        if self._yunet is not None:
            try:
                self._yunet.setInputSize((640, 360))
                _, dets = self._yunet.detect(bgr_640)
                if dets is not None and len(dets) > 0:
                    best = max(dets, key=lambda r: float(r[2] * r[3]) * float(r[-1]))
                    fx, fy, fw, fh = float(best[0]), float(best[1]), float(best[2]), float(best[3])
                    return (
                        max(0.0, fx / 640.0),
                        max(0.0, fy / 360.0),
                        min(1.0, (fx + fw) / 640.0),
                        min(1.0, (fy + fh) / 360.0),
                    )
            except Exception:
                pass
        return None

    def _predict_disparity_Batch(self, pil_images: Sequence[Image.Image]) -> List[np.ndarray]:
        """
        Runs `Depth-Anything-V2-Small-hf` on GPU (`float16` AMP) and returns normalized `[0..1]`
        edge-preserving bilateral disparity maps at `(540, 960)` (`1.0` = foreground, `0.0` = background).
        """
        if not pil_images:
            return []
        self._ensure_depth_model()
        assert self._processor is not None and self._model is not None

        results: List[np.ndarray] = []
        batch_sz = 8
        use_amp = self.device.startswith("cuda")

        for start in range(0, len(pil_images), batch_sz):
            chunk = [im.convert("RGB") for im in pil_images[start : start + batch_sz]]
            inputs = self._processor(images=chunk, return_tensors="pt")
            inputs = {k: v.to(self.device) for k, v in inputs.items()}
            with torch.inference_mode():
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        outputs = self._model(**inputs)
                else:
                    outputs = self._model(**inputs)
                pred = outputs.predicted_depth.float()  # (B, h, w)
                resized = torch.nn.functional.interpolate(
                    pred.unsqueeze(1),
                    size=(OUT_HEIGHT, OUT_WIDTH),
                    mode="bicubic",
                    align_corners=False,
                ).squeeze(1)
                arr_batch = resized.cpu().numpy().astype(np.float32)

            for raw_d in arr_batch:
                p02 = float(np.percentile(raw_d, 2.0))
                p98 = float(np.percentile(raw_d, 98.0))
                norm_d = np.clip((raw_d - p02) / max(1e-5, p98 - p02), 0.0, 1.0).astype(np.float32)
                smooth_d = cv2.bilateralFilter(norm_d, d=7, sigmaColor=0.12, sigmaSpace=7.0)
                results.append(np.clip(smooth_d, 0.0, 1.0))

        return results

    def _extract_sam2_mask_540(
        self,
        pil_img: Image.Image,
        callout_or_box_norm: Optional[Tuple[float, float, float, float]],
    ) -> Optional[np.ndarray]:
        """Refines a foreground object mask `(540, 960)` float32 `[0..1]` via SAM2 when available."""
        if callout_or_box_norm is None or self._sam_model is None or self._sam_processor is None:
            return None
        w_img, h_img = pil_img.size
        x0 = float(callout_or_box_norm[0]) * w_img
        y0 = float(callout_or_box_norm[1]) * h_img
        x1 = float(callout_or_box_norm[2]) * w_img
        y1 = float(callout_or_box_norm[3]) * h_img
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None
        try:
            sam_inputs = self._sam_processor(
                images=pil_img.convert("RGB"),
                input_boxes=[[[x0, y0, x1, y1]]],
                return_tensors="pt",
            ).to(self.device)
            use_amp = self.device.startswith("cuda")
            with torch.inference_mode():
                if use_amp:
                    with torch.amp.autocast("cuda", dtype=torch.float16):
                        sam_out = self._sam_model(**sam_inputs, multimask_output=True)
                else:
                    sam_out = self._sam_model(**sam_inputs, multimask_output=True)
            post = self._sam_processor.post_process_masks(
                sam_out.pred_masks.cpu(),
                sam_inputs["original_sizes"].cpu(),
            )
            masks_t = post[0]  # (1, M, H, W)
            scores_t = sam_out.iou_scores.detach().float().cpu()[0, 0]
            best_m = int(torch.argmax(scores_t).item())
            mask_bool = (masks_t[0, best_m].numpy() > 0).astype(np.float32)
            area_frac = float(np.mean(mask_bool))
            if 0.010 <= area_frac <= 0.72:
                return cv2.resize(mask_bool, (OUT_WIDTH, OUT_HEIGHT), interpolation=cv2.INTER_LINEAR)
        except Exception:
            pass
        return None

    @staticmethod
    def _is_paper_document_appearance(pil_img: Image.Image) -> bool:
        """Detects flat white or aged warm/cream paper documents without misclassifying snowy/night 3D scenes."""
        rgb = np.asarray(pil_img.convert("RGB").resize((320, 180), Image.Resampling.BILINEAR), dtype=np.uint8)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        white_frac = float(np.mean(gray > 205))
        mean_sat = float(np.mean(hsv[..., 1]) / 255.0)
        if white_frac >= 0.36 and mean_sat < 0.16:
            return True
        warm_paper_mask = (hsv[..., 2] >= 140) & (hsv[..., 1] <= 98) & (hsv[..., 0] >= 8) & (hsv[..., 0] <= 34)
        warm_frac = float(np.mean(warm_paper_mask))
        gy = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
        edge_frac = float(np.mean(gy > 48.0))
        return bool(warm_frac >= 0.38 and mean_sat < 0.34 and edge_frac >= 0.045)

    @staticmethod
    def _build_portrait_planar_matte(
        disp: np.ndarray,
        face_box_norm: Optional[Tuple[float, float, float, float]],
    ) -> np.ndarray:
        """
        Builds a YuNet-anchored portrait foreground alpha matte `(540, 960)` in `[0..1]`:
        - Forces `Alpha = 1.0` (`255`) uniformly across `100%` of the `1.25x` face core so eyes,
          nose, and mouth experience `0.0%` differential shear/warp.
        - Feathers softly across hair & shoulders (`sigma=7px`).
        """
        yy, xx = np.mgrid[0:OUT_HEIGHT, 0:OUT_WIDTH].astype(np.float32)
        xn = xx / float(OUT_WIDTH)
        yn = yy / float(OUT_HEIGHT)

        if face_box_norm is not None:
            fx0, fy0, fx1, fy1 = face_box_norm
            fcx = 0.5 * (fx0 + fx1)
            fcy = 0.5 * (fy0 + fy1)
            fw = max(0.10, fx1 - fx0)
            fh = max(0.14, fy1 - fy0)
        else:
            fcx, fcy, fw, fh = 0.50, 0.34, 0.24, 0.36

        # Core rigid face ellipse (1.25x): strictly flat 1.0 after blur -> 0% facial feature distortion!
        rx_core = max(0.08, 0.64 * fw)
        ry_core = max(0.11, 0.72 * fh)
        face_core = (((xn - fcx) / rx_core) ** 2 + ((yn - fcy) / ry_core) ** 2) <= 1.0

        # Head + hair + torso silhouette prior
        rx_head = max(0.11, 0.84 * fw)
        ry_head = max(0.15, 0.96 * fh)
        head_dist = np.sqrt(((xn - fcx) / rx_head) ** 2 + ((yn - fcy) / ry_head) ** 2)
        head_soft = 1.0 - _smoothstep(0.86, 1.18, head_dist)

        torso_cy = min(1.04, fcy + 1.25 * fh)
        rx_torso = max(0.22, 1.75 * fw)
        ry_torso = max(0.24, 1.20 * fh)
        torso_dist = np.sqrt(((xn - fcx) / rx_torso) ** 2 + ((yn - torso_cy) / ry_torso) ** 2)
        torso_soft = (1.0 - _smoothstep(0.82, 1.16, torso_dist)) * (yn >= (fcy + 0.15 * fh)).astype(np.float32)

        anat_prior = np.maximum(head_soft, torso_soft)

        # Combine with Depth-Anything-V2 disparity anchored to median face depth
        face_vals = disp[face_core]
        face_med = float(np.median(face_vals)) if face_vals.size > 16 else 0.65
        depth_fg = _smoothstep(max(0.18, face_med - 0.22), max(0.32, face_med - 0.04), disp)

        combined = np.clip(0.55 * depth_fg * np.clip(anat_prior + 0.25, 0.0, 1.0) + 0.65 * anat_prior, 0.0, 1.0)
        blurred = cv2.GaussianBlur(combined.astype(np.float32), (0, 0), sigmaX=7.0, sigmaY=7.0)

        # Enforce 100% rigid flat 1.0 plane across the inner face core with soft 4px rim transition
        core_float = cv2.GaussianBlur(face_core.astype(np.float32), (0, 0), sigmaX=3.5, sigmaY=3.5)
        final_alpha = np.maximum(blurred, core_float)
        final_alpha[face_core] = 1.0
        return np.clip(final_alpha, 0.0, 1.0)

    def ground_episode_depth_maps(
        self,
        episode_id: str,
        photo_groundings: List[Dict[str, Any]],
        resolve_src_fn,
        *,
        force_rebuild: bool = False,
    ) -> Dict[str, Any]:
        """
        Generates or reuses cached `960x540` lossless RGBA depth mattes in
        `episodes/<EP>/ho_so_tai_lieu/depth_maps/<photo_stem>_depth.png` and enriches
        each entry in `photo_groundings` in-place with:
        `depthMapSrc`, `parallaxIntensity`, `enableMicroDof`, `reticlePlane`, `opticalClass`.
        """
        t0 = time.perf_counter()
        ep_up = episode_id.upper()
        depth_dir = self.pkg_root / "episodes" / ep_up / "ho_so_tai_lieu" / "depth_maps"
        depth_dir.mkdir(parents=True, exist_ok=True)
        cache_fp = depth_dir / "depth_cache_index.json"

        cached_index: Dict[str, Dict[str, Any]] = {}
        if not force_rebuild and cache_fp.is_file():
            try:
                doc = json.loads(cache_fp.read_text(encoding="utf-8"))
                if doc.get("schema_version") == self.CACHE_SCHEMA_VERSION:
                    cached_index = doc.get("items") or {}
            except Exception:
                cached_index = {}

        # Separate cache hits vs misses
        misses: List[Tuple[int, Path, Image.Image, str, int, int]] = []
        disk_paths: List[Optional[Path]] = []
        file_stats: List[Optional[Tuple[str, int, int]]] = []

        for idx, pg in enumerate(photo_groundings):
            src = str(pg.get("src") or "")
            disk_fp = resolve_src_fn(src, pkg_root=self.pkg_root)
            disk_paths.append(disk_fp)
            if disk_fp is None or not disk_fp.is_file():
                file_stats.append(None)
                continue

            st = disk_fp.stat()
            sz, mt = int(st.st_size), int(st.st_mtime_ns)
            stem = disk_fp.stem
            out_png = depth_dir / f"{stem}_depth.png"
            ec = pg.get("evidenceCallout")
            ec_sig = (
                f"{ec['cx']:.3f}_{ec['cy']:.3f}_{ec['w']:.3f}_{ec['h']:.3f}"
                if isinstance(ec, dict)
                else "none"
            )
            c_entry = cached_index.get(stem)
            if (
                not force_rebuild
                and c_entry is not None
                and out_png.is_file()
                and out_png.stat().st_size > 256
                and int(c_entry.get("size", -1)) == sz
                and int(c_entry.get("mtime_ns", -1)) == mt
                and str(c_entry.get("ec_sig", "")) == ec_sig
            ):
                file_stats.append((str(c_entry.get("sha1", "")), sz, mt))
                continue

            sha1 = _compute_file_sha1(disk_fp)
            file_stats.append((sha1, sz, mt))
            with Image.open(disk_fp) as im_open:
                pil_copy = im_open.convert("RGB")
            misses.append((idx, disk_fp, pil_copy, sha1, sz, mt))

        # Run GPU Depth-Anything-V2 batch inference ONLY on cache misses
        miss_disparities: Dict[int, np.ndarray] = {}
        if misses:
            disp_list = self._predict_disparity_Batch([m[2] for m in misses])
            for (idx_m, _, _, _, _, _), disp_arr in zip(misses, disp_list):
                miss_disparities[idx_m] = disp_arr

        new_cache_items: Dict[str, Dict[str, Any]] = dict(cached_index)
        reused_count = 0
        generated_count = 0
        class_counts = {"3d_exhibit": 0, "portrait_yunet_locked": 0, "flat_document_or_sign": 0}

        miss_lookup = {m[0]: m for m in misses}

        for idx, pg in enumerate(photo_groundings):
            disk_fp = disk_paths[idx]
            f_stat = file_stats[idx]
            if disk_fp is None or f_stat is None:
                continue

            stem = disk_fp.stem
            out_png = depth_dir / f"{stem}_depth.png"
            pub_depth_src = f"media/episodes/{ep_up}/ho_so_tai_lieu/depth_maps/{stem}_depth.png"
            ec = pg.get("evidenceCallout")
            ec_sig = (
                f"{ec['cx']:.3f}_{ec['cy']:.3f}_{ec['w']:.3f}_{ec['h']:.3f}"
                if isinstance(ec, dict)
                else "none"
            )

            if idx not in miss_lookup and stem in cached_index:
                c_ent = cached_index[stem]
                opt_cls = str(c_ent["opticalClass"])
                p_int = float(c_ent["parallaxIntensity"])
                m_dof = bool(c_ent["enableMicroDof"])
                r_plane = str(c_ent["reticlePlane"])
                d_iqr = float(c_ent.get("depthIqr", 0.25))
                reused_count += 1
            else:
                _, _, pil_img, sha1, sz, mt = miss_lookup[idx]
                disp = miss_disparities[idx]  # (540, 960) in [0..1]
                d_iqr = float(np.percentile(disp, 85.0) - np.percentile(disp, 15.0))
                paper_doc = self._is_paper_document_appearance(pil_img)

                is_portrait = bool(pg.get("isPortrait")) or (
                    str(pg.get("subfolder") or "").lower() in ("nan_nhan", "hung_thu")
                )
                lbl_low = f"{pg.get('groundedLabel') or ''} {disk_fp.name}".lower()
                has_doc_kw = any(kw in lbl_low for kw in DOCUMENT_SIGN_KEYWORDS)
                is_flat_doc = (not is_portrait) and (
                    has_doc_kw or paper_doc or d_iqr < 0.22
                )

                if is_portrait:
                    opt_cls = "portrait_yunet_locked"
                    face_norm = self._detect_primary_face_norm(pil_img)
                    alpha01 = self._build_portrait_planar_matte(disp, face_norm)
                    p_int = 0.24
                    m_dof = False
                    r_plane = "foreground"
                    pg["evidenceCallout"] = None
                elif is_flat_doc:
                    opt_cls = "flat_document_or_sign"
                    raw_a = _smoothstep(0.40, 0.72, disp)
                    alpha01 = cv2.GaussianBlur(raw_a.astype(np.float32), (0, 0), sigmaX=9.0, sigmaY=9.0)
                    p_int = 0.06
                    m_dof = False
                    r_plane = "foreground"
                    if isinstance(ec, dict):
                        cx0 = int(max(0, min(OUT_WIDTH - 1, (float(ec["cx"]) - 0.25 * float(ec["w"])) * OUT_WIDTH)))
                        cx1 = int(max(cx0 + 1, min(OUT_WIDTH, (float(ec["cx"]) + 0.25 * float(ec["w"])) * OUT_WIDTH)))
                        cy0 = int(max(0, min(OUT_HEIGHT - 1, (float(ec["cy"]) - 0.25 * float(ec["h"])) * OUT_HEIGHT)))
                        cy1 = int(max(cy0 + 1, min(OUT_HEIGHT, (float(ec["cy"]) + 0.25 * float(ec["h"])) * OUT_HEIGHT)))
                        r_plane = "foreground" if float(np.mean(alpha01[cy0:cy1, cx0:cx1])) >= 0.50 else "background"
                else:
                    opt_cls = "3d_exhibit"
                    alpha_depth = _smoothstep(0.38, 0.70, disp)
                    box_norm: Optional[Tuple[float, float, float, float]] = None
                    if isinstance(ec, dict):
                        cx_f, cy_f = float(ec["cx"]), float(ec["cy"])
                        w_f, h_f = float(ec["w"]), float(ec["h"])
                        box_norm = (
                            max(0.0, cx_f - 0.5 * w_f),
                            max(0.0, cy_f - 0.5 * h_f),
                            min(1.0, cx_f + 0.5 * w_f),
                            min(1.0, cy_f + 0.5 * h_f),
                        )
                    sam_m = self._extract_sam2_mask_540(pil_img, box_norm)
                    if sam_m is not None:
                        fused = np.maximum(alpha_depth, 0.92 * sam_m)
                    else:
                        fused = alpha_depth
                    alpha01 = cv2.GaussianBlur(fused.astype(np.float32), (0, 0), sigmaX=5.5, sigmaY=5.5)

                    # Zero-slip reticlePlane binding: keep callout region coherent on a single plane
                    if isinstance(ec, dict):
                        cx_f, cy_f = float(ec["cx"]), float(ec["cy"])
                        w_f, h_f = float(ec["w"]), float(ec["h"])
                        ix0 = int(max(0, min(OUT_WIDTH - 1, (cx_f - 0.30 * w_f) * OUT_WIDTH)))
                        ix1 = int(max(ix0 + 1, min(OUT_WIDTH, (cx_f + 0.30 * w_f) * OUT_WIDTH)))
                        iy0 = int(max(0, min(OUT_HEIGHT - 1, (cy_f - 0.30 * h_f) * OUT_HEIGHT)))
                        iy1 = int(max(iy0 + 1, min(OUT_HEIGHT, (cy_f + 0.30 * h_f) * OUT_HEIGHT)))
                        core_mean = float(np.mean(alpha01[iy0:iy1, ix0:ix1]))
                        if core_mean >= 0.46:
                            r_plane = "foreground"
                            # Reinforce callout core softly so reticle & clue never shear across planes
                            reinforce = np.zeros((OUT_HEIGHT, OUT_WIDTH), dtype=np.float32)
                            bx0 = int(max(0, (cx_f - 0.45 * w_f) * OUT_WIDTH))
                            bx1 = int(min(OUT_WIDTH, (cx_f + 0.45 * w_f) * OUT_WIDTH))
                            by0 = int(max(0, (cy_f - 0.45 * h_f) * OUT_HEIGHT))
                            by1 = int(min(OUT_HEIGHT, (cy_f + 0.45 * h_f) * OUT_HEIGHT))
                            reinforce[by0:by1, bx0:bx1] = 0.94
                            reinforce = cv2.GaussianBlur(reinforce, (0, 0), sigmaX=6.0, sigmaY=6.0)
                            alpha01 = np.maximum(alpha01, reinforce)
                        else:
                            r_plane = "background"
                    else:
                        r_plane = "foreground"

                    p_int = round(0.34 + 0.08 * float(np.clip((d_iqr - 0.12) / 0.35, 0.0, 1.0)), 3)
                    m_dof = True

                rgb_u8 = np.clip(np.round(disp * 255.0), 0, 255).astype(np.uint8)
                a_u8 = np.clip(np.round(np.clip(alpha01, 0.0, 1.0) * 255.0), 0, 255).astype(np.uint8)
                rgba_u8 = np.stack([rgb_u8, rgb_u8, rgb_u8, a_u8], axis=-1)

                tmp_png = depth_dir / f"{stem}_depth.__tmp__.png"
                Image.fromarray(rgba_u8, mode="RGBA").save(str(tmp_png), format="PNG", compress_level=4)
                os.replace(str(tmp_png), str(out_png))
                pil_img.close()

                new_cache_items[stem] = {
                    "sha1": sha1,
                    "size": sz,
                    "mtime_ns": mt,
                    "ec_sig": ec_sig,
                    "depth_png": out_png.name,
                    "depthMapSrc": pub_depth_src,
                    "opticalClass": opt_cls,
                    "parallaxIntensity": p_int,
                    "enableMicroDof": m_dof,
                    "reticlePlane": r_plane,
                    "depthIqr": round(d_iqr, 4),
                }
                generated_count += 1

            class_counts[opt_cls] = class_counts.get(opt_cls, 0) + 1
            pg["depthMapSrc"] = pub_depth_src
            pg["opticalClass"] = opt_cls
            pg["parallaxIntensity"] = p_int
            pg["enableMicroDof"] = m_dof
            pg["reticlePlane"] = r_plane
            pg["depthIqr"] = round(d_iqr, 4)

        if generated_count > 0 or not cache_fp.is_file():
            tmp_c = depth_dir / "depth_cache_index.__tmp__.json"
            tmp_c.write_text(
                json.dumps(
                    {
                        "schema_version": self.CACHE_SCHEMA_VERSION,
                        "model_id": self.model_id,
                        "episode_id": ep_up,
                        "updated_at_epoch": round(time.time(), 3),
                        "items": new_cache_items,
                    },
                    indent=2,
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            os.replace(str(tmp_c), str(cache_fp))

        return {
            "depth_model_id": self.model_id,
            "depth_maps_dir": str(depth_dir),
            "resolution": [OUT_WIDTH, OUT_HEIGHT],
            "format": "RGBA_PNG_8BIT_LOSSLESS",
            "total_photos": len(photo_groundings),
            "generated_count": generated_count,
            "reused_from_cache": reused_count,
            "optical_class_counts": class_counts,
            "elapsed_sec": round(time.perf_counter() - t0, 4),
        }
