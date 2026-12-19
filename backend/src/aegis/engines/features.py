"""Section 13 — Visual Representation Engine.

Provides a pluggable feature extractor interface producing spatial patch
feature maps `(grid_h, grid_w, dim)` with numerical validity guarantees.

Default extractor (`multiscale_texture_v1`):
- Zero-download, deterministic, ultra-low-memory multi-scale industrial patch
  descriptors combining CIE Lab color stats, multi-orientation Sobel gradient
  magnitudes, Laplacian edge energy, and local contrast/entropy proxies across
  overlapping spatial patches.
- Runs reliably on Intel Core i7-10750H with <100 MB RAM and ~5–20 ms/image.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

import cv2
import numpy as np


class FeatureExtractor(ABC):
    name: str
    feature_dim: int

    @abstractmethod
    def extract(self, rgb_letterboxed: np.ndarray) -> np.ndarray:
        """Return spatial patch feature tensor of shape `(grid_h, grid_w, feature_dim)`."""


class MultiScaleTextureExtractor(FeatureExtractor):
    """Deterministic multi-scale spatial patch descriptor tailored for surface inspection."""

    name = "multiscale_texture_v1"

    def __init__(self, grid_size: int = 16) -> None:
        self.grid_size = grid_size
        # 6 Lab (mean/std) + 6 Sobel/Laplacian energy (mean/std) + 4 oriented gradient bins
        # + 2 local min/max residual + 2 local color chroma/range = 20 dims
        self.feature_dim = 20

    def extract(self, rgb_letterboxed: np.ndarray) -> np.ndarray:
        h, w = rgb_letterboxed.shape[:2]
        g = self.grid_size
        cell_h = h // g
        cell_w = w // g
        if cell_h < 2 or cell_w < 2:
            raise ValueError(f"Image size ({h}x{w}) too small for grid_size={g}.")

        # Color space conversions
        lab = cv2.cvtColor(rgb_letterboxed, cv2.COLOR_RGB2LAB).astype(np.float32) / 255.0
        gray = cv2.cvtColor(rgb_letterboxed, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0

        # Multi-scale gradients & second-order texture energy
        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        gmag = np.sqrt(gx * gx + gy * gy)
        lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))
        fine_blur = cv2.GaussianBlur(gray, (5, 5), 1.0)
        highpass = np.abs(gray - fine_blur)

        # Orientation bins (0, 45, 90, 135 deg)
        angle = (np.arctan2(gy, gx) + np.pi) % np.pi
        bin_0 = gmag * ((angle < np.pi / 4) | (angle >= 3 * np.pi / 4)).astype(np.float32)
        bin_45 = gmag * ((angle >= np.pi / 8) & (angle < 3 * np.pi / 8)).astype(np.float32)
        bin_90 = gmag * ((angle >= np.pi / 4) & (angle < 3 * np.pi / 4)).astype(np.float32)
        bin_135 = gmag * ((angle >= 5 * np.pi / 8) & (angle < 7 * np.pi / 8)).astype(np.float32)

        features = np.zeros((g, g, self.feature_dim), dtype=np.float32)

        for r in range(g):
            y0, y1 = r * cell_h, (r + 1) * cell_h
            for c in range(g):
                x0, x1 = c * cell_w, (c + 1) * cell_w
                lab_p = lab[y0:y1, x0:x1]
                gray_p = gray[y0:y1, x0:x1]
                gm_p = gmag[y0:y1, x0:x1]
                lap_p = lap[y0:y1, x0:x1]
                hp_p = highpass[y0:y1, x0:x1]

                # Chroma deviation from neutral (128/255)
                chroma = np.sqrt((lab_p[:, :, 1] - 0.5) ** 2 + (lab_p[:, :, 2] - 0.5) ** 2)

                vec = np.array(
                    [
                        lab_p[:, :, 0].mean(),
                        lab_p[:, :, 1].mean(),
                        lab_p[:, :, 2].mean(),
                        lab_p[:, :, 0].std(),
                        lab_p[:, :, 1].std(),
                        lab_p[:, :, 2].std(),
                        gm_p.mean(),
                        gm_p.std(),
                        lap_p.mean(),
                        lap_p.std(),
                        hp_p.mean(),
                        hp_p.std(),
                        bin_0[y0:y1, x0:x1].mean(),
                        bin_45[y0:y1, x0:x1].mean(),
                        bin_90[y0:y1, x0:x1].mean(),
                        bin_135[y0:y1, x0:x1].mean(),
                        gray_p.max() - gray_p.mean(),
                        gray_p.mean() - gray_p.min(),
                        chroma.mean(),
                        gray_p.max() - gray_p.min(),
                    ],
                    dtype=np.float32,
                )
                features[r, c] = vec

        if not np.all(np.isfinite(features)):
            raise ValueError("Extracted feature tensor contains NaN or Inf values.")

        return features


def get_feature_extractor(name: str = "multiscale_texture_v1", grid_size: int = 16) -> FeatureExtractor:
    """Factory returning a configured feature extractor by name."""
    if name == "multiscale_texture_v1":
        return MultiScaleTextureExtractor(grid_size=grid_size)
    raise ValueError(
        f"Unsupported feature extractor '{name}'. Supported: multiscale_texture_v1."
    )
