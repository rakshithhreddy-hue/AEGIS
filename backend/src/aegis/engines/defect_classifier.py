"""Supervised Multi-Class PCB Defect Detector, Classifier & Contour Localiser.

Combines a dense multi-scale MobileNetV3-Small spatial feature pyramid
(stride 8 + stride 16 + stride 32) with a calibrated MLP defect head trained
on real labelled industrial PCB defects (`train` split only) and temperature-scaled
on `val`. Produces:
- Pixel/patch calibrated defect probability map `P(defect | x, y)`
- Original-resolution binary mask & refined physical contours
- Verified per-region defect category, calibrated confidence, severity, and
  structured engineering explanation (with explicit `UNCLASSIFIED` fallback).
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, ClassVar

import cv2
import numpy as np

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root
from aegis.engines.preprocessing import TransformMeta, inverse_map_score_map, preprocess_image

TRAINED_CLASSES: tuple[str, ...] = (
    "normal",
    "burn",
    "insufficient_solder",
    "excess_solder",
    "solder_bridge",
    "solder_void",
    "missing_component",
    "shifted_component",
    "physical_damage",
    "oxidation",
)

# Full 18-category industrial inspection taxonomy
DEFECT_TAXONOMY: dict[str, dict[str, Any]] = {
    "burn": {
        "display_name": "Burnt PCB / thermal damage",
        "short_label": "Burn",
        "severity": "HIGH",
        "color_hex": "#ef4444",
        "color_rgb": [239, 68, 68],
        "trained_support": True,
        "physical_cues": [
            "Localised darkened and carbonised substrate or component body",
            "Warm amber/brown thermal discolouration or exposed copper pads",
            "Irregular boundary surrounding stressed component mounting zone",
        ],
        "implications": "Potential thermal degradation, solder-mask delamination, or damaged traces; electrical failure cannot be confirmed from an image alone.",
        "recommended_actions": [
            "Inspect affected copper traces and vias under magnification",
            "Check nearby solder joints and component leads for heat damage",
            "Verify electrical continuity and short circuits before powering board",
        ],
    },
    "insufficient_solder": {
        "display_name": "Insufficient solder",
        "short_label": "Insuff Solder",
        "severity": "MEDIUM",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
        "trained_support": True,
        "physical_cues": [
            "Incomplete wetting or exposed pad area around terminal",
            "Thin concave or starved solder fillet",
        ],
        "implications": "Elevated risk of intermittent electrical contact or mechanical joint fatigue under vibration/thermal cycling.",
        "recommended_actions": [
            "Inspect terminal wetting against IPC-A-610 criteria under magnification",
            "Reflow or touch up joint with flux and controlled solder volume if confirmed",
        ],
    },
    "excess_solder": {
        "display_name": "Excess solder",
        "short_label": "Excess Solder",
        "severity": "MEDIUM",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
        "trained_support": True,
        "physical_cues": [
            "Convex bulging solder deposit exceeding normal pad/fillet geometry",
            "Elevated metallic dome height extending toward adjacent pads",
        ],
        "implications": "Potential bridging risk to neighbouring conductors and obscured lead-toe inspection.",
        "recommended_actions": [
            "Verify clearance to adjacent pads/leads under magnification",
            "Remove excess solder with braid/rework iron if IPC clearance is violated",
        ],
    },
    "solder_bridge": {
        "display_name": "Solder bridge",
        "short_label": "Solder Bridge",
        "severity": "HIGH",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
        "trained_support": True,
        "physical_cues": [
            "Continuous metallic solder path spanning two or more adjacent pads or pins",
            "Unintended conductive fillet across insulated solder-mask gap",
        ],
        "implications": "High risk of direct electrical short circuit between adjacent nets if verified electrically.",
        "recommended_actions": [
            "Verify pin-to-pin electrical isolation with magnification/continuity check",
            "Rework bridge using flux and solder wick prior to functional test",
        ],
    },
    "solder_void": {
        "display_name": "Solder void / pinhole",
        "short_label": "Solder Void",
        "severity": "MEDIUM",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
        "trained_support": True,
        "physical_cues": [
            "Visible dark cavity, pit, or blowhole inside metallic solder dome",
            "Irregular crater depression on joint surface",
        ],
        "implications": "Reduced cross-sectional joint strength and thermal/electrical conduction path; internal void depth requires X-ray.",
        "recommended_actions": [
            "Inspect cavity depth under stereo microscope",
            "Use X-ray or touch-up rework if void violates IPC-A-610 limits",
        ],
    },
    "cold_solder_joint": {
        "display_name": "Cold solder joint",
        "short_label": "Cold Solder",
        "severity": "MEDIUM",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
        "trained_support": False,
        "physical_cues": ["Dull, grainy, fractured or poorly flowed metallic joint surface"],
        "implications": "Suspected incomplete fusion leading to high resistance or cracked connection.",
        "recommended_actions": ["Re-inspect surface sheen and reflow with fresh flux if confirmed."],
    },
    "cracked_solder_joint": {
        "display_name": "Cracked solder joint",
        "short_label": "Cracked Joint",
        "severity": "HIGH",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
        "trained_support": False,
        "physical_cues": ["Linear dark fissure across solder fillet/pad interface"],
        "implications": "Suspected mechanical fracture risking open circuit.",
        "recommended_actions": ["Verify continuity and rework affected solder joint."],
    },
    "oxidation": {
        "display_name": "Corrosion / oxidation",
        "short_label": "Corrosion/Oxide",
        "severity": "MEDIUM",
        "color_hex": "#a855f7",
        "color_rgb": [168, 85, 247],
        "trained_support": True,
        "physical_cues": [
            "Discoloured dark green/brownish/white matte surface residue or patina",
            "Dull tarnished pad or flux/contaminant spread around solder mask",
        ],
        "implications": "Potential ionic contamination, dendrite/leakage path, or degraded solderability over time.",
        "recommended_actions": [
            "Inspect affected pads and traces under magnification for corrosion pitting",
            "Perform ionic cleaning and verify surface insulation if confirmed",
        ],
    },
    "missing_component": {
        "display_name": "Missing component",
        "short_label": "Missing Comp",
        "severity": "HIGH",
        "color_hex": "#eab308",
        "color_rgb": [234, 179, 8],
        "trained_support": True,
        "physical_cues": [
            "Expected silkscreen component footprint appears unpopulated",
            "Bare exposed landing pads without component body or leads",
        ],
        "implications": "Open circuit or non-functional subcircuit (verify against BOM/DNP list first).",
        "recommended_actions": [
            "Cross-check reference designator against BOM / Do-Not-Populate list",
            "Populate and solder specified part if not an intentional DNP site",
        ],
    },
    "shifted_component": {
        "display_name": "Misaligned component",
        "short_label": "Misaligned",
        "severity": "MEDIUM",
        "color_hex": "#ec4899",
        "color_rgb": [236, 72, 153],
        "trained_support": True,
        "physical_cues": [
            "Component body skewed, rotated, tombstoned, or offset from pad center",
            "Unequal terminal overhang across opposite landing pads",
        ],
        "implications": "Reduced solder-joint overlap or potential short to neighbouring pad.",
        "recommended_actions": [
            "Check terminal overhang percentage against IPC-A-610",
            "Realign and reflow component if outside placement tolerance",
        ],
    },
    "damaged_component": {
        "display_name": "Damaged component",
        "short_label": "Damaged Comp",
        "severity": "HIGH",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
        "trained_support": False,
        "physical_cues": ["Chipped, cracked, or deformed package body"],
        "implications": "Suspected component integrity degradation.",
        "recommended_actions": ["Inspect package markings and replace component if damaged."],
    },
    "bent_connector_pins": {
        "display_name": "Bent or broken connector pins",
        "short_label": "Bent Pin",
        "severity": "HIGH",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
        "trained_support": False,
        "physical_cues": [
            "Visible angular deflection or pitch deviation relative to neighbouring header pins",
        ],
        "implications": "Potential mating interference or mechanical short against adjacent pin.",
        "recommended_actions": ["Verify pin coplanarity/pitch and straighten or replace header."],
    },
    "lifted_pcb_tracks": {
        "display_name": "Lifted PCB tracks",
        "short_label": "Lifted Track",
        "severity": "HIGH",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
        "trained_support": False,
        "physical_cues": ["Copper foil separated or delaminated from FR-4 substrate"],
        "implications": "Fragile trace prone to tearing/open circuit.",
        "recommended_actions": ["Verify trace continuity and perform epoxy/jumper repair per rework standard."],
    },
    "broken_pcb_traces": {
        "display_name": "Broken PCB traces",
        "short_label": "Broken Trace",
        "severity": "HIGH",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
        "trained_support": False,
        "physical_cues": ["Discontinuity, nick, or open gap along copper conductor path"],
        "implications": "Open circuit / high-impedance conductor fault.",
        "recommended_actions": ["Inspect trace continuity with multimeter and repair per IPC-7711/7721."],
    },
    "contamination": {
        "display_name": "Contamination / foreign material",
        "short_label": "Contamination",
        "severity": "MEDIUM",
        "color_hex": "#a855f7",
        "color_rgb": [168, 85, 247],
        "trained_support": False,
        "physical_cues": ["Foreign fiber, debris, solder ball, or uncleaned residue on board surface"],
        "implications": "Risk of electrical leakage or mechanical interference.",
        "recommended_actions": ["Clean board surface and re-inspect."],
    },
    "physical_damage": {
        "display_name": "Physical board damage",
        "short_label": "Physical Damage",
        "severity": "HIGH",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
        "trained_support": True,
        "physical_cues": [
            "Mechanical deformation, broken/bent lead or pin, cracked substrate, or gouged trace",
            "Disrupted structural geometry relative to nominal board components",
        ],
        "implications": "Potential open/short circuit, mechanical mating failure, or structural weakness.",
        "recommended_actions": [
            "Inspect damaged area/pin geometry under magnification",
            "Verify continuity and mechanical alignment before assembly",
        ],
    },
    "surface_scratches": {
        "display_name": "Surface scratches",
        "short_label": "Scratch",
        "severity": "LOW",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
        "trained_support": False,
        "physical_cues": ["Linear abrasion across solder mask without substrate fracture"],
        "implications": "Cosmetic mask abrasion unless copper trace is exposed/nicked.",
        "recommended_actions": ["Confirm copper conductors underneath remain insulated and intact."],
    },
    "normal": {
        "display_name": "Normal manufacturing variation",
        "short_label": "Normal",
        "severity": "NONE",
        "color_hex": "#22c55e",
        "color_rgb": [34, 197, 94],
        "trained_support": True,
        "physical_cues": ["Consistent solder fillets, intact pads, and clean substrate"],
        "implications": "No defect action required.",
        "recommended_actions": ["No action required."],
    },
    "unclassified": {
        "display_name": "UNCLASSIFIED ANOMALY — HUMAN REVIEW REQUIRED",
        "short_label": "Unclassified",
        "severity": "REVIEW_REQUIRED",
        "color_hex": "#f8fafc",
        "color_rgb": [248, 250, 252],
        "trained_support": False,
        "physical_cues": ["Visual deviation flagged, but calibrated classifier confidence is below threshold"],
        "implications": "Uncertain physical condition; could be an unseen defect class or domain variation.",
        "recommended_actions": ["Perform manual microscopic / IPC-A-610 verification before disposition."],
    },
}

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def extract_dense_multiscale_features(rgb_letterboxed: np.ndarray) -> np.ndarray:
    """Extract normalized `(648, H/8, W/8)` dense MobileNetV3-Small feature pyramid."""
    import torch
    import torch.nn.functional as F

    from aegis.engines.features import _backbone_cache

    backbone, device = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="auto")
    x = rgb_letterboxed.astype(np.float32) / 255.0
    x = (x - _IMAGENET_MEAN) / _IMAGENET_STD
    tensor = torch.from_numpy(x).permute(2, 0, 1).unsqueeze(0).to(device)

    with torch.no_grad():
        h = tensor
        outs: dict[int, Any] = {}
        for idx, layer in enumerate(backbone.features):
            h = layer(h)
            if idx in (3, 8, 12):
                outs[idx] = h
        f8 = outs[3]
        f16 = F.interpolate(outs[8], size=f8.shape[-2:], mode="bilinear", align_corners=False)
        f32 = F.interpolate(outs[12], size=f8.shape[-2:], mode="bilinear", align_corners=False)
        # Channel-wise L2-normalize each scale before concatenation so scale 8/16/32 contribute equitably
        f8 = F.normalize(f8, dim=1)
        f16 = F.normalize(f16, dim=1)
        f32 = F.normalize(f32, dim=1)
        feat = torch.cat([f8, f16, f32], dim=1).squeeze(0).cpu().numpy()
    return feat.astype(np.float32)


def build_classifier_mlp(in_dim: int = 648, num_classes: int = len(TRAINED_CLASSES)):
    """Construct lightweight calibrated MLP head operating on dense `(648,)` patch vectors."""
    from torch import nn

    return nn.Sequential(
        nn.Linear(in_dim, 256),
        nn.LayerNorm(256),
        nn.GELU(),
        nn.Dropout(0.15),
        nn.Linear(256, 128),
        nn.LayerNorm(128),
        nn.GELU(),
        nn.Linear(128, num_classes),
    )


@dataclass(frozen=True)
class ClassifiedDefectRegion:
    region_id: int
    region_code: str
    category_key: str
    defect_category: str
    short_label: str
    x: int
    y: int
    width: int
    height: int
    area_px: int
    affected_area_pct: float
    detection_confidence: float
    classification_confidence: float
    severity: str
    color_hex: str
    color_rgb: list[int]
    runner_up_category: str
    runner_up_confidence: float
    visual_evidence: str
    physical_cues: list[str]
    implications: str
    recommended_actions: list[str]
    contour_points: list[list[int]]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DefectPredictionOutput:
    model_version: str
    image_defect_probability: float
    defect_prob_threshold: float
    class_conf_threshold: float
    anomaly_detected: bool
    primary_category_key: str
    primary_category_label: str
    defect_prob_map_full: np.ndarray  # (H, W) float32 in [0, 1]
    binary_mask_full: np.ndarray  # (H, W) uint8 {0, 255}
    regions: list[ClassifiedDefectRegion]
    valid_inspection_pixels: int
    defective_mask_pixels: int
    affected_area_pct: float
    inference_ms: float


class SupervisedPCBDefectDetector:
    """Loaded calibrated PyTorch multi-class defect detector/classifier."""

    def __init__(self, checkpoint_path: Path) -> None:
        import torch

        meta_path = checkpoint_path.with_suffix(".json")
        if not checkpoint_path.exists():
            raise FileNotFoundError(f"Defect classifier checkpoint missing: {checkpoint_path}")

        actual_sha = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            expected_sha = meta.get("checkpoint_sha256")
            if expected_sha and actual_sha != expected_sha:
                raise RuntimeError("Defect classifier SHA-256 verification failed.")
            self.meta = meta
        else:
            self.meta = {}

        self.checkpoint_path: Path = checkpoint_path
        self.checkpoint_sha256: str = actual_sha
        state = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
        self.classes: tuple[str, ...] = tuple(self.meta.get("classes", TRAINED_CLASSES))
        self.input_size: int = int(self.meta.get("input_size", 384))
        self.temperature: float = float(self.meta.get("temperature", 1.0))
        self.defect_prob_threshold: float = float(self.meta.get("val_defect_prob_threshold", 0.50))
        self.class_conf_threshold: float = float(self.meta.get("val_class_conf_threshold", 0.40))
        self.model_version: str = str(self.meta.get("model_version", "pcb_defect_cls_v1"))

        self.head = build_classifier_mlp(in_dim=648, num_classes=len(self.classes))
        self.head.load_state_dict(state["head_state_dict"])
        self.head.eval()

    def predict(
        self,
        original_rgb: np.ndarray,
        exclude_mask: np.ndarray | None = None,
        min_region_area_ratio: float = 0.0005,
    ) -> DefectPredictionOutput:
        import torch

        t0 = time.perf_counter()
        orig_h, orig_w = original_rgb.shape[:2]
        tf_meta: TransformMeta
        lb, tf_meta = preprocess_image(original_rgb, target_size=self.input_size)
        feat = extract_dense_multiscale_features(lb)  # (648, Gh, Gw)
        _, gh, gw = feat.shape

        flat = torch.from_numpy(feat.reshape(648, -1).T)  # (Gh*Gw, 648)
        with torch.no_grad():
            logits = self.head(flat) / max(self.temperature, 1e-3)
            probs = torch.softmax(logits, dim=1).numpy()  # (Gh*Gw, C)

        probs_grid = probs.reshape(gh, gw, len(self.classes))
        normal_idx = self.classes.index("normal") if "normal" in self.classes else 0
        defect_prob_grid = 1.0 - probs_grid[:, :, normal_idx]

        # Inverse map calibrated probability grid to original image dimensions
        full_defect_prob = np.clip(inverse_map_score_map(defect_prob_grid, tf_meta), 0.0, 1.0)
        if exclude_mask is not None and exclude_mask.shape == (orig_h, orig_w):
            full_defect_prob[exclude_mask > 0] = 0.0

        # Smooth mildly (sigma ~ 0.003 * max dim)
        smooth_prob = cv2.GaussianBlur(
            full_defect_prob.astype(np.float32), (0, 0), sigmaX=max(orig_w, orig_h) * 0.0025
        )
        thr = self.defect_prob_threshold
        raw_bin = (smooth_prob >= thr).astype(np.uint8)
        if exclude_mask is not None and exclude_mask.shape == (orig_h, orig_w):
            raw_bin[exclude_mask > 0] = 0

        # If broad illumination/OOD shift lifts background above threshold (>35% coverage),
        # tighten strictly within high-confidence peaks instead of emitting a full-frame box.
        if float(np.mean(raw_bin)) > 0.35:
            med = float(np.median(smooth_prob))
            max_v = float(np.max(smooth_prob))
            tight_thr = max(thr, med + 0.55 * max(max_v - med, 0.0))
            raw_bin = (smooth_prob >= tight_thr).astype(np.uint8)
            if exclude_mask is not None and exclude_mask.shape == (orig_h, orig_w):
                raw_bin[exclude_mask > 0] = 0

        total_px = int(orig_h * orig_w)
        min_area = max(36, int(float(total_px) * min_region_area_ratio))
        num_lbls, labels, stats, _ = cv2.connectedComponentsWithStats(raw_bin, connectivity=8)

        # Precompute full-res per-class probability grid mapped back once
        class_probs_full = np.stack(
            [inverse_map_score_map(probs_grid[:, :, ci], tf_meta) for ci in range(len(self.classes))],
            axis=-1,
        )

        refined_mask = np.zeros((orig_h, orig_w), dtype=np.uint8)
        regions: list[ClassifiedDefectRegion] = []
        region_idx = 1

        # Collect candidate components sorted by peak defect probability
        candidates = []
        for lbl in range(1, num_lbls):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area < min_area:
                continue
            comp_mask = labels == lbl
            det_conf = float(np.max(smooth_prob[comp_mask]))
            candidates.append((det_conf, lbl, area))
        candidates.sort(key=lambda item: item[0], reverse=True)

        for det_conf, lbl, area in candidates[:12]:
            comp_mask = labels == lbl
            refined_mask[comp_mask] = 1
            x = int(stats[lbl, cv2.CC_STAT_LEFT])
            y = int(stats[lbl, cv2.CC_STAT_TOP])
            bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
            bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])

            # Mean class distribution over non-normal classes inside detected defect region
            mean_cls = np.mean(class_probs_full[comp_mask], axis=0)
            non_norm_probs = [(i, float(mean_cls[i])) for i in range(len(self.classes)) if i != normal_idx]
            non_norm_sum = sum(p for _, p in non_norm_probs) + 1e-8
            norm_ranked = sorted(
                ((self.classes[i], p / non_norm_sum) for i, p in non_norm_probs),
                key=lambda kv: kv[1],
                reverse=True,
            )
            top_key, top_conf = norm_ranked[0]
            ru_key, ru_conf = norm_ranked[1] if len(norm_ranked) > 1 else ("unclassified", 0.0)

            eff_key = top_key if top_conf >= self.class_conf_threshold else "unclassified"
            tax = DEFECT_TAXONOMY.get(eff_key, DEFECT_TAXONOMY["unclassified"])
            ru_tax = DEFECT_TAXONOMY.get(ru_key, DEFECT_TAXONOMY["unclassified"])

            contours, _ = cv2.findContours(
                comp_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            poly_pts: list[list[int]] = []
            if contours:
                largest = max(contours, key=cv2.contourArea)
                eps = max(1.0, 0.015 * cv2.arcLength(largest, True))
                approx = cv2.approxPolyDP(largest, eps, True)
                poly_pts = [[int(pt[0][0]), int(pt[0][1])] for pt in approx]

            area_pct = round((area / float(total_px)) * 100.0, 4)
            evidence_str = (
                f"Calibrated detection probability peak {det_conf * 100:.1f}%; "
                f"classified as '{tax['display_name']}' ({top_conf * 100:.1f}% calibrated share, "
                f"runner-up '{ru_tax['short_label']}' at {ru_conf * 100:.1f}%)."
            )
            regions.append(
                ClassifiedDefectRegion(
                    region_id=region_idx,
                    region_code=f"D{region_idx:02d}",
                    category_key=eff_key,
                    defect_category=tax["display_name"],
                    short_label=tax["short_label"],
                    x=x,
                    y=y,
                    width=bw,
                    height=bh,
                    area_px=area,
                    affected_area_pct=area_pct,
                    detection_confidence=round(det_conf, 4),
                    classification_confidence=round(top_conf, 4),
                    severity=tax["severity"],
                    color_hex=tax["color_hex"],
                    color_rgb=list(tax["color_rgb"]),
                    runner_up_category=ru_tax["display_name"],
                    runner_up_confidence=round(ru_conf, 4),
                    visual_evidence=evidence_str,
                    physical_cues=list(tax["physical_cues"]),
                    implications=str(tax["implications"]),
                    recommended_actions=list(tax["recommended_actions"]),
                    contour_points=poly_pts,
                )
            )
            region_idx += 1

        def_px = int(np.sum(refined_mask > 0))
        img_prob = float(0.7 * np.max(smooth_prob) + 0.3 * np.percentile(smooth_prob, 98))
        primary_key = regions[0].category_key if regions else ("normal" if img_prob < thr else "unclassified")
        primary_label = DEFECT_TAXONOMY.get(primary_key, DEFECT_TAXONOMY["unclassified"])["display_name"]
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return DefectPredictionOutput(
            model_version=self.model_version,
            image_defect_probability=round(img_prob, 4),
            defect_prob_threshold=round(thr, 4),
            class_conf_threshold=round(self.class_conf_threshold, 4),
            anomaly_detected=bool(img_prob >= thr and len(regions) > 0),
            primary_category_key=primary_key,
            primary_category_label=primary_label,
            defect_prob_map_full=smooth_prob,
            binary_mask_full=(refined_mask * 255).astype(np.uint8),
            regions=regions,
            valid_inspection_pixels=total_px,
            defective_mask_pixels=def_px,
            affected_area_pct=round((def_px / float(total_px)) * 100.0, 4),
            inference_ms=dt_ms,
        )


def build_fpn_segmentation_head(
    c4: int = 16, c8: int = 24, c16: int = 48, c32: int = 576, hidden: int = 64
):
    """Lightweight 4-scale FPN decoder converting MobileNetV3-Small maps into `(B, 1, H/4, W/4)` logits."""
    import torch
    import torch.nn.functional as F
    from torch import nn

    class _FPNSegHead(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.lat32 = nn.Conv2d(c32, hidden, kernel_size=1)
            self.lat16 = nn.Conv2d(c16, hidden, kernel_size=1)
            self.lat8 = nn.Conv2d(c8, hidden, kernel_size=1)
            self.lat4 = nn.Conv2d(c4, hidden // 2, kernel_size=1)
            self.merge8 = nn.Sequential(
                nn.Conv2d(hidden, hidden, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(hidden),
                nn.GELU(),
            )
            self.merge4 = nn.Sequential(
                nn.Conv2d(hidden + hidden // 2, hidden // 2, kernel_size=3, padding=1, bias=False),
                nn.BatchNorm2d(hidden // 2),
                nn.GELU(),
                nn.Conv2d(hidden // 2, 1, kernel_size=1),
            )

        def forward(self, f4, f8, f16, f32):
            p32 = self.lat32(f32)
            p16 = self.lat16(f16) + F.interpolate(p32, size=f16.shape[-2:], mode="bilinear", align_corners=False)
            p8 = self.merge8(
                self.lat8(f8) + F.interpolate(p16, size=f8.shape[-2:], mode="bilinear", align_corners=False)
            )
            up8 = F.interpolate(p8, size=f4.shape[-2:], mode="bilinear", align_corners=False)
            p4 = torch.cat([self.lat4(f4), up8], dim=1)
            return self.merge4(p4)

    return _FPNSegHead()


def build_roi_mobilenet_classifier(num_classes: int = len(TRAINED_CLASSES)):
    """Fine-tunable 128x128 local-crop PCB defect classifier based on MobileNetV3-Small."""
    import torchvision.models as tv_models
    from torch import nn

    model = tv_models.mobilenet_v3_small(weights=None)
    in_feat = model.classifier[-1].in_features
    model.classifier[-1] = nn.Linear(in_feat, num_classes)
    return model


def extract_fpn_backbone_maps(backbone: Any, rgb_letterboxed: np.ndarray) -> tuple[Any, ...]:
    """Return `(f4, f8, f16, f32)` MobileNetV3-Small intermediate tensors."""
    import torch

    x = rgb_letterboxed.astype(np.float32) / 255.0
    x = (x - _IMAGENET_MEAN) / _IMAGENET_STD
    tensor = torch.from_numpy(x).permute(2, 0, 1).unsqueeze(0)
    with torch.no_grad():
        h = tensor
        outs: dict[int, Any] = {}
        for idx, layer in enumerate(backbone.features):
            h = layer(h)
            if idx in (1, 3, 8, 12):
                outs[idx] = h
    return outs[1], outs[3], outs[8], outs[12]


class SupervisedPCBDefectDetectorV2:
    """Two-Stage FPN Spatial Localiser (512px -> 128px) + Fine-Tuned 128x128 ROI Classifier."""

    def __init__(self, checkpoint_path: Path) -> None:
        import torch

        meta_path = checkpoint_path.with_suffix(".json")
        if not checkpoint_path.exists():
            raise FileNotFoundError(f"Defect detector v2 checkpoint missing: {checkpoint_path}")

        actual_sha = hashlib.sha256(checkpoint_path.read_bytes()).hexdigest()
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            expected_sha = meta.get("checkpoint_sha256")
            if expected_sha and actual_sha != expected_sha:
                raise RuntimeError("Defect detector v2 SHA-256 verification failed.")
            self.meta = meta
        else:
            self.meta = {}

        self.checkpoint_path: Path = checkpoint_path
        self.checkpoint_sha256: str = actual_sha
        state = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
        self.classes: tuple[str, ...] = tuple(self.meta.get("classes", TRAINED_CLASSES))
        self.seg_input_size: int = int(self.meta.get("seg_input_size", 512))
        self.roi_size: int = int(self.meta.get("roi_size", 128))
        self.seg_temperature: float = float(self.meta.get("seg_temperature", 1.0))
        self.roi_temperature: float = float(self.meta.get("roi_temperature", 1.0))
        self.defect_prob_threshold: float = float(self.meta.get("val_defect_prob_threshold", 0.48))
        self.normal_veto_threshold: float = float(self.meta.get("val_normal_veto_threshold", 0.65))
        self.class_conf_threshold: float = float(self.meta.get("val_class_conf_threshold", 0.40))
        self.model_version: str = str(self.meta.get("model_version", "pcb_defect_detector_v2"))

        self.fpn_head = build_fpn_segmentation_head()
        self.fpn_head.load_state_dict(state["fpn_state_dict"])
        self.fpn_head.eval()

        self.roi_model = build_roi_mobilenet_classifier(num_classes=len(self.classes))
        self.roi_model.load_state_dict(state["roi_state_dict"])
        self.roi_model.eval()

    def _crop_roi_128(
        self,
        original_rgb: np.ndarray,
        x: int,
        y: int,
        bw: int,
        bh: int,
        exclude_mask: np.ndarray | None = None,
    ) -> np.ndarray:
        oh, ow = original_rgb.shape[:2]
        pad_x = max(16, round(bw * 0.35))
        pad_y = max(16, round(bh * 0.35))
        # Ensure small defects get enough context window (>= 72 px if image permits)
        side_min = min(min(ow, oh), 88)
        cx, cy = x + bw // 2, y + bh // 2
        half_w = max(bw // 2 + pad_x, side_min // 2)
        half_h = max(bh // 2 + pad_y, side_min // 2)
        x0 = max(0, cx - half_w)
        y0 = max(0, cy - half_h)
        x1 = min(ow, cx + half_w)
        y1 = min(oh, cy + half_h)
        crop = original_rgb[y0:y1, x0:x1].copy()
        if exclude_mask is not None and exclude_mask.shape == (oh, ow):
            ex_sub = exclude_mask[y0:y1, x0:x1] > 0
            if np.any(ex_sub) and not np.all(ex_sub):
                fill_val = np.median(crop[~ex_sub], axis=0).astype(np.uint8)
                crop[ex_sub] = fill_val
        lb, _ = preprocess_image(crop, target_size=self.roi_size)
        return lb

    def predict(
        self,
        original_rgb: np.ndarray,
        exclude_mask: np.ndarray | None = None,
        min_region_area_ratio: float = 0.00025,
    ) -> DefectPredictionOutput:
        import torch

        from aegis.engines.features import _backbone_cache

        t0 = time.perf_counter()
        orig_h, orig_w = original_rgb.shape[:2]
        backbone, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")

        lb, tf_meta = preprocess_image(original_rgb, target_size=self.seg_input_size)
        f4, f8, f16, f32 = extract_fpn_backbone_maps(backbone, lb)
        with torch.no_grad():
            seg_logits = self.fpn_head(f4, f8, f16, f32).squeeze(0).squeeze(0) / max(
                self.seg_temperature, 1e-3
            )
            seg_prob_128 = torch.sigmoid(seg_prob_t := seg_logits).numpy()
        del seg_prob_t

        full_defect_prob = np.clip(inverse_map_score_map(seg_prob_128, tf_meta), 0.0, 1.0)
        if exclude_mask is not None and exclude_mask.shape == (orig_h, orig_w):
            full_defect_prob[exclude_mask > 0] = 0.0

        smooth_prob = cv2.GaussianBlur(
            full_defect_prob.astype(np.float32), (0, 0), sigmaX=max(orig_w, orig_h) * 0.0018
        )
        thr = self.defect_prob_threshold
        raw_bin = (smooth_prob >= thr).astype(np.uint8)
        if exclude_mask is not None and exclude_mask.shape == (orig_h, orig_w):
            raw_bin[exclude_mask > 0] = 0

        if float(np.mean(raw_bin)) > 0.35:
            med = float(np.median(smooth_prob))
            max_v = float(np.max(smooth_prob))
            tight_thr = max(thr, med + 0.55 * max(max_v - med, 0.0))
            raw_bin = (smooth_prob >= tight_thr).astype(np.uint8)
            if exclude_mask is not None and exclude_mask.shape == (orig_h, orig_w):
                raw_bin[exclude_mask > 0] = 0

        total_px = int(orig_h * orig_w)
        min_area = max(24, int(float(total_px) * min_region_area_ratio))
        num_lbls, labels, stats, _ = cv2.connectedComponentsWithStats(raw_bin, connectivity=8)

        candidates = []
        for lbl in range(1, num_lbls):
            area = int(stats[lbl, cv2.CC_STAT_AREA])
            if area < min_area:
                continue
            comp_mask = labels == lbl
            det_conf = float(np.max(smooth_prob[comp_mask]))
            candidates.append((det_conf, lbl, area))
        candidates.sort(key=lambda item: item[0], reverse=True)
        candidates = candidates[:14]

        normal_idx = self.classes.index("normal") if "normal" in self.classes else 0
        refined_mask = np.zeros((orig_h, orig_w), dtype=np.uint8)
        regions: list[ClassifiedDefectRegion] = []

        if candidates:
            roi_tensors = []
            for _, lbl, _ in candidates:
                x = int(stats[lbl, cv2.CC_STAT_LEFT])
                y = int(stats[lbl, cv2.CC_STAT_TOP])
                bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
                bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])
                crop_128 = self._crop_roi_128(original_rgb, x, y, bw, bh, exclude_mask=exclude_mask)
                arr = crop_128.astype(np.float32) / 255.0
                arr = (arr - _IMAGENET_MEAN) / _IMAGENET_STD
                roi_tensors.append(torch.from_numpy(arr).permute(2, 0, 1))

            batch_t = torch.stack(roi_tensors, dim=0)
            with torch.no_grad():
                roi_logits = self.roi_model(batch_t) / max(self.roi_temperature, 1e-3)
                roi_probs_all = torch.softmax(roi_logits, dim=1).numpy()

            region_idx = 1
            for ci, (det_conf, lbl, area) in enumerate(candidates):
                probs_vec = roi_probs_all[ci]
                p_normal = float(probs_vec[normal_idx])
                # Veto weak background proposals confidently classified as normal by Stage 2 ROI head
                if p_normal >= self.normal_veto_threshold and det_conf < 0.85:
                    continue

                comp_mask = labels == lbl
                refined_mask[comp_mask] = 1
                x = int(stats[lbl, cv2.CC_STAT_LEFT])
                y = int(stats[lbl, cv2.CC_STAT_TOP])
                bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
                bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])

                non_norm = [(i, float(probs_vec[i])) for i in range(len(self.classes)) if i != normal_idx]
                non_norm_sum = sum(p for _, p in non_norm) + 1e-8
                ranked = sorted(
                    ((self.classes[i], p / non_norm_sum) for i, p in non_norm),
                    key=lambda kv: kv[1],
                    reverse=True,
                )
                top_key, top_conf = ranked[0]
                ru_key, ru_conf = ranked[1] if len(ranked) > 1 else ("unclassified", 0.0)
                eff_key = top_key if top_conf >= self.class_conf_threshold else "unclassified"
                tax = DEFECT_TAXONOMY.get(eff_key, DEFECT_TAXONOMY["unclassified"])
                ru_tax = DEFECT_TAXONOMY.get(ru_key, DEFECT_TAXONOMY["unclassified"])

                contours, _ = cv2.findContours(
                    comp_mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
                )
                poly_pts: list[list[int]] = []
                if contours:
                    largest = max(contours, key=cv2.contourArea)
                    eps = max(1.0, 0.015 * cv2.arcLength(largest, True))
                    approx = cv2.approxPolyDP(largest, eps, True)
                    poly_pts = [[int(pt[0][0]), int(pt[0][1])] for pt in approx]

                area_pct = round((area / float(total_px)) * 100.0, 4)
                evidence_str = (
                    f"FPN localisation peak {det_conf * 100:.1f}%; ROI classifier '{tax['display_name']}' "
                    f"({top_conf * 100:.1f}% conditional confidence, P_normal={p_normal * 100:.1f}%, "
                    f"runner-up '{ru_tax['short_label']}' at {ru_conf * 100:.1f}%)."
                )
                regions.append(
                    ClassifiedDefectRegion(
                        region_id=region_idx,
                        region_code=f"D{region_idx:02d}",
                        category_key=eff_key,
                        defect_category=tax["display_name"],
                        short_label=tax["short_label"],
                        x=x,
                        y=y,
                        width=bw,
                        height=bh,
                        area_px=area,
                        affected_area_pct=area_pct,
                        detection_confidence=round(det_conf, 4),
                        classification_confidence=round(top_conf, 4),
                        severity=tax["severity"],
                        color_hex=tax["color_hex"],
                        color_rgb=list(tax["color_rgb"]),
                        runner_up_category=ru_tax["display_name"],
                        runner_up_confidence=round(ru_conf, 4),
                        visual_evidence=evidence_str,
                        physical_cues=list(tax["physical_cues"]),
                        implications=str(tax["implications"]),
                        recommended_actions=list(tax["recommended_actions"]),
                        contour_points=poly_pts,
                    )
                )
                region_idx += 1

        def_px = int(np.sum(refined_mask > 0))
        img_prob = float(0.7 * np.max(smooth_prob) + 0.3 * np.percentile(smooth_prob, 98))
        if candidates and not regions:
            # All candidates vetoed as confident normal background -> discount image defect prob
            img_prob = min(img_prob, max(0.0, thr * 0.75))
        primary_key = regions[0].category_key if regions else ("normal" if img_prob < thr else "unclassified")
        primary_label = DEFECT_TAXONOMY.get(primary_key, DEFECT_TAXONOMY["unclassified"])["display_name"]
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return DefectPredictionOutput(
            model_version=self.model_version,
            image_defect_probability=round(img_prob, 4),
            defect_prob_threshold=round(thr, 4),
            class_conf_threshold=round(self.class_conf_threshold, 4),
            anomaly_detected=bool(img_prob >= thr and len(regions) > 0),
            primary_category_key=primary_key,
            primary_category_label=primary_label,
            defect_prob_map_full=smooth_prob,
            binary_mask_full=(refined_mask * 255).astype(np.uint8),
            regions=regions,
            valid_inspection_pixels=total_px,
            defective_mask_pixels=def_px,
            affected_area_pct=round((def_px / float(total_px)) * 100.0, 4),
            inference_ms=dt_ms,
        )


class _DefectClassifierCache:
    """Thread-safe lazy loader supporting explicit version selection and stale-cache detection."""

    _VERSION_FILES: ClassVar[dict[str, str]] = {
        "v6": "pcb_defect_detector_v6.pt",
        "v5": "pcb_defect_detector_v5.pt",
        "v4": "pcb_defect_detector_v4.pt",
        "v3": "pcb_defect_detector_v3.pt",
        "v2": "pcb_defect_detector_v2.pt",
        "v1": "pcb_defect_classifier_v1.pt",
    }

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Path | None = None
        self._mtime_ns: int | None = None
        self._sha256: str | None = None
        self._instance: SupervisedPCBDefectDetector | SupervisedPCBDefectDetectorV2 | None = None

    def resolve_checkpoint(
        self, settings: Settings, model_version: str | None = None
    ) -> Path | None:
        req = (model_version or getattr(settings, "supervised_model_version", "v6") or "v6").lower().strip()
        if req in self._VERSION_FILES:
            cand = ensure_within_root(
                settings.models_dir / self._VERSION_FILES[req], root=settings.root
            )
            if cand.is_file():
                return cand
            # If explicitly requested version is missing, fall through to priority search
        for key in ("v6", "v5", "v4", "v3", "v2", "v1"):
            cand = ensure_within_root(
                settings.models_dir / self._VERSION_FILES[key], root=settings.root
            )
            if cand.is_file():
                return cand
        return None

    def get(
        self, settings: Settings, model_version: str | None = None
    ) -> SupervisedPCBDefectDetector | SupervisedPCBDefectDetectorV2 | None:
        target = self.resolve_checkpoint(settings, model_version=model_version)
        if target is None:
            return None
        stat_mtime = target.stat().st_mtime_ns
        with self._lock:
            if (
                self._instance is not None
                and self._path == target
                and self._mtime_ns == stat_mtime
            ):
                return self._instance
            inst = (
                SupervisedPCBDefectDetector(target)
                if target.name.endswith("_v1.pt")
                else SupervisedPCBDefectDetectorV2(target)
            )
            self._instance = inst
            self._path = target
            self._mtime_ns = stat_mtime
            self._sha256 = getattr(inst, "checkpoint_sha256", "")
            return self._instance

    def invalidate(self) -> None:
        with self._lock:
            self._instance = None
            self._path = None
            self._mtime_ns = None
            self._sha256 = None


defect_classifier_cache = _DefectClassifierCache()
