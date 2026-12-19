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


def generate_spatial_evidence(
    original_rgb: np.ndarray,
    full_res_score_map: np.ndarray,
    threshold: float,
    overlay_opacity: float = 0.45,
    min_region_area_ratio: float = 0.0008,
) -> SpatialResult:
    """Create aligned visual evidence & connected-region detections in original coordinates."""
    h, w = original_rgb.shape[:2]
    if full_res_score_map.shape != (h, w):
        full_res_score_map = cv2.resize(
            full_res_score_map.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR
        )

    # Smooth score map mildly for clean visual heatmap presentation
    smooth = cv2.GaussianBlur(full_res_score_map.astype(np.float32), (0, 0), sigmaX=max(w, h) * 0.01)

    # Normalize relative to threshold so color scale reflects anomaly severity consistently
    scale_max = max(float(threshold) * 1.8, float(np.max(smooth)), 1e-4)
    norm_01 = np.clip(smooth / scale_max, 0.0, 1.0)
    norm_u8 = (norm_01 * 255.0).astype(np.uint8)

    # Inferno colormap (perceptually uniform, industrial standard)
    heatmap_bgr = cv2.applyColorMap(norm_u8, cv2.COLORMAP_INFERNO)
    heatmap_rgb = cv2.cvtColor(heatmap_bgr, cv2.COLOR_BGR2RGB)

    # Binary mask strictly above configured threshold
    mask_bin = (smooth >= float(threshold)).astype(np.uint8)
    mask_gray = mask_bin * 255

    # Connected-component analysis
    total_pixels = float(h * w)
    min_area = max(16, int(total_pixels * min_region_area_ratio))
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(mask_bin, connectivity=8)

    regions: list[AnomalyRegion] = []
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
        x = int(stats[label_id, cv2.CC_STAT_LEFT])
        y = int(stats[label_id, cv2.CC_STAT_TOP])
        bw = int(stats[label_id, cv2.CC_STAT_WIDTH])
        bh = int(stats[label_id, cv2.CC_STAT_HEIGHT])
        comp_scores = smooth[labels == label_id]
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
                relative_area=round(area / total_pixels, 5),
                peak_score=round(peak, 4),
                mean_score=round(mean, 4),
            )
        )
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

    # Sort highest severity first
    regions.sort(key=lambda r: r.peak_score, reverse=True)

    return SpatialResult(
        heatmap_rgb=heatmap_rgb,
        overlay_rgb=overlay,
        mask_gray=mask_gray,
        regions=regions,
        anomalous_area_ratio=round(anomalous_pixels / total_pixels, 5),
    )
