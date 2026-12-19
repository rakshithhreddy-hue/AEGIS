"""Section 11 — Image Quality Intelligence Engine.

Measures blur (Laplacian variance), exposure/illumination, contrast (RMS std),
high-frequency noise estimate, saturation/clipping ratios, and resolution.
Evaluates configurable gating rules and produces actionable warnings,
rejection reasons, and acquisition recommendations.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class QualityConfig:
    min_laplacian_var: float = 18.0
    min_brightness: float = 20.0
    max_brightness: float = 238.0
    min_contrast: float = 10.0
    max_clipping_ratio: float = 0.25
    max_noise_sigma: float = 35.0
    min_short_edge: int = 64
    block_on_fail: bool = True


@dataclass
class QualityReport:
    passed: bool
    metrics: dict[str, float]
    warnings: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _estimate_noise_sigma(gray: np.ndarray) -> float:
    """Fast Immerkaer-style Laplacian noise estimator on grayscale float image."""
    h, w = gray.shape
    if h < 5 or w < 5:
        return 0.0
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
    conv = cv2.filter2D(gray.astype(np.float32), cv2.CV_32F, kernel)
    sigma = float(np.sum(np.abs(conv)) * np.sqrt(0.5 * np.pi) / (6.0 * (w - 2) * (h - 2)))
    return sigma


def assess_image_quality(
    rgb_array: np.ndarray,
    config: QualityConfig | None = None,
) -> QualityReport:
    """Compute objective image quality metrics and evaluate gating rules."""
    cfg = config or QualityConfig()
    h, w = rgb_array.shape[:2]
    gray = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2GRAY)

    # Blur (defocus / motion proxy via Laplacian variance)
    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())

    # Illumination / Exposure / Contrast
    mean_brightness = float(np.mean(gray))
    contrast_std = float(np.std(gray))
    low_clip_ratio = float(np.mean(gray <= 3))
    high_clip_ratio = float(np.mean(gray >= 252))
    clipping_ratio = low_clip_ratio + high_clip_ratio

    # Saturation in HSV space
    hsv = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2HSV)
    mean_saturation = float(np.mean(hsv[:, :, 1]))

    # High-frequency noise estimate
    noise_sigma = _estimate_noise_sigma(gray)

    # Aspect ratio & resolution
    short_edge = float(min(w, h))

    warnings: list[str] = []
    reasons: list[str] = []
    recommendations: list[str] = []

    if short_edge < cfg.min_short_edge:
        reasons.append(f"Low resolution: short edge {int(short_edge)}px < {cfg.min_short_edge}px.")
        recommendations.append("Capture a higher-resolution image or move the camera closer to the part.")

    if laplacian_var < cfg.min_laplacian_var:
        reasons.append(f"Severe blur detected (sharpness variance={laplacian_var:.1f} < {cfg.min_laplacian_var}).")
        recommendations.append("Check lens focus, reduce camera motion, or increase shutter speed.")
    elif laplacian_var < cfg.min_laplacian_var * 2.5:
        warnings.append(f"Moderate softness detected (sharpness variance={laplacian_var:.1f}).")

    if mean_brightness < cfg.min_brightness:
        reasons.append(f"Severe underexposure (mean luminance={mean_brightness:.1f} < {cfg.min_brightness}).")
        recommendations.append("Increase illumination or exposure time.")
    elif mean_brightness > cfg.max_brightness:
        reasons.append(f"Severe overexposure (mean luminance={mean_brightness:.1f} > {cfg.max_brightness}).")
        recommendations.append("Reduce illumination, glare, or exposure time.")

    if contrast_std < cfg.min_contrast:
        reasons.append(f"Very low contrast (luminance std={contrast_std:.1f} < {cfg.min_contrast}).")
        recommendations.append("Improve lighting angle to increase surface contrast.")

    if clipping_ratio > cfg.max_clipping_ratio:
        warnings.append(f"High intensity clipping ({clipping_ratio * 100:.1f}% saturated/black pixels).")
        recommendations.append("Adjust exposure or use diffused lighting to reduce highlights/shadows.")

    if noise_sigma > cfg.max_noise_sigma:
        warnings.append(f"Elevated image noise (estimated sigma={noise_sigma:.1f}).")
        recommendations.append("Lower sensor ISO/gain or improve lighting to boost SNR.")

    metrics = {
        "sharpness_laplacian_var": round(laplacian_var, 3),
        "mean_brightness": round(mean_brightness, 3),
        "contrast_std": round(contrast_std, 3),
        "low_clip_ratio": round(low_clip_ratio, 4),
        "high_clip_ratio": round(high_clip_ratio, 4),
        "clipping_ratio": round(clipping_ratio, 4),
        "mean_saturation": round(mean_saturation, 3),
        "noise_sigma": round(noise_sigma, 3),
        "width": float(w),
        "height": float(h),
    }

    return QualityReport(
        passed=(len(reasons) == 0),
        metrics=metrics,
        warnings=warnings,
        rejection_reasons=reasons,
        recommendations=list(dict.fromkeys(recommendations)),
    )
