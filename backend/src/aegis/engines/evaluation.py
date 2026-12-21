"""Evaluation, benchmarking, and validation-based threshold calibration engine.

Computes genuine image-level metrics (AUROC, Average Precision, Precision,
Recall, F1, FPR, FNR) and optimal validation threshold selection (Youden's J
or F1-max). Never tunes thresholds on held-out test sets.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import cv2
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
    min_recall: float = 0.95,
    min_precision: float = 0.95,
    max_fnr: float | None = None,
) -> dict[str, Any]:
    """Select a decision threshold strictly from a labeled validation split."""
    y_true = np.asarray(val_labels, dtype=np.int32)
    y_score = np.asarray(val_scores, dtype=np.float64)
    if y_true.shape != y_score.shape or y_true.size == 0:
        raise ValueError("val_labels and val_scores must be non-empty arrays of equal length.")
    if not np.all(np.isfinite(y_score)):
        raise ValueError("val_scores contains non-finite (NaN/Inf) values.")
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

    if method == "recall_at_min":
        target_recall = (1.0 - float(max_fnr)) if max_fnr is not None else float(min_recall)
        if not (0.0 < target_recall <= 1.0):
            raise ValueError(f"target_recall must be in (0.0, 1.0], got {target_recall}.")
        candidates = np.sort(np.unique(y_score))
        # Choose the highest threshold that still satisfies recall >= target_recall.
        best_thr = float(candidates[0])
        best_ev = evaluate_predictions(y_true, y_score, threshold=best_thr)
        for thr in candidates:
            ev = evaluate_predictions(y_true, y_score, threshold=float(thr))
            if ev.recall >= target_recall:
                best_thr = float(thr)
                best_ev = ev
            else:
                break
        return {
            "method": "recall_at_min",
            "threshold": best_thr,
            "target_min_recall": round(target_recall, 4),
            "val_recall": best_ev.recall,
            "val_precision": best_ev.precision,
            "val_fpr": best_ev.fpr,
            "val_fnr": best_ev.fnr,
            "calibrated_on_validation": True,
        }

    if method == "precision_at_min":
        target_prec = float(min_precision)
        if not (0.0 < target_prec <= 1.0):
            raise ValueError(f"min_precision must be in (0.0, 1.0], got {target_prec}.")
        candidates = np.sort(np.unique(y_score))
        # Choose the lowest threshold that still satisfies precision >= target_prec.
        found_thr: float | None = None
        found_ev = None
        for thr in candidates:
            ev = evaluate_predictions(y_true, y_score, threshold=float(thr))
            if ev.precision >= target_prec:
                found_thr = float(thr)
                found_ev = ev
                break
        if found_thr is None or found_ev is None:
            found_thr = float(candidates[-1])
            found_ev = evaluate_predictions(y_true, y_score, threshold=found_thr)
        return {
            "method": "precision_at_min",
            "threshold": found_thr,
            "target_min_precision": round(target_prec, 4),
            "val_recall": found_ev.recall,
            "val_precision": found_ev.precision,
            "val_fpr": found_ev.fpr,
            "val_fnr": found_ev.fnr,
            "calibrated_on_validation": True,
        }

    raise ValueError(
        f"Unsupported calibration method '{method}'. "
        "Use 'youden', 'f1', 'recall_at_min', or 'precision_at_min'."
    )


@dataclass(frozen=True)
class PixelEvaluationMetrics:
    pixel_count: int
    anomalous_pixel_count: int
    threshold: float
    pixel_auroc: float | None
    pixel_ap: float | None
    pro_auc: float | None
    iou: float
    dice: float
    precision: float
    recall: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_pro_auc(
    gt_mask: np.ndarray,
    score_map: np.ndarray,
    max_fpr: float = 0.30,
    num_thresholds: int = 40,
) -> float | None:
    """Compute normalized AU-PRO (Per-Region Overlap) up to `max_fpr` (MVTec AD protocol)."""
    if not (0.0 < float(max_fpr) <= 1.0):
        raise ValueError(f"max_fpr must be in (0.0, 1.0], got {max_fpr}.")
    if int(num_thresholds) < 2:
        raise ValueError(f"num_thresholds must be >= 2, got {num_thresholds}.")

    raw_gt = np.asarray(gt_mask)
    raw_score = np.asarray(score_map, dtype=np.float64)
    if raw_gt.ndim != 2 or raw_score.ndim != 2:
        raise ValueError(
            f"gt_mask and score_map must be 2D arrays; got {raw_gt.ndim}D and {raw_score.ndim}D."
        )
    if raw_gt.shape != raw_score.shape or raw_gt.size == 0:
        raise ValueError("gt_mask and score_map must have identical non-empty shapes.")
    if not np.all(np.isfinite(raw_score)):
        raise ValueError("score_map contains non-finite (NaN/Inf) values.")

    gt_bin = (raw_gt > 0).astype(np.uint8)
    s_map = raw_score
    num_labels, labels = cv2.connectedComponents(gt_bin, connectivity=8)
    n_regions = num_labels - 1
    bg_mask = gt_bin == 0
    bg_count = int(np.sum(bg_mask))
    if n_regions == 0 or bg_count == 0:
        return None

    region_masks = [labels == idx for idx in range(1, num_labels)]
    region_sizes = [float(np.sum(m)) for m in region_masks]

    s_min, s_max = float(np.min(s_map)), float(np.max(s_map))
    if s_max <= s_min:
        return None
    thresholds = np.linspace(s_min, s_max, int(num_thresholds))

    fprs: list[float] = []
    pros: list[float] = []
    for thr in thresholds:
        pred = s_map >= thr
        fpr = float(np.sum(pred & bg_mask)) / bg_count
        if fpr <= max_fpr:
            overlaps = [
                float(np.sum(pred & rm)) / rsz for rm, rsz in zip(region_masks, region_sizes, strict=True)
            ]
            fprs.append(fpr)
            pros.append(float(np.mean(overlaps)))

    if not fprs:
        return None
    # Keep the best (maximum) PRO at each distinct FPR to avoid tie-ordering artifacts.
    by_fpr: dict[float, float] = {}
    for fpr_val, pro_val in zip(fprs, pros, strict=True):
        if fpr_val not in by_fpr or pro_val > by_fpr[fpr_val]:
            by_fpr[fpr_val] = pro_val
    sorted_fprs = sorted(by_fpr)
    fpr_arr = np.asarray(sorted_fprs, dtype=np.float64)
    pro_arr = np.asarray([by_fpr[f] for f in sorted_fprs], dtype=np.float64)
    if fpr_arr[0] > 0.0:
        fpr_arr = np.insert(fpr_arr, 0, 0.0)
        pro_arr = np.insert(pro_arr, 0, 0.0)
    if fpr_arr[-1] < max_fpr:
        fpr_arr = np.append(fpr_arr, max_fpr)
        pro_arr = np.append(pro_arr, pro_arr[-1])
    if fpr_arr.size < 2:
        return None
    auc = float(np.trapezoid(pro_arr, fpr_arr))
    return round(float(np.clip(auc / max_fpr, 0.0, 1.0)), 4)


def evaluate_pixel_metrics(
    gt_mask: np.ndarray,
    score_map: np.ndarray,
    threshold: float,
) -> PixelEvaluationMetrics:
    """Compute genuine pixel-level localisation metrics from a binary GT mask and score map."""
    gt_arr = (np.asarray(gt_mask) > 0).astype(np.uint8)
    y_true = gt_arr.astype(np.int32).ravel()
    s_arr = np.asarray(score_map, dtype=np.float64)
    y_score = s_arr.ravel()
    if y_true.shape != y_score.shape or y_true.size == 0:
        raise ValueError("gt_mask and score_map must have identical non-empty shapes.")
    if not np.all(np.isfinite(y_score)):
        raise ValueError("score_map contains non-finite (NaN/Inf) values.")

    y_pred = (y_score >= float(threshold)).astype(np.int32)
    both_classes = len(np.unique(y_true)) == 2
    p_auroc = round(float(roc_auc_score(y_true, y_score)), 4) if both_classes else None
    p_ap = round(float(average_precision_score(y_true, y_score)), 4) if both_classes else None
    pro = compute_pro_auc(gt_arr, s_arr) if both_classes else None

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
        pixel_ap=p_ap,
        pro_auc=pro,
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


def select_pixel_validation_threshold(
    gt_masks: list[np.ndarray],
    score_maps: list[np.ndarray],
    num_candidates: int = 32,
) -> dict[str, Any]:
    """Select a pixel-level segmentation threshold strictly on validation masks (max Dice/F1).

    Decouples pixel segmentation thresholding from image-level classification thresholding
    to avoid using a single threshold for both tasks.
    """
    if not gt_masks or len(gt_masks) != len(score_maps):
        raise ValueError("gt_masks and score_maps must be non-empty lists of equal length.")
    if num_candidates < 2:
        raise ValueError(f"num_candidates must be >= 2, got {num_candidates}.")

    flat_gt: list[np.ndarray] = []
    flat_sc: list[np.ndarray] = []
    for gt, sm in zip(gt_masks, score_maps, strict=True):
        g = (np.asarray(gt) > 0).astype(np.uint8)
        s = np.asarray(sm, dtype=np.float64)
        if g.ndim != 2 or s.ndim != 2 or g.shape != s.shape or g.size == 0:
            raise ValueError("Each gt_mask and score_map pair must be matching non-empty 2D arrays.")
        if not np.all(np.isfinite(s)):
            raise ValueError("score_map contains non-finite (NaN/Inf) values.")
        flat_gt.append(g.ravel())
        flat_sc.append(s.ravel())

    y_true = np.concatenate(flat_gt)
    y_score = np.concatenate(flat_sc)
    if len(np.unique(y_true)) < 2:
        raise ValueError("Pixel threshold calibration requires both normal and anomalous pixels.")

    s_min, s_max = float(np.min(y_score)), float(np.max(y_score))
    if s_max <= s_min:
        raise ValueError("score_maps are constant; cannot calibrate pixel threshold.")

    candidates = np.linspace(s_min, s_max, int(num_candidates))
    best_thr = float(candidates[0])
    best_dice = -1.0
    best_iou = 0.0
    for thr in candidates:
        y_pred = y_score >= thr
        inter = int(np.sum((y_true == 1) & y_pred))
        union = int(np.sum((y_true == 1) | y_pred))
        denom = int(np.sum(y_true == 1) + np.sum(y_pred))
        dice = (2.0 * inter / denom) if denom > 0 else 0.0
        if dice > best_dice:
            best_dice = dice
            best_iou = (inter / union) if union > 0 else 0.0
            best_thr = float(thr)

    return {
        "method": "pixel_dice_max",
        "threshold": best_thr,
        "val_pixel_dice": round(best_dice, 4),
        "val_pixel_iou": round(best_iou, 4),
        "pixel_mask_count": len(gt_masks),
        "calibrated_on_validation": True,
    }
