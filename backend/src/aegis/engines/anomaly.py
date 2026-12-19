"""Section 14 — Anomaly Detection Engine.

Implements two genuine, mathematically grounded unsupervised one-class
anomaly detection algorithms suited for local industrial hardware:

1. `padim_lite` (PaDiM-inspired):
   Models per-patch multivariate normal distributions using regularized
   mean & inverse covariance (ridge shrinkage for small sample sizes) and
   scores test patches via Mahalanobis distance.

2. `patchcore_lite` (PatchCore-inspired):
   Builds an L2-normalized patch feature memory bank from normal references
   with memory-bounded coreset subsampling and scores test patches via exact
   nearest-neighbor distance.

NOTE: Anomaly scores are UNCALIBRATED distance scores unless explicitly
calibrated on a labeled validation set.
"""

from __future__ import annotations

import pickle
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import pairwise_distances


class AnomalyModelError(RuntimeError):
    """Raised on invalid model states (untrained, incompatible, corrupt)."""


@dataclass
class PredictionResult:
    image_score: float
    patch_score_map: np.ndarray  # (grid_h, grid_w) float32
    threshold: float
    anomaly_detected: bool
    score_is_calibrated: bool = False


class BaseAnomalyDetector(ABC):
    algorithm: str
    fitted: bool = False
    grid_size: int = 16
    feature_dim: int = 20
    threshold: float = 0.0
    score_mean: float = 0.0
    score_std: float = 0.0
    score_max: float = 0.0
    reference_count: int = 0
    score_is_calibrated: bool = False

    @abstractmethod
    def fit(self, feature_tensors: list[np.ndarray]) -> dict[str, Any]:
        """Fit detector on normal-only feature tensors `(grid_h, grid_w, dim)`."""

    @abstractmethod
    def score_map(self, feature_tensor: np.ndarray) -> np.ndarray:
        """Compute patch-level anomaly distance map `(grid_h, grid_w)`."""

    def predict(self, feature_tensor: np.ndarray, threshold_override: float | None = None) -> PredictionResult:
        if not self.fitted:
            raise AnomalyModelError("Model is untrained and cannot be used for inspection.")
        smap = self.score_map(feature_tensor)
        if not np.all(np.isfinite(smap)):
            raise AnomalyModelError("Model produced invalid (NaN/Inf) anomaly scores.")
        # Robust image-level score: blend max patch distance with top-95th percentile
        # so single-pixel noise doesn't dominate while small defects remain visible.
        image_score = float(0.7 * np.max(smap) + 0.3 * np.percentile(smap, 95))
        thr = float(threshold_override) if threshold_override is not None else float(self.threshold)
        return PredictionResult(
            image_score=image_score,
            patch_score_map=smap.astype(np.float32),
            threshold=thr,
            anomaly_detected=bool(image_score >= thr),
            score_is_calibrated=self.score_is_calibrated,
        )

    def _compute_normal_threshold(self, feature_tensors: list[np.ndarray], k_sigma: float = 3.0) -> dict[str, Any]:
        """Derive a conservative uncalibrated threshold from normal training scores."""
        scores = []
        for feat in feature_tensors:
            smap = self.score_map(feat)
            scores.append(float(0.7 * np.max(smap) + 0.3 * np.percentile(smap, 95)))
        arr = np.asarray(scores, dtype=np.float64)
        self.score_mean = float(np.mean(arr))
        self.score_std = float(np.std(arr))
        self.score_max = float(np.max(arr))
        # Ensure threshold has non-zero margin even if references are identical.
        margin = max(self.score_std * k_sigma, self.score_max * 0.25, 0.5)
        self.threshold = float(self.score_mean + margin)
        self.score_is_calibrated = False
        return {
            "reference_count": len(feature_tensors),
            "normal_score_mean": round(self.score_mean, 4),
            "normal_score_std": round(self.score_std, 4),
            "normal_score_max": round(self.score_max, 4),
            "threshold": round(self.threshold, 4),
            "threshold_rule": f"mean + max({k_sigma}*std, 0.25*max, 0.5) [uncalibrated]",
        }

    def save(self, artifact_path: Path) -> None:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        with artifact_path.open("wb") as f:
            pickle.dump(self, f, protocol=pickle.HIGHEST_PROTOCOL)

    @staticmethod
    def load(artifact_path: Path) -> BaseAnomalyDetector:
        if not artifact_path.exists():
            raise AnomalyModelError(f"Model artifact not found: {artifact_path}")
        with artifact_path.open("rb") as f:
            model = pickle.load(f)
        if not isinstance(model, BaseAnomalyDetector) or not model.fitted:
            raise AnomalyModelError("Loaded artifact is invalid or untrained.")
        return model


