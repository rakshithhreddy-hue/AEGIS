"""Evaluation, benchmarking, and validation-based threshold calibration engine.

Computes genuine image-level metrics (AUROC, Average Precision, Precision,
Recall, F1, FPR, FNR) and optimal validation threshold selection (Youden's J
or F1-max). Never tunes thresholds on held-out test sets.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


@dataclass(frozen=True)
class EvaluationMetrics:
    sample_count: int
    normal_count: int
    anomaly_count: int
    threshold: float
    auroc: float | None
    average_precision: float | None
    precision: float
    recall: float
    f1: float
    fpr: float
    fnr: float
    tp: int
    tn: int
    fp: int
    fn: int
    mean_latency_ms: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_predictions(
    labels: list[int] | np.ndarray,
    scores: list[float] | np.ndarray,
    threshold: float,
    latencies_ms: list[float] | None = None,
) -> EvaluationMetrics:
    """Evaluate binary anomaly predictions (`0` = normal, `1` = anomalous)."""
    y_true = np.asarray(labels, dtype=np.int32)
    y_score = np.asarray(scores, dtype=np.float64)
    if y_true.shape != y_score.shape or y_true.size == 0:
        raise ValueError("labels and scores must be non-empty arrays of identical length.")

    y_pred = (y_score >= float(threshold)).astype(np.int32)
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()

    both_classes = len(np.unique(y_true)) == 2
    auroc = round(float(roc_auc_score(y_true, y_score)), 4) if both_classes else None
    ap = round(float(average_precision_score(y_true, y_score)), 4) if both_classes else None

    prec = round(float(precision_score(y_true, y_pred, zero_division=0)), 4)
    rec = round(float(recall_score(y_true, y_pred, zero_division=0)), 4)
    f1 = round(float(f1_score(y_true, y_pred, zero_division=0)), 4)
    fpr = round(float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0, 4)
    fnr = round(float(fn / (fn + tp)) if (fn + tp) > 0 else 0.0, 4)
    mean_lat = round(float(np.mean(latencies_ms)), 3) if latencies_ms else None

    return EvaluationMetrics(
        sample_count=int(y_true.size),
        normal_count=int(np.sum(y_true == 0)),
        anomaly_count=int(np.sum(y_true == 1)),
        threshold=round(float(threshold), 4),
        auroc=auroc,
        average_precision=ap,
        precision=prec,
        recall=rec,
        f1=f1,
        fpr=fpr,
        fnr=fnr,
        tp=int(tp),
        tn=int(tn),
        fp=int(fp),
        fn=int(fn),
        mean_latency_ms=mean_lat,
    )


def select_validation_threshold(
    val_labels: list[int] | np.ndarray,
    val_scores: list[float] | np.ndarray,
    method: str = "youden",
) -> dict[str, Any]:
    """Select a decision threshold strictly from a labeled validation split."""
    y_true = np.asarray(val_labels, dtype=np.int32)
    y_score = np.asarray(val_scores, dtype=np.float64)
    if len(np.unique(y_true)) < 2:
        raise ValueError("Threshold calibration requires both normal (0) and anomaly (1) samples.")

    if method == "youden":
        fpr, tpr, thresholds = roc_curve(y_true, y_score)
        j = tpr - fpr
        best_idx = int(np.argmax(j))
        thr = float(thresholds[best_idx])
        return {
            "method": "youden_j",
            "threshold": thr,
            "youden_j": round(float(j[best_idx]), 4),
            "val_tpr": round(float(tpr[best_idx]), 4),
            "val_fpr": round(float(fpr[best_idx]), 4),
            "calibrated_on_validation": True,
        }

    if method == "f1":
        candidates = np.unique(y_score)
        best_thr = float(candidates[0])
        best_f1 = -1.0
        for thr in candidates:
            score = float(f1_score(y_true, (y_score >= thr).astype(np.int32), zero_division=0))
            if score > best_f1:
                best_f1 = score
                best_thr = float(thr)
        return {
            "method": "f1_max",
            "threshold": best_thr,
            "val_f1": round(best_f1, 4),
            "calibrated_on_validation": True,
        }

    raise ValueError(f"Unsupported calibration method '{method}'. Use 'youden' or 'f1'.")


@dataclass(frozen=True)
class PixelEvaluationMetrics:
    pixel_count: int
    anomalous_pixel_count: int
    threshold: float
    pixel_auroc: float | None
    iou: float
    dice: float
    precision: float
    recall: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def evaluate_pixel_metrics(
    gt_mask: np.ndarray,
    score_map: np.ndarray,
    threshold: float,
) -> PixelEvaluationMetrics:
    """Compute genuine pixel-level localisation metrics from a binary GT mask and score map."""
    y_true = (np.asarray(gt_mask) > 0).astype(np.int32).ravel()
    y_score = np.asarray(score_map, dtype=np.float64).ravel()
    if y_true.shape != y_score.shape or y_true.size == 0:
        raise ValueError("gt_mask and score_map must have identical non-empty shapes.")
    if not np.all(np.isfinite(y_score)):
        raise ValueError("score_map contains non-finite (NaN/Inf) values.")

    y_pred = (y_score >= float(threshold)).astype(np.int32)
    both_classes = len(np.unique(y_true)) == 2
    p_auroc = round(float(roc_auc_score(y_true, y_score)), 4) if both_classes else None

    inter = int(np.sum((y_true == 1) & (y_pred == 1)))
    union = int(np.sum((y_true == 1) | (y_pred == 1)))
    pred_pos = int(np.sum(y_pred == 1))
    true_pos = int(np.sum(y_true == 1))

    iou = round(float(inter / union), 4) if union > 0 else 1.0
    dice = round(float((2 * inter) / (pred_pos + true_pos)), 4) if (pred_pos + true_pos) > 0 else 1.0
    prec = round(float(inter / pred_pos), 4) if pred_pos > 0 else 0.0
    rec = round(float(inter / true_pos), 4) if true_pos > 0 else 0.0

    return PixelEvaluationMetrics(
        pixel_count=int(y_true.size),
        anomalous_pixel_count=true_pos,
        threshold=float(threshold),
        pixel_auroc=p_auroc,
        iou=iou,
        dice=dice,
        precision=prec,
        recall=rec,
    )


def threshold_sweep(
    labels: list[int] | np.ndarray,
    scores: list[float] | np.ndarray,
    steps: int = 9,
) -> list[dict[str, float]]:
    """Evaluate threshold stability across evenly spaced quantiles of observed scores."""
    y_true = np.asarray(labels, dtype=np.int32)
    y_score = np.asarray(scores, dtype=np.float64)
    if y_true.shape != y_score.shape or y_true.size == 0 or steps < 2:
        raise ValueError("Invalid inputs for threshold stability sweep.")
    qs = np.linspace(0.1, 0.9, steps)
    out: list[dict[str, float]] = []
    for thr in np.unique(np.quantile(y_score, qs)):
        ev = evaluate_predictions(y_true, y_score, threshold=float(thr))
        out.append(
            {
                "threshold": round(float(thr), 6),
                "f1": ev.f1,
                "precision": ev.precision,
                "recall": ev.recall,
                "fpr": ev.fpr,
                "fnr": ev.fnr,
            }
        )
    return out
