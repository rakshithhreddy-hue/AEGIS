"""EXPERIMENTAL — Structural Component-Layout Anomaly Checker (AEGIS-REQ-14).

Explicitly separated from texture-based patch detectors (PaDiM-lite / PatchCore-lite).
Compares foreground connected components (count, total area ratio, normalized centroid
positions, and aspect ratios) between normal-reference images and a query image to flag:
- Missing components
- Extra components
- Displaced components
- Severe structural area/geometry deviations

NOTE: This module is EXPERIMENTAL and assumes controlled foreground/background contrast.
It does NOT perform semantic or logical constraint reasoning (e.g., wrong cable routing).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class StructuralComponent:
    x: int
    y: int
    width: int
    height: int
    area_ratio: float
    cx_norm: float
    cy_norm: float
    aspect_ratio: float


@dataclass(frozen=True)
class StructuralCheckResult:
    status: str  # "normal" | "structural_anomaly"
    experimental: bool
    expected_count: int
    observed_count: int
    violations: list[str]
    area_delta_ratio: float
    max_centroid_shift: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def extract_components(
    rgb_array: np.ndarray,
    min_area_ratio: float = 0.005,
    fg_mode: str = "auto",
) -> list[StructuralComponent]:
    """Segment foreground connected components using deterministic Otsu thresholding."""
    if rgb_array.ndim != 3 or rgb_array.shape[2] != 3 or rgb_array.size == 0:
        raise ValueError(f"Expected non-empty HxWx3 RGB array, got shape {rgb_array.shape}.")
    if fg_mode not in ("auto", "dark", "bright"):
        raise ValueError(f"Unsupported fg_mode '{fg_mode}'. Use 'auto', 'dark', or 'bright'.")
    gray = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # Assume background occupies majority of image border pixels in auto mode.
    if fg_mode == "auto":
        border = np.concatenate([thresh[0, :], thresh[-1, :], thresh[:, 0], thresh[:, -1]])
        if float(np.mean(border)) > 127.0:
            thresh = cv2.bitwise_not(thresh)
    elif fg_mode == "dark":
        thresh = cv2.bitwise_not(thresh)

    h, w = gray.shape[:2]
    total = float(h * w)
    min_area = max(16, int(total * min_area_ratio))
    num_labels, _, stats, centroids = cv2.connectedComponentsWithStats(thresh, connectivity=8)

    comps: list[StructuralComponent] = []
    for idx in range(1, num_labels):
        area = int(stats[idx, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        x = int(stats[idx, cv2.CC_STAT_LEFT])
        y = int(stats[idx, cv2.CC_STAT_TOP])
        bw = int(stats[idx, cv2.CC_STAT_WIDTH])
        bh = int(stats[idx, cv2.CC_STAT_HEIGHT])
        cx, cy = float(centroids[idx, 0]), float(centroids[idx, 1])
        comps.append(
            StructuralComponent(
                x=x,
                y=y,
                width=bw,
                height=bh,
                area_ratio=area / total,
                cx_norm=cx / max(w, 1),
                cy_norm=cy / max(h, 1),
                aspect_ratio=bw / max(bh, 1),
            )
        )
    comps.sort(key=lambda c: (round(c.cy_norm, 2), round(c.cx_norm, 2)))
    return comps


class StructuralLayoutChecker:
    """Fits expected component layout statistics from normal references."""

    def __init__(
        self,
        min_area_ratio: float = 0.005,
        max_centroid_shift: float = 0.08,
        max_area_delta_ratio: float = 0.25,
        fg_mode: str = "auto",
    ) -> None:
        self.min_area_ratio = min_area_ratio
        self.max_centroid_shift = max_centroid_shift
        self.max_area_delta_ratio = max_area_delta_ratio
        self.fg_mode = fg_mode
        self.fitted = False
        self.expected_count = 0
        self.ref_total_area = 0.0
        self.ref_centroids: list[tuple[float, float]] = []

    def fit(self, normal_images: list[np.ndarray]) -> dict[str, Any]:
        if not normal_images:
            raise ValueError("StructuralLayoutChecker requires at least 1 normal image.")
        all_comps = [
            extract_components(img, self.min_area_ratio, fg_mode=self.fg_mode)
            for img in normal_images
        ]
        counts = [len(cs) for cs in all_comps]
        self.expected_count = round(float(np.median(counts)))
        areas = [sum(c.area_ratio for c in cs) for cs in all_comps]
        self.ref_total_area = float(np.median(areas))

        matched = [cs for cs in all_comps if len(cs) == self.expected_count]
        if matched and self.expected_count > 0:
            self.ref_centroids = []
            for idx in range(self.expected_count):
                mx = float(np.median([cs[idx].cx_norm for cs in matched]))
                my = float(np.median([cs[idx].cy_norm for cs in matched]))
                self.ref_centroids.append((mx, my))
        else:
            self.ref_centroids = []
        self.fitted = True
        return {
            "experimental": True,
            "expected_count": self.expected_count,
            "ref_total_area": round(self.ref_total_area, 5),
            "reference_images": len(normal_images),
        }

    def check(self, query_image: np.ndarray) -> StructuralCheckResult:
        if not self.fitted:
            raise RuntimeError("StructuralLayoutChecker must be fitted before check().")
        comps = extract_components(query_image, self.min_area_ratio, fg_mode=self.fg_mode)
        violations: list[str] = []

        if len(comps) < self.expected_count:
            violations.append(
                f"missing_component: expected {self.expected_count}, observed {len(comps)}"
            )
        elif len(comps) > self.expected_count:
            violations.append(
                f"extra_component: expected {self.expected_count}, observed {len(comps)}"
            )

        q_area = sum(c.area_ratio for c in comps)
        area_delta = (
            abs(q_area - self.ref_total_area) / max(self.ref_total_area, 1e-6)
            if self.ref_total_area > 0
            else 0.0
        )
        if area_delta > self.max_area_delta_ratio:
            violations.append(
                f"area_deviation: delta={area_delta:.3f} > {self.max_area_delta_ratio:.3f}"
            )

        max_shift = 0.0
        if self.ref_centroids and len(comps) == self.expected_count:
            for (rx, ry), comp in zip(self.ref_centroids, comps, strict=True):
                shift = float(np.hypot(comp.cx_norm - rx, comp.cy_norm - ry))
                max_shift = max(max_shift, shift)
            if max_shift > self.max_centroid_shift:
                violations.append(
                    f"displaced_component: max_shift={max_shift:.3f} > {self.max_centroid_shift:.3f}"
                )

        if self.expected_count > 0 and len(comps) == 0:
            violations.append("empty_foreground: no components detected")

        return StructuralCheckResult(
            status="structural_anomaly" if violations else "normal",
            experimental=True,
            expected_count=self.expected_count,
            observed_count=len(comps),
            violations=violations,
            area_delta_ratio=round(area_delta, 4),
            max_centroid_shift=round(max_shift, 4),
        )


def annotate_structural_evidence(
    rgb_array: np.ndarray,
    components: list[StructuralComponent],
    result: StructuralCheckResult,
) -> np.ndarray:
    """Render bounding boxes and violation banner on a copy of `rgb_array`."""
    canvas = rgb_array.copy()
    box_color = (248, 113, 113) if result.status == "structural_anomaly" else (52, 211, 153)
    for idx, comp in enumerate(components, start=1):
        cv2.rectangle(
            canvas,
            (comp.x, comp.y),
            (comp.x + comp.width, comp.y + comp.height),
            box_color,
            2,
        )
        cv2.putText(
            canvas,
            f"C{idx}",
            (comp.x, max(14, comp.y - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            box_color,
            1,
            cv2.LINE_AA,
        )
    return canvas