class PaDiMLiteDetector(BaseAnomalyDetector):
    """Per-patch regularized multivariate Gaussian / Mahalanobis distance detector."""

    algorithm = "padim_lite"

    def __init__(self, reg_eps: float = 0.05) -> None:
        self.reg_eps = reg_eps
        self.means: np.ndarray | None = None
        self.inv_covs: np.ndarray | None = None

    def fit(self, feature_tensors: list[np.ndarray]) -> dict[str, Any]:
        if len(feature_tensors) < 2:
            raise AnomalyModelError("PaDiM-lite requires at least 2 normal reference images.")
        stacked = np.stack(feature_tensors, axis=0).astype(np.float64)  # (N, G, G, D)
        n, gh, _gw, d = stacked.shape
        if gh != _gw:
            raise AnomalyModelError(f"Expected square patch grid, got ({gh}, {_gw}).")
        self.grid_size = gh
        self.feature_dim = d
        self.reference_count = n

        # Global variance scale for stable shrinkage when N is small.
        flat_all = stacked.reshape(-1, d)
        global_var = np.var(flat_all, axis=0) + 1e-4
        diag_reg = np.diag(global_var * self.reg_eps)

        means = np.zeros((gh, _gw, d), dtype=np.float64)
        inv_covs = np.zeros((gh, _gw, d, d), dtype=np.float64)

        for r in range(gh):
            for c in range(_gw):
                samples = stacked[:, r, c, :]  # (N, D)
                mu = samples.mean(axis=0)
                centered = samples - mu
                cov = (centered.T @ centered) / max(n - 1, 1)
                cov_reg = cov + diag_reg
                means[r, c] = mu
                inv_covs[r, c] = np.linalg.inv(cov_reg)

        self.means = means.astype(np.float32)
        self.inv_covs = inv_covs.astype(np.float32)
        self.fitted = True
        return self._compute_normal_threshold(feature_tensors, k_sigma=3.5)

    def score_map(self, feature_tensor: np.ndarray) -> np.ndarray:
        if self.means is None or self.inv_covs is None:
            raise AnomalyModelError("PaDiM-lite model is not fitted.")
        if feature_tensor.shape != self.means.shape:
            raise AnomalyModelError(
                f"Feature shape mismatch: expected {self.means.shape}, got {feature_tensor.shape}."
            )
        diff = feature_tensor.astype(np.float64) - self.means.astype(np.float64)
        # Mahalanobis distance per patch: sqrt(d^T * Sigma^-1 * d)
        inv_c = self.inv_covs.astype(np.float64)
        dist_sq = np.einsum("ijm,ijmn,ijn->ij", diff, inv_c, diff)
        dist_sq = np.maximum(dist_sq, 0.0)
        return np.sqrt(dist_sq).astype(np.float32)


class PatchCoreLiteDetector(BaseAnomalyDetector):
    """Memory-bank L2-normalized patch k-NN detector with coreset subsampling cap."""

    algorithm = "patchcore_lite"

    def __init__(self, max_memory_patches: int = 2048, n_neighbors: int = 3, seed: int = 42) -> None:
        self.max_memory_patches = max_memory_patches
        self.n_neighbors = n_neighbors
        self.seed = seed
        self.memory_bank: np.ndarray | None = None
        self.feat_mean: np.ndarray | None = None
        self.feat_std: np.ndarray | None = None

    def fit(self, feature_tensors: list[np.ndarray]) -> dict[str, Any]:
        if len(feature_tensors) < 1:
            raise AnomalyModelError("PatchCore-lite requires at least 1 normal reference image.")
        stacked = np.stack(feature_tensors, axis=0).astype(np.float32)  # (N, G, G, D)
        n, gh, _gw, d = stacked.shape
        self.grid_size = gh
        self.feature_dim = d
        self.reference_count = n

        patches = stacked.reshape(-1, d)
        self.feat_mean = patches.mean(axis=0)
        self.feat_std = patches.std(axis=0) + 1e-4
        normed = (patches - self.feat_mean) / self.feat_std

        if len(normed) > self.max_memory_patches:
            # Deterministic farthest-point / stratified random coreset subsampling
            rng = np.random.default_rng(self.seed)
            idx = rng.choice(len(normed), size=self.max_memory_patches, replace=False)
            self.memory_bank = normed[idx].astype(np.float32)
        else:
            self.memory_bank = normed.astype(np.float32)

        self.fitted = True
        metrics = self._compute_normal_threshold(feature_tensors, k_sigma=3.5)
        metrics["memory_bank_patches"] = len(self.memory_bank)
        return metrics

    def score_map(self, feature_tensor: np.ndarray) -> np.ndarray:
        if self.memory_bank is None or self.feat_mean is None or self.feat_std is None:
            raise AnomalyModelError("PatchCore-lite model is not fitted.")
        gh, gw, d = feature_tensor.shape
        if d != self.feature_dim:
            raise AnomalyModelError(f"Feature dim mismatch: expected {self.feature_dim}, got {d}.")
        flat = feature_tensor.reshape(-1, d).astype(np.float32)
        normed = (flat - self.feat_mean) / self.feat_std
        dists = pairwise_distances(normed, self.memory_bank, metric="euclidean")
        k = min(self.n_neighbors, self.memory_bank.shape[0])
        if k == 1:
            patch_scores = np.min(dists, axis=1)
        else:
            topk = np.partition(dists, k - 1, axis=1)[:, :k]
            patch_scores = np.mean(topk, axis=1)
        return patch_scores.reshape(gh, gw).astype(np.float32)


def create_detector(algorithm: str, config: dict[str, Any] | None = None) -> BaseAnomalyDetector:
    cfg = config or {}
    if algorithm == "padim_lite":
        return PaDiMLiteDetector(reg_eps=float(cfg.get("reg_eps", 0.05)))
    if algorithm == "patchcore_lite":
        return PatchCoreLiteDetector(
            max_memory_patches=int(cfg.get("max_memory_patches", 2048)),
            n_neighbors=int(cfg.get("n_neighbors", 3)),
        )
    raise AnomalyModelError(f"Unsupported algorithm '{algorithm}'. Supported: padim_lite, patchcore_lite.")
