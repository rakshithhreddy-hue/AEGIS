"""EXPERIMENTAL — Lightweight Open-World Novelty & Disagreement Engine (AEGIS-REQ-15).

Reuses existing CPU-friendly embeddings (MultiScaleTextureExtractor or cached
MobileNetV3-Small) without downloading any heavyweight vision-language models.

Computes:
- Global embedding centroid cosine/L2 distance (domain-shift / OOD indicator)
- Nearest-neighbor novelty ratio vs leave-one-out normal reference distances
- Multi-model disagreement flag when two detectors produce conflicting decisions

NOTE: EXPERIMENTAL. Does NOT claim universal zero-shot or open-world detection.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np


@dataclass(frozen=True)
class NoveltyResult:
    experimental: bool
    is_novel: bool
    l2_distance_to_centroid: float
    nn_distance: float
    novelty_ratio: float
    threshold_ratio: float
    basis: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _global_embedding(patch_tensor: np.ndarray) -> np.ndarray:
    arr = np.asarray(patch_tensor, dtype=np.float32)
    if arr.ndim != 3 or arr.size == 0:
        raise ValueError(f"Expected non-empty (H, W, D) patch tensor, got {arr.shape}.")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Patch tensor contains non-finite (NaN/Inf) values.")
    # Concatenate mean and std pooling over spatial patches for compact global descriptor.
    mean_v = np.mean(arr, axis=(0, 1))
    std_v = np.std(arr, axis=(0, 1))
    vec = np.concatenate([mean_v, std_v]).astype(np.float32)
    return vec


class LightweightNoveltyDetector:
    """Distribution-shift / OOD indicator over existing patch feature tensors."""

    def __init__(self, novelty_ratio_threshold: float = 2.0) -> None:
        if novelty_ratio_threshold <= 0.0:
            raise ValueError("novelty_ratio_threshold must be > 0.")
        self.novelty_ratio_threshold = float(novelty_ratio_threshold)
        self.fitted = False
        self._refs: np.ndarray | None = None
        self._centroid: np.ndarray | None = None
        self._baseline_nn: float = 1.0

    def fit(self, normal_patch_tensors: list[np.ndarray]) -> dict[str, Any]:
        if len(normal_patch_tensors) < 2:
            raise ValueError("LightweightNoveltyDetector requires at least 2 normal tensors.")
        embs = np.stack([_global_embedding(t) for t in normal_patch_tensors], axis=0)
        self._refs = embs
        self._centroid = np.mean(embs, axis=0)

        # Leave-one-out nearest-neighbor distance baseline among normal references.
        dists = []
        for i in range(embs.shape[0]):
            others = np.delete(embs, i, axis=0)
            d = np.linalg.norm(others - embs[i], axis=1)
            dists.append(float(np.min(d)))
        self._baseline_nn = max(float(np.median(dists)), 1e-4)
        self.fitted = True
        return {
            "experimental": True,
            "reference_count": int(embs.shape[0]),
            "embedding_dim": int(embs.shape[1]),
            "baseline_nn_distance": round(self._baseline_nn, 4),
        }

    def score(self, query_patch_tensor: np.ndarray) -> NoveltyResult:
        if not self.fitted or self._refs is None or self._centroid is None:
            raise RuntimeError("LightweightNoveltyDetector must be fitted before score().")
        q = _global_embedding(query_patch_tensor)
        c_dist = float(np.linalg.norm(q - self._centroid))
        nn_dist = float(np.min(np.linalg.norm(self._refs - q, axis=1)))
        ratio = nn_dist / self._baseline_nn
        return NoveltyResult(
            experimental=True,
            is_novel=bool(ratio >= self.novelty_ratio_threshold),
            l2_distance_to_centroid=round(c_dist, 4),
            nn_distance=round(nn_dist, 4),
            novelty_ratio=round(ratio, 4),
            threshold_ratio=self.novelty_ratio_threshold,
            basis="loo_nn_distance_ratio_v1",
        )


def assess_model_disagreement(decisions: list[bool]) -> dict[str, Any]:
    """Flag uncertainty when multiple detectors disagree on the same image."""
    if not decisions:
        raise ValueError("decisions must be non-empty.")
    pos = sum(1 for d in decisions if d)
    neg = len(decisions) - pos
    disagree = pos > 0 and neg > 0
    return {
        "detector_count": len(decisions),
        "positive_votes": pos,
        "negative_votes": neg,
        "disagreement": disagree,
        "recommended_action": "human_review" if disagree else "consensus",
    }
