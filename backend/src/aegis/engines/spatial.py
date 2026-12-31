"""Section 15 — Spatial Intelligence & Localisation Engine.

Produces:
- Full-resolution aligned anomaly heatmap (RGB uint8)
- Original-image blended overlay with configurable opacity
- Binary thresholded anomaly mask
- Connected-region analysis (region id, bbox x/y/w/h, area px, relative area %,
  peak & mean score)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class AnomalyRegion:
    region_id: int
    x: int
    y: int
    width: int
    height: int
    area_px: int
    relative_area: float
    peak_score: float
    mean_score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class SpatialResult:
    heatmap_rgb: np.ndarray
    overlay_rgb: np.ndarray
    mask_gray: np.ndarray
    regions: list[AnomalyRegion]
    anomalous_area_ratio: float
    marked_rgb: np.ndarray | None = None
    region_masks_labels: np.ndarray | None = None
    region_label_ids: list[int] | None = None
    valid_inspection_pixels: int = 0
    defective_mask_pixels: int = 0
    mask_dimensions: tuple[int, int] = (0, 0)
    affected_area_pct: float = 0.0
    area_reliable: bool = True
    mask_sanity_warning: bool = False
    mask_sanity_reason: str = ""
    raw_mask_coverage_ratio: float = 0.0
    pixel_threshold_used: float = 0.0
    segmentation_mode: str = "threshold_mask"


def generate_spatial_evidence(
    original_rgb: np.ndarray,
    full_res_score_map: np.ndarray,
    threshold: float,
    overlay_opacity: float = 0.45,
    min_region_area_ratio: float = 0.0008,
    pixel_threshold: float | None = None,
    max_plausible_area_ratio: float = 0.35,
    exclude_mask: np.ndarray | None = None,
    physical_burn_mask: np.ndarray | None = None,
) -> SpatialResult:
    """Create aligned visual evidence & connected-region detections in original coordinates."""
    h, w = original_rgb.shape[:2]
    if full_res_score_map.shape != (h, w):
        full_res_score_map = cv2.resize(
            full_res_score_map.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR
        )

    score_f32 = np.nan_to_num(
        full_res_score_map.astype(np.float32), nan=0.0, posinf=0.0, neginf=0.0
    )

    # Smooth score map mildly for clean visual heatmap presentation
    smooth = cv2.GaussianBlur(score_f32, (0, 0), sigmaX=max(w, h) * 0.003)

    eff_pixel_thr = float(pixel_threshold) if pixel_threshold is not None else float(threshold)
    raw_mask_bin = (smooth >= eff_pixel_thr).astype(np.uint8)
    if exclude_mask is not None and exclude_mask.shape == (h, w):
        raw_mask_bin[exclude_mask > 0] = 0
    raw_coverage = float(np.mean(raw_mask_bin))

    mask_sanity_warning = False
    mask_sanity_reason = ""
    area_reliable = True
    segmentation_mode = "calibrated_pixel_threshold" if pixel_threshold is not None else "threshold_mask"

    if raw_coverage > float(max_plausible_area_ratio):
        # Prevent full-frame mask collapse caused by global domain/lighting shift.
        # Isolate only relative local peak hotspots for visual review, and mark area unreliable.
        valid_scores = smooth[exclude_mask == 0] if (exclude_mask is not None and exclude_mask.shape == (h, w) and np.any(exclude_mask == 0)) else smooth
        med = float(np.median(valid_scores))
        mad = float(np.median(np.abs(valid_scores - med))) * 1.4826
        max_val = float(np.max(valid_scores))
        spread = max_val - med
        if spread < 1e-5:
            mask_bin = np.zeros((h, w), dtype=np.uint8)
            eff_pixel_thr = max_val + 1e-4
        else:
            # Cap fallback threshold below max_val so the local hotspot peak is isolated
            adaptive_delta = min(max(2.0 * mad, 0.35 * spread), 0.70 * spread)
            eff_pixel_thr = max(eff_pixel_thr, med + adaptive_delta)
            mask_bin = (smooth >= eff_pixel_thr).astype(np.uint8)
            if physical_burn_mask is not None and physical_burn_mask.shape == (h, w) and np.any(physical_burn_mask > 0):
                # When physical burn/charred damage is confirmed visually on a domain-shifted image,
                # prioritise the physical burn region over generic background texture peaks.
                mask_bin = (physical_burn_mask > 0).astype(np.uint8)
                smooth = np.where(mask_bin > 0, np.maximum(smooth, max_val * 1.05), smooth)
            if exclude_mask is not None and exclude_mask.shape == (h, w):
                mask_bin[exclude_mask > 0] = 0
        mask_sanity_warning = True
        area_reliable = False
        segmentation_mode = "adaptive_local_contrast_fallback"
        mask_sanity_reason = (
            f"Raw threshold mask covered {raw_coverage * 100.0:.1f}% of frame "
            f"(>{max_plausible_area_ratio * 100.0:.0f}% limit); switched to relative peak "
            "hotspot isolation. Affected area is unverified and requires human review."
        )
    else:
        mask_bin = raw_mask_bin

    # Normalize heatmap with baseline floor so domain-shifted images retain local contrast
    vmin = float(np.percentile(smooth, 5)) if mask_sanity_warning else 0.0
    scale_max = max(float(threshold) * 2.5, float(np.max(smooth)), vmin + 1e-4)
    norm_01 = np.clip((smooth - vmin) / max(scale_max - vmin, 1e-4), 0.0, 1.0)
    norm_u8 = (norm_01 * 255.0).astype(np.uint8)

    # Inferno colormap (perceptually uniform, industrial standard)
    heatmap_bgr = cv2.applyColorMap(norm_u8, cv2.COLORMAP_INFERNO)
    heatmap_rgb = cv2.cvtColor(heatmap_bgr, cv2.COLOR_BGR2RGB)

    # Connected-component analysis
    total_pixels = int(h * w)
    min_area = max(16, int(float(total_pixels) * min_region_area_ratio))
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask_bin, connectivity=8)

    filtered_mask_bin = np.zeros((h, w), dtype=np.uint8)
    regions: list[AnomalyRegion] = []
    region_label_ids: list[int] = []
    region_idx = 1
    anomalous_pixels = 0

    overlay = cv2.addWeighted(
        original_rgb.astype(np.uint8),
        1.0 - float(np.clip(overlay_opacity, 0.0, 1.0)),
        heatmap_rgb,
        float(np.clip(overlay_opacity, 0.0, 1.0)),
        0.0,
    )

    for label_id in range(1, num_labels):
        area = int(stats[label_id, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        comp_mask = labels == label_id
        filtered_mask_bin[comp_mask] = 1
        x = int(stats[label_id, cv2.CC_STAT_LEFT])
        y = int(stats[label_id, cv2.CC_STAT_TOP])
        bw = int(stats[label_id, cv2.CC_STAT_WIDTH])
        bh = int(stats[label_id, cv2.CC_STAT_HEIGHT])
        comp_scores = smooth[comp_mask]
        peak = float(np.max(comp_scores))
        mean = float(np.mean(comp_scores))
        anomalous_pixels += area

        regions.append(
            AnomalyRegion(
                region_id=region_idx,
                x=x,
                y=y,
                width=bw,
                height=bh,
                area_px=area,
                relative_area=round(area / float(total_pixels), 5),
                peak_score=round(peak, 4),
                mean_score=round(mean, 4),
            )
        )
        region_label_ids.append(label_id)
        # Draw crisp bounding box on overlay
        cv2.rectangle(overlay, (x, y), (x + bw, y + bh), (0, 255, 198), max(1, min(w, h) // 250))
        cv2.putText(
            overlay,
            f"R{region_idx}",
            (x, max(14, y - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            max(0.4, min(w, h) / 900.0),
            (0, 255, 198),
            max(1, min(w, h) // 400),
            cv2.LINE_AA,
        )
        region_idx += 1

    # Sort highest severity first and keep label_ids aligned
    paired = sorted(zip(regions, region_label_ids), key=lambda pair: pair[0].peak_score, reverse=True)
    regions = [p[0] for p in paired]
    region_label_ids = [p[1] for p in paired]
    mask_gray = filtered_mask_bin * 255
    affected_area_pct = round((anomalous_pixels / float(total_pixels)) * 100.0, 4)

    return SpatialResult(
        heatmap_rgb=heatmap_rgb,
        overlay_rgb=overlay,
        mask_gray=mask_gray,
        regions=regions,
        anomalous_area_ratio=round(anomalous_pixels / float(total_pixels), 5),
        marked_rgb=original_rgb.copy(),
        region_masks_labels=labels,
        region_label_ids=region_label_ids,
        valid_inspection_pixels=total_pixels,
        defective_mask_pixels=anomalous_pixels,
        mask_dimensions=(h, w),
        affected_area_pct=affected_area_pct,
        area_reliable=area_reliable,
        mask_sanity_warning=mask_sanity_warning,
        mask_sanity_reason=mask_sanity_reason,
        raw_mask_coverage_ratio=round(raw_coverage, 5),
        pixel_threshold_used=round(eff_pixel_thr, 4),
        segmentation_mode=segmentation_mode,
    )


def render_marked_inspection_image(
    original_rgb: np.ndarray,
    labels: np.ndarray | None,
    regions: list[AnomalyRegion],
    region_label_ids: list[int] | None,
    region_assessments: list[dict[str, Any]],
    excluded_markup_regions: list[dict[str, int]] | None = None,
) -> np.ndarray:
    """Render contour-based, category-color-coded defect markings onto the original photo."""
    h, w = original_rgb.shape[:2]
    canvas = original_rgb.astype(np.uint8).copy()
    fill_layer = canvas.copy()
    line_thick = max(2, min(w, h) // 250)
    font_scale = max(0.45, min(w, h) / 950.0)

    by_id = {int(ra["region_id"]): ra for ra in region_assessments}
    lbl_ids = region_label_ids or []

    for idx, reg in enumerate(regions):
        ra = by_id.get(reg.region_id, {})
        color_rgb = tuple(int(c) for c in ra.get("color_rgb", (248, 250, 252)))
        short_tag = str(ra.get("short_label", "Unclassified"))
        code = str(ra.get("region_code", f"R{reg.region_id:02d}"))

        if labels is not None and idx < len(lbl_ids):
            comp_mask = (labels == lbl_ids[idx]).astype(np.uint8)
            if np.any(comp_mask):
                fill_layer[comp_mask > 0] = color_rgb
                contours, _ = cv2.findContours(comp_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
                cv2.drawContours(canvas, contours, -1, color_rgb, line_thick, lineType=cv2.LINE_AA)

        label_text = f"{code}: {short_tag}"
        tx = max(4, reg.x)
        ty = max(18, reg.y - 6)
        (tw, th), _ = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        cv2.rectangle(canvas, (tx - 2, ty - th - 4), (tx + tw + 4, ty + 3), (15, 23, 42), -1)
        cv2.putText(
            canvas,
            label_text,
            (tx + 1, ty - 1),
            cv2.FONT_HERSHEY_SIMPLEX,
            font_scale,
            color_rgb,
            1,
            cv2.LINE_AA,
        )

    # Blend translucent category fill ONLY inside segmented defect pixels
    out = cv2.addWeighted(canvas, 0.72, fill_layer, 0.28, 0.0)

    # Mark excluded digital annotations so inspectors see why they were not flagged as defects
    for mk in excluded_markup_regions or []:
        mx, my, mw, mh = int(mk["x"]), int(mk["y"]), int(mk["width"]), int(mk["height"])
        cv2.rectangle(out, (mx, my), (mx + mw, my + mh), (148, 163, 184), max(1, line_thick // 2))
        cv2.putText(
            out,
            "MARKUP EXCLUDED",
            (mx, max(16, my - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            max(0.4, font_scale * 0.85),
            (203, 213, 225),
            1,
            cv2.LINE_AA,
        )
    return out


def render_classified_defect_overlay(
    original_rgb: np.ndarray,
    binary_mask_full: np.ndarray,
    classified_regions: list[dict[str, Any]],
    excluded_markup_regions: list[dict[str, int]] | None = None,
) -> np.ndarray:
    """Render polygon-contour, category-color-coded classified defect overlay on original photo."""
    h, w = original_rgb.shape[:2]
    canvas = original_rgb.astype(np.uint8).copy()
    fill_layer = canvas.copy()
    line_thick = max(2, min(w, h) // 250)
    font_scale = max(0.45, min(w, h) / 950.0)
    mask_bin = (binary_mask_full > 0).astype(np.uint8)

    for reg in classified_regions:
        color_rgb = tuple(int(c) for c in reg.get("color_rgb", (248, 250, 252)))
        short_tag = str(reg.get("short_label", "Unclassified"))
        code = str(reg.get("region_code", f"D{reg.get('region_id', 1):02d}"))
        conf = float(reg.get("classification_confidence", 0.0))
        x, y, bw, bh = int(reg["x"]), int(reg["y"]), int(reg["width"]), int(reg["height"])
        x0, y0, x1, y1 = max(0, x), max(0, y), min(w, x + bw), min(h, y + bh)

        # Fill segmented pixels inside region box
        sub_mask = np.zeros((h, w), dtype=np.uint8)
        sub_mask[y0:y1, x0:x1] = mask_bin[y0:y1, x0:x1]
        if np.any(sub_mask):
            fill_layer[sub_mask > 0] = color_rgb
            contours, _ = cv2.findContours(sub_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            cv2.drawContours(canvas, contours, -1, color_rgb, line_thick, lineType=cv2.LINE_AA)
        else:
            cv2.rectangle(canvas, (x0, y0), (x1, y1), color_rgb, line_thick)

        label_text = (
            f"{code}: {short_tag} ({conf * 100:.0f}%)"
            if str(reg.get("category_key", "")) != "unclassified"
            else f"{code}: {short_tag}"
        )
        tx = max(4, x0)
        ty = max(18, y0 - 6)
        (tw, th), _ = cv2.getTextSize(label_text, cv2.FONT_HERSHEY_SIMPLEX, font_scale, 1)
        cv2.rectangle(canvas, (tx - 2, ty - th - 4), (tx + tw + 4, ty + 3), (15, 23, 42), -1)
        cv2.putText(
            canvas, label_text, (tx + 1, ty - 1), cv2.FONT_HERSHEY_SIMPLEX, font_scale, color_rgb, 1, cv2.LINE_AA
        )

    out = cv2.addWeighted(canvas, 0.72, fill_layer, 0.28, 0.0)
    for mk in excluded_markup_regions or []:
        mx, my, mw, mh = int(mk["x"]), int(mk["y"]), int(mk["width"]), int(mk["height"])
        cv2.rectangle(out, (mx, my), (mx + mw, my + mh), (148, 163, 184), max(1, line_thick // 2))
        cv2.putText(
            out,
            "MARKUP EXCLUDED",
            (mx, max(16, my - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            max(0.4, font_scale * 0.85),
            (203, 213, 225),
            1,
            cv2.LINE_AA,
        )
    return out
