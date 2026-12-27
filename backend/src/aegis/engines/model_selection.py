"""Adaptive validation-only feature extractor selection engine for AEGIS."""

from __future__ import annotations

import gc
import hashlib
import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

from aegis.core.config import get_settings
from aegis.engines.anomaly import PatchCoreLiteDetector
from aegis.engines.datasets import resolve_ground_truth_mask
from aegis.engines.evaluation import (
    compute_pro_auc,
    evaluate_pixel_metrics,
    select_pixel_validation_threshold,
    select_validation_threshold,
)
from aegis.engines.features import get_feature_extractor, list_extractors, unload_feature_extractors
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image

SUPPORTED_POLICIES = (
    "balanced",
    "defect_sensitive",
    "false_alarm_sensitive",
    "resource_efficient",
)


@dataclass(frozen=True)
class CandidateConfig:
    extractor: str
    algorithm: str = "patchcore_lite"
    image_size: int = 512
    grid_size: int = 32
    max_memory_patches: int = 4096
    pixel_smooth_sigma: float = 8.0
    min_free_ram_gb: float = 0.25


DEFAULT_CANDIDATES: tuple[CandidateConfig, ...] = (
    CandidateConfig(extractor="mobilenet_v3_small_v1", min_free_ram_gb=0.5),
    CandidateConfig(extractor="multiscale_texture_v1", min_free_ram_gb=0.2),
)


@dataclass(frozen=True)
class SelectionPolicy:
    name: str
    min_auroc: float = 0.70
    min_recall: float = 0.75
    max_fpr: float = 0.35
    calibration_method: str = "youden"


POLICY_PRESETS: dict[str, SelectionPolicy] = {
    "balanced": SelectionPolicy(
        name="balanced",
        min_auroc=0.70,
        min_recall=0.75,
        max_fpr=0.35,
        calibration_method="youden",
    ),
    "defect_sensitive": SelectionPolicy(
        name="defect_sensitive",
        min_auroc=0.70,
        min_recall=0.85,
        max_fpr=0.50,
        calibration_method="recall_at_min",
    ),
    "false_alarm_sensitive": SelectionPolicy(
        name="false_alarm_sensitive",
        min_auroc=0.70,
        min_recall=0.60,
        max_fpr=0.15,
        calibration_method="precision_at_min",
    ),
    "resource_efficient": SelectionPolicy(
        name="resource_efficient",
        min_auroc=0.70,
        min_recall=0.75,
        max_fpr=0.35,
        calibration_method="youden",
    ),
}


@dataclass
class CandidateResult:
    extractor: str
    algorithm: str
    status: str  # evaluated | excluded_resource | unavailable | failed
    eligible: bool
    accepted: bool = False
    rejection_reasons: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    mask_audit: dict[str, int] = field(default_factory=dict)
    threshold: float | None = None
    pixel_threshold: float | None = None
    mean_latency_ms: float | None = None
    p95_latency_ms: float | None = None
    fit_time_s: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RecommendationRecord:
    dataset_id: str
    dataset_fingerprint: str
    train_count: int
    val_count: int
    val_normal_count: int
    val_anomaly_count: int
    policy: str
    calibration_method: str
    seed: int
    config_fingerprint: str
    status: str  # recommended | insufficient_performance | insufficient_data | no_eligible_candidates
    recommended_extractor: str | None
    candidates: list[dict[str, Any]]
    rejection_reasons: list[str]
    limitations: list[str]
    timestamp_utc: str
    git_revision: str
    software_versions: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def is_stale(self, current_dataset_fingerprint: str, current_config_fingerprint: str) -> bool:
        return (
            self.dataset_fingerprint != current_dataset_fingerprint
            or self.config_fingerprint != current_config_fingerprint
        )


