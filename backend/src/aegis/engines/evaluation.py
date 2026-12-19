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
            "threshold": round(thr, 4),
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
            "threshold": round(best_thr, 4),
            "val_f1": round(best_f1, 4),
            "calibrated_on_validation": True,
        }

    raise ValueError(f"Unsupported calibration method '{method}'. Use 'youden' or 'f1'.")
