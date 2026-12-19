"""Section 12 — Image Preprocessing Engine.

Provides aspect-ratio-preserving letterbox resize and exact inverse coordinate
mapping so anomaly score maps generated at model resolution align accurately
with original full-resolution image coordinates.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class TransformMeta:
    """Tracks every spatial transformation for exact inverse mapping."""

    orig_width: int
    orig_height: int
    target_size: int
    resized_width: int
    resized_height: int
    pad_left: int
    pad_top: int
    scale: float
    version: str = "letterbox_v1"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def preprocess_image(
    rgb_array: np.ndarray,
    target_size: int = 256,
    pad_value: int = 114,
) -> tuple[np.ndarray, TransformMeta]:
    """Aspect-ratio-preserving letterbox resize to `(target_size, target_size)`."""
    if target_size < 32 or target_size > 1024:
        raise ValueError(f"target_size must be between 32 and 1024, got {target_size}.")

    orig_h, orig_w = rgb_array.shape[:2]
    scale = min(target_size / orig_w, target_size / orig_h)
    new_w = max(1, round(orig_w * scale))
    new_h = max(1, round(orig_h * scale))

    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR
    resized = cv2.resize(rgb_array, (new_w, new_h), interpolation=interp)

    pad_left = (target_size - new_w) // 2
    pad_top = (target_size - new_h) // 2
    pad_right = target_size - new_w - pad_left
    pad_bottom = target_size - new_h - pad_top

    canvas = cv2.copyMakeBorder(
        resized,
        pad_top,
        pad_bottom,
        pad_left,
        pad_right,
        borderType=cv2.BORDER_CONSTANT,
        value=(pad_value, pad_value, pad_value),
    )

    meta = TransformMeta(
        orig_width=orig_w,
        orig_height=orig_h,
        target_size=target_size,
        resized_width=new_w,
        resized_height=new_h,
        pad_left=pad_left,
        pad_top=pad_top,
        scale=scale,
    )
    return canvas, meta


def inverse_map_score_map(score_map: np.ndarray, meta: TransformMeta) -> np.ndarray:
    """Map a `(H_m, W_m)` anomaly score map back to original `(orig_height, orig_width)`."""
    # First upscale to the letterboxed target canvas resolution.
    canvas_map = cv2.resize(
        score_map.astype(np.float32),
        (meta.target_size, meta.target_size),
        interpolation=cv2.INTER_LINEAR,
    )
    # Remove letterbox padding to recover the valid resized content region.
    y1 = meta.pad_top
    y2 = meta.pad_top + meta.resized_height
    x1 = meta.pad_left
    x2 = meta.pad_left + meta.resized_width
    cropped = canvas_map[y1:y2, x1:x2]

    # Map cleanly back to original image dimensions.
    restored = cv2.resize(
        cropped,
        (meta.orig_width, meta.orig_height),
        interpolation=cv2.INTER_LINEAR,
    )
    if not np.all(np.isfinite(restored)):
        restored = np.nan_to_num(restored, nan=0.0, posinf=0.0, neginf=0.0)
    return restored