def compute_dataset_fingerprint(train_paths: list[Path], val_paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(train_paths) + sorted(val_paths):
        st = p.stat()
        h.update(f"{p.name}:{st.st_size}:{int(st.st_mtime)}".encode())
    return h.hexdigest()


def compute_config_fingerprint(
    candidates: list[CandidateConfig],
    policy: SelectionPolicy,
    seed: int,
) -> str:
    payload = {
        "candidates": [asdict(c) for c in candidates],
        "policy": asdict(policy),
        "seed": seed,
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _get_git_revision(root: Path | None = None) -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(root) if root else None,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        )
        return out.strip()
    except (subprocess.SubprocessError, OSError):
        return "unknown"


def _evaluate_candidate(
    cfg: CandidateConfig,
    train_paths: list[Path],
    val_norm_paths: list[Path],
    val_anom_paths: list[Path],
    ds_dir: Path,
    policy: SelectionPolicy,
) -> CandidateResult:
    t_fit0 = time.perf_counter()
    ext = get_feature_extractor(cfg.extractor, grid_size=cfg.grid_size)

    settings = get_settings()

    def _extract_batch(paths: list[Path]) -> tuple[list[np.ndarray], list[float], list[Any]]:
        feats: list[np.ndarray] = []
        latencies: list[float] = []
        metas: list[Any] = []
        for p in paths:
            _, rgb = decode_and_validate_image(p.read_bytes(), p.name, settings)
            t0 = time.perf_counter()
            prep, meta = preprocess_image(rgb, target_size=cfg.image_size)
            feats.append(ext.extract(prep))
            metas.append(meta)
            latencies.append((time.perf_counter() - t0) * 1000.0)
        return feats, latencies, metas

    train_feats, _, _ = _extract_batch(train_paths)
    det = PatchCoreLiteDetector(max_memory_patches=cfg.max_memory_patches)
    det.fit(train_feats)
    fit_time_s = time.perf_counter() - t_fit0

    val_paths = val_norm_paths + val_anom_paths
    val_labels = [0] * len(val_norm_paths) + [1] * len(val_anom_paths)
    val_feats, val_latencies, val_metas = _extract_batch(val_paths)

    scores: list[float] = []
    score_maps: list[np.ndarray] = []
    for f in val_feats:
        t0 = time.perf_counter()
        smap = det.score_map(f)
        score_val = float(np.max(smap))
        if not np.isfinite(score_val):
            raise ValueError(f"Non-finite anomaly score produced by {cfg.extractor}")
        scores.append(score_val)
        score_maps.append(smap)
        val_latencies.append((time.perf_counter() - t0) * 1000.0)

    cal = select_validation_threshold(val_labels, scores, method=policy.calibration_method)
    thr = float(cal["threshold"])
    # Stratified out-of-fold threshold evaluation when enough samples exist per class
    n_pos = sum(val_labels)
    n_neg = len(val_labels) - n_pos
    if n_pos >= 3 and n_neg >= 3:
        from sklearn.model_selection import StratifiedKFold

        n_splits = min(5, n_pos, n_neg)
        skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
        oof_preds = [0] * len(val_labels)
        y_arr = np.array(val_labels)
        s_arr = np.array(scores)
        for tr_idx, te_idx in skf.split(s_arr, y_arr):
            fold_cal = select_validation_threshold(
                y_arr[tr_idx].tolist(), s_arr[tr_idx].tolist(), method=policy.calibration_method
            )
            f_thr = float(fold_cal["threshold"])
            for idx in te_idx:
                oof_preds[int(idx)] = 1 if scores[int(idx)] >= f_thr else 0
        tp = sum(1 for p, y in zip(oof_preds, val_labels) if y == 1 and p == 1)
        fp = sum(1 for p, y in zip(oof_preds, val_labels) if y == 0 and p == 1)
        fn = sum(1 for p, y in zip(oof_preds, val_labels) if y == 1 and p == 0)
        tn = sum(1 for p, y in zip(oof_preds, val_labels) if y == 0 and p == 0)
    else:
        tp = sum(1 for s, y in zip(scores, val_labels) if y == 1 and s >= thr)
        fp = sum(1 for s, y in zip(scores, val_labels) if y == 0 and s >= thr)
        fn = sum(1 for s, y in zip(scores, val_labels) if y == 1 and s < thr)
        tn = sum(1 for s, y in zip(scores, val_labels) if y == 0 and s < thr)

    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    f1 = 2.0 * prec * rec / max(1e-9, prec + rec)
    fpr = fp / max(1, len(val_norm_paths))
    fnr = fn / max(1, len(val_anom_paths))
    auroc = float(roc_auc_score(val_labels, scores))
    ap = float(average_precision_score(val_labels, scores))

    # Pixel localisation audit on validation anomaly masks
    gt_masks: list[np.ndarray] = []
    anom_maps: list[np.ndarray] = []
    matched_masks = 0
    missing_masks = 0
    rejected_masks = 0
    for idx, p in enumerate(val_anom_paths):
        meta_idx = len(val_norm_paths) + idx
        meta = val_metas[meta_idx]
        hw = (meta.orig_height, meta.orig_width)
        mask, mstatus = resolve_ground_truth_mask(ds_dir, "val", p, expected_hw=hw)
        if mstatus == "matched" and mask is not None:
            matched_masks += 1
            up = inverse_map_score_map(score_maps[meta_idx], meta).astype(np.float32)
            if up.shape[:2] != mask.shape[:2]:
                up = cv2.resize(
                    up,
                    (mask.shape[1], mask.shape[0]),
                    interpolation=cv2.INTER_LINEAR,
                )
            if cfg.pixel_smooth_sigma > 0:
                up = cv2.GaussianBlur(up, (0, 0), sigmaX=cfg.pixel_smooth_sigma)
            gt_masks.append(mask)
            anom_maps.append(up)
        elif mstatus == "missing":
            missing_masks += 1
        else:
            rejected_masks += 1

    px_thr: float | None = None
    px_metrics: dict[str, float | None] = {
        "pixel_auroc": None,
        "pixel_ap": None,
        "au_pro": None,
        "pixel_iou": None,
        "pixel_dice": None,
    }
    if gt_masks:
        px_cal = select_pixel_validation_threshold(gt_masks, anom_maps)
        px_thr = float(px_cal["threshold"])
        ious, dices, aurocs, aps, pros = [], [], [], [], []
        for gt, amap in zip(gt_masks, anom_maps):
            pm = evaluate_pixel_metrics(gt, amap, threshold=px_thr)
            ious.append(pm.iou)
            dices.append(pm.dice)
            if pm.pixel_auroc is not None:
                aurocs.append(pm.pixel_auroc)
            if pm.pixel_ap is not None:
                aps.append(pm.pixel_ap)
            pros.append(compute_pro_auc(gt, amap))
        px_metrics = {
            "pixel_auroc": round(float(np.mean(aurocs)), 4) if aurocs else None,
            "pixel_ap": round(float(np.mean(aps)), 4) if aps else None,
            "au_pro": round(float(np.mean(pros)), 4),
            "pixel_iou": round(float(np.mean(ious)), 4),
            "pixel_dice": round(float(np.mean(dices)), 4),
        }

    mean_lat = float(np.mean(val_latencies)) if val_latencies else 0.0
    p95_lat = float(np.percentile(val_latencies, 95)) if val_latencies else 0.0

    reasons: list[str] = []
    if auroc < policy.min_auroc:
        reasons.append(f"auroc {auroc:.4f} < {policy.min_auroc:.2f}")
    if rec < policy.min_recall:
        reasons.append(f"recall {rec:.4f} < {policy.min_recall:.2f}")
    if fpr > policy.max_fpr:
        reasons.append(f"fpr {fpr:.4f} > {policy.max_fpr:.2f}")

    return CandidateResult(
        extractor=cfg.extractor,
        algorithm=cfg.algorithm,
        status="evaluated",
        eligible=True,
        accepted=len(reasons) == 0,
        rejection_reasons=reasons,
        metrics={
            "auroc": round(auroc, 4),
            "average_precision": round(ap, 4),
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
            "fpr": round(fpr, 4),
            "fnr": round(fnr, 4),
            "tp": tp,
            "tn": tn,
            "fp": fp,
            "fn": fn,
            **px_metrics,
        },
        mask_audit={
            "expected_masks": len(val_anom_paths),
            "matched_masks": matched_masks,
            "missing_masks": missing_masks,
            "rejected_masks": rejected_masks,
        },
        threshold=round(thr, 6),
        pixel_threshold=round(px_thr, 6) if px_thr is not None else None,
        mean_latency_ms=round(mean_lat, 2),
        p95_latency_ms=round(p95_lat, 2),
        fit_time_s=round(fit_time_s, 2),
    )


def _rank_key(res: CandidateResult, policy_name: str) -> tuple[float, ...]:
    m = res.metrics
    if policy_name == "defect_sensitive":
        return (-float(m["recall"]), -float(m["auroc"]), float(m["fpr"]), float(res.mean_latency_ms or 0.0))
    if policy_name == "false_alarm_sensitive":
        return (float(m["fpr"]), -float(m["precision"]), -float(m["auroc"]), float(res.mean_latency_ms or 0.0))
    if policy_name == "resource_efficient":
        return (float(res.mean_latency_ms or 0.0), -float(m["auroc"]), -float(m["f1"]))
    return (-float(m["auroc"]), -float(m["average_precision"]), -float(m["f1"]), float(m["fpr"]))


def select_best_extractor(
    dataset_dir: Path,
    *,
    candidates: list[CandidateConfig] | None = None,
    policy_name: str = "balanced",
    seed: int = 42,
    available_ram_gb: float | None = None,
    split: str = "val",
) -> RecommendationRecord:
    """Evaluate eligible extractors on train/normal + val ONLY and recommend the best candidate."""
    if split != "val":
        raise ValueError("Model selection must use validation split only (split='val').")
    if policy_name not in POLICY_PRESETS:
        raise ValueError(f"Unsupported policy {policy_name!r}; choose from {SUPPORTED_POLICIES}")

    ds_dir = Path(dataset_dir).resolve()
    policy = POLICY_PRESETS[policy_name]
    cand_list = list(candidates) if candidates is not None else list(DEFAULT_CANDIDATES)

    train_paths = sorted((ds_dir / "train" / "normal").glob("*.*"))
    val_norm = sorted((ds_dir / "val" / "normal").glob("*.*"))
    val_anom = sorted((ds_dir / "val" / "anomaly").glob("*.*"))

    ds_fp = compute_dataset_fingerprint(train_paths, val_norm + val_anom)
    cfg_fp = compute_config_fingerprint(cand_list, policy, seed)
    sw_versions = {"python": sys.version.split()[0], "numpy": np.__version__}
    git_rev = _get_git_revision(ds_dir.parent.parent.parent)

    if len(train_paths) < 2 or len(val_norm) < 2 or len(val_anom) < 2:
        return RecommendationRecord(
            dataset_id=ds_dir.name,
            dataset_fingerprint=ds_fp,
            train_count=len(train_paths),
            val_count=len(val_norm) + len(val_anom),
            val_normal_count=len(val_norm),
            val_anomaly_count=len(val_anom),
            policy=policy_name,
            calibration_method=policy.calibration_method,
            seed=seed,
            config_fingerprint=cfg_fp,
            status="insufficient_data",
            recommended_extractor=None,
            candidates=[],
            rejection_reasons=["Insufficient train/normal or dual-class validation samples (need >=2 each)."],
            limitations=["Validation sample count too small for reliable model selection."],
            timestamp_utc=datetime.now(UTC).isoformat(),
            git_revision=git_rev,
            software_versions=sw_versions,
        )

    avail_map = {e["name"]: e for e in list_extractors()}
    results: list[CandidateResult] = []
    for cfg in cand_list:
        info = avail_map.get(cfg.extractor)
        if info is None:
            results.append(
                CandidateResult(
                    extractor=cfg.extractor,
                    algorithm=cfg.algorithm,
                    status="unavailable",
                    eligible=False,
                    rejection_reasons=[f"Unknown extractor: {cfg.extractor}"],
                )
            )
            continue
        if available_ram_gb is not None and available_ram_gb < cfg.min_free_ram_gb:
            results.append(
                CandidateResult(
                    extractor=cfg.extractor,
                    algorithm=cfg.algorithm,
                    status="excluded_resource",
                    eligible=False,
                    rejection_reasons=[
                        f"Insufficient free RAM ({available_ram_gb:.2f} GB < {cfg.min_free_ram_gb:.2f} GB)"
                    ],
                )
            )
            continue
        try:
            res = _evaluate_candidate(cfg, train_paths, val_norm, val_anom, ds_dir, policy)
            results.append(res)
        except Exception as exc:  # noqa: BLE001
            results.append(
                CandidateResult(
                    extractor=cfg.extractor,
                    algorithm=cfg.algorithm,
                    status="failed",
                    eligible=True,
                    accepted=False,
                    rejection_reasons=[f"Execution failed: {type(exc).__name__}: {str(exc)[:120]}"],
                )
            )
        finally:
            unload_feature_extractors()
            gc.collect()

    evaluated = [r for r in results if r.status == "evaluated"]
    accepted = [r for r in evaluated if r.accepted]
    accepted.sort(key=lambda r: _rank_key(r, policy_name))

    if not evaluated:
        status = "no_eligible_candidates"
        rec_ext = None
        top_reasons = ["No eligible candidates completed evaluation."]
    elif not accepted:
        status = "insufficient_performance"
        rec_ext = None
        top_reasons = [f"All {len(evaluated)} evaluated candidates failed policy '{policy_name}' constraints."]
    else:
        status = "recommended"
        rec_ext = accepted[0].extractor
        top_reasons = []

    return RecommendationRecord(
        dataset_id=ds_dir.name,
        dataset_fingerprint=ds_fp,
        train_count=len(train_paths),
        val_count=len(val_norm) + len(val_anom),
        val_normal_count=len(val_norm),
        val_anomaly_count=len(val_anom),
        policy=policy_name,
        calibration_method=policy.calibration_method,
        seed=seed,
        config_fingerprint=cfg_fp,
        status=status,
        recommended_extractor=rec_ext,
        candidates=[r.to_dict() for r in results],
        rejection_reasons=top_reasons,
        limitations=[
            f"Evaluated on {len(val_norm)} normal and {len(val_anom)} anomaly validation samples only.",
            "Recommendation does not automatically modify active inspection models.",
        ],
        timestamp_utc=datetime.now(UTC).isoformat(),
        git_revision=git_rev,
        software_versions=sw_versions,
    )
