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

import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np


@dataclass(frozen=True)
class NoveltyCalibrationRecord:
    """Compatibility-scoped, validation-only calibration record for LightweightNoveltyDetector."""

    calibration_id: str
    primary_model_id: str
    feature_extractor: str
    detector_algorithm: str
    product_category: str
    preprocessing_version: str
    image_size: int
    grid_size: int
    reference_dataset: str
    validation_split: str
    threshold_method: str
    threshold: float
    baseline_nn_distance: float
    validation_metrics: dict[str, Any] = field(default_factory=dict)
    calibrated_at: str = ""
    experimental: bool = True
    compatibility_fingerprint: str = ""

    def compute_fingerprint(self) -> str:
        scope = {
            "primary_model_id": self.primary_model_id,
            "feature_extractor": self.feature_extractor,
            "detector_algorithm": self.detector_algorithm,
            "product_category": self.product_category,
            "preprocessing_version": self.preprocessing_version,
            "image_size": int(self.image_size),
            "grid_size": int(self.grid_size),
        }
        raw = json.dumps(scope, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def with_fingerprint(self) -> NoveltyCalibrationRecord:
        return NoveltyCalibrationRecord(
            **{**asdict(self), "compatibility_fingerprint": self.compute_fingerprint()}
        )

    def scope_dict(self) -> dict[str, Any]:
        return {
            "primary_model_id": self.primary_model_id,
            "feature_extractor": self.feature_extractor,
            "detector_algorithm": self.detector_algorithm,
            "product_category": self.product_category,
            "preprocessing_version": self.preprocessing_version,
            "image_size": int(self.image_size),
            "grid_size": int(self.grid_size),
            "reference_dataset": self.reference_dataset,
            "validation_split": self.validation_split,
            "threshold_method": self.threshold_method,
            "experimental": bool(self.experimental),
            "compatibility_fingerprint": self.compatibility_fingerprint,
        }

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_novelty_calibration_compatibility(
    record: NoveltyCalibrationRecord | None,
    *,
    model_id: str,
    feature_extractor: str,
    detector_algorithm: str,
    image_size: int,
    grid_size: int,
    preprocessing_version: str,
    product_category: str = "",
) -> tuple[bool, str]:
    """Strictly verify a novelty calibration record before applying it at inspection time."""
    if record is None:
        return False, "missing_calibration"
    if record.validation_split != "val":
        return False, f"invalid_validation_split:{record.validation_split}"
    if not np.isfinite(record.threshold) or float(record.threshold) <= 0.0:
        return False, "invalid_threshold"
    if not record.product_category or not product_category:
        return False, "missing_product_category"
    if record.product_category != product_category:
        return False, "incompatible_product_category"
    if record.primary_model_id != model_id:
        return False, "incompatible_model_id"
    if record.feature_extractor != feature_extractor:
        return False, "incompatible_feature_extractor"
    if record.detector_algorithm != detector_algorithm:
        return False, "incompatible_detector_algorithm"
    if int(record.image_size) != int(image_size):
        return False, "incompatible_image_size"
    if int(record.grid_size) != int(grid_size):
        return False, "incompatible_grid_size"
    if record.preprocessing_version != preprocessing_version:
        return False, "incompatible_preprocessing_version"
    expected_fp = record.compute_fingerprint()
    if record.compatibility_fingerprint and record.compatibility_fingerprint != expected_fp:
        return False, "compatibility_fingerprint_mismatch"
    if not record.compatibility_fingerprint:
        return False, "missing_compatibility_fingerprint"
    return True, "compatible"


def evaluate_novelty_warning(
    *,
    primary_anomalous: bool,
    novelty_ratio: float,
    calibration: NoveltyCalibrationRecord,
) -> dict[str, Any]:
    """Evaluate complementary novelty warning without altering the primary anomaly decision."""
    if not np.isfinite(novelty_ratio):
        raise ValueError("Novelty ratio is non-finite (NaN/Inf).")
    thr = float(calibration.threshold)
    is_novel = bool(float(novelty_ratio) >= thr)
    disagreement = bool(primary_anomalous != is_novel)

    if not primary_anomalous and not is_novel:
        status = "normal_range"
        reason = ""
        review_rec = False
    elif not primary_anomalous and is_novel:
        status = "warning"
        reason = (
            "Experimental novelty score reached validation threshold while primary detector "
            "reported normal; possible domain shift or unseen defect."
        )
        review_rec = True
    elif primary_anomalous and is_novel:
        status = "warning"
        reason = "Experimental novelty warning corroborates primary anomaly detection."
        review_rec = True
    else:
        status = "normal_range"
        reason = (
            "Primary detector flagged anomalous while experimental novelty remained within "
            "reference range; primary anomaly decision is preserved."
        )
        review_rec = True

    return {
        "novelty_status": status,
        "novelty_score": round(float(novelty_ratio), 4),
        "novelty_threshold": round(thr, 4),
        "novelty_calibration_id": calibration.calibration_id,
        "novelty_calibration_scope": calibration.scope_dict(),
        "novelty_experimental": bool(calibration.experimental),
        "novelty_warning_reason": reason,
        "primary_novelty_disagreement": disagreement,
        "human_review_recommended": review_rec,
    }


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


def calibrate_novelty_record(
    *,
    calibration_id: str,
    detector: LightweightNoveltyDetector,
    val_labels: list[int],
    val_tensors: list[np.ndarray],
    primary_model_id: str,
    feature_extractor: str,
    detector_algorithm: str,
    product_category: str,
    preprocessing_version: str,
    image_size: int,
    grid_size: int,
    reference_dataset: str,
    validation_split: str = "val",
    threshold_method: str = "youden",
    calibrated_at: str = "",
) -> NoveltyCalibrationRecord:
    """Create a SHA-256 fingerprinted, validation-only NoveltyCalibrationRecord.

    Directly mitigates DEF-015 by requiring labeled validation calibration rather
    than relying on the uncalibrated default threshold (2.0) or any hardcoded value.
    """
    if validation_split != "val":
        raise ValueError(
            f"Novelty calibration must use validation_split='val', got '{validation_split}'."
        )
    if not product_category:
        raise ValueError("product_category is required for novelty calibration scope.")
    if not detector.fitted:
        raise RuntimeError("LightweightNoveltyDetector must be fitted before calibration.")
    if len(val_labels) != len(val_tensors) or not val_labels:
        raise ValueError("val_labels and val_tensors must be non-empty lists of equal length.")

    from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold

    ratios = [float(detector.score(t).novelty_ratio) for t in val_tensors]
    cal = select_validation_threshold(val_labels, ratios, method=threshold_method)
    thr = float(cal["threshold"])
    if not np.isfinite(thr) or thr <= 0.0:
        raise ValueError(f"Calibrated novelty threshold must be finite and > 0, got {thr}.")
    ev = evaluate_predictions(val_labels, ratios, threshold=thr)

    return NoveltyCalibrationRecord(
        calibration_id=calibration_id,
        primary_model_id=primary_model_id,
        feature_extractor=feature_extractor,
        detector_algorithm=detector_algorithm,
        product_category=product_category,
        preprocessing_version=preprocessing_version,
        image_size=int(image_size),
        grid_size=int(grid_size),
        reference_dataset=reference_dataset,
        validation_split="val",
        threshold_method=str(cal["method"]),
        threshold=thr,
        baseline_nn_distance=round(float(detector._baseline_nn), 6),
        validation_metrics=ev.to_dict(),
        calibrated_at=calibrated_at,
        experimental=True,
    ).with_fingerprint()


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
