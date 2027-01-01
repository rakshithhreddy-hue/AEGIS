"""Train & Calibrate AEGIS V5 Candidate + Constrained RL Triage + 6-Split Evaluation.

Preserves V2, V3 (default), and V4 checkpoints completely untouched!
- Weighted CrossEntropy (label_smoothing=0.04) — fixes V4 Focal CE regressions.
- Balanced PCBSPDefect (175/cls) + all 794 solder_void + real VisA anomalies +
  31 NEW real Wikimedia photos (white-bg normal studio boards, bulging caps, burns).
- CHAL-01..33 (historical regression) and SEAL-01..20 (new sealed external challenge)
  are 100% EXCLUDED from V5 training and validation calibration.
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import psutil
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from sklearn.metrics import classification_report, confusion_matrix, f1_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aegis.core.config import get_settings
from aegis.engines.defect_classifier import (
    TRAINED_CLASSES,
    SupervisedPCBDefectDetectorV2,
    build_roi_mobilenet_classifier,
)
from aegis.engines.evaluation import evaluate_predictions
from aegis.engines.features import _backbone_cache
from aegis.engines.pin_inspector import inspect_header_pins
from aegis.engines.preprocessing import preprocess_image
from aegis.engines.reliability import (
    build_markup_exclusion_mask,
    compute_burn_saliency_mask,
    detect_composite_collage,
    detect_markup_contamination,
)
from aegis.engines.rl_triage import (
    ACTION_AUTO_FAIL,
    ACTION_AUTO_PASS,
    ACTION_ESCALATE_REVIEW,
    RLTriagePolicy,
    TriageCostMatrix,
    bayes_optimal_triage_actions,
    build_triage_state,
    evaluate_triage_policy,
)
from aegis.engines.spatial import render_classified_defect_overlay

torch.set_num_threads(4)

ROI_SIZE = 128
_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

SEG_TO_TRAINED = {
    "pcb_damage": "physical_damage",
    "short_circuit": "solder_bridge",
    "dry_joint": "insufficient_solder",
    "incorrect_installation": "shifted_component",
}


def _wilson_ci(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4 * n)) / n) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def _load_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8)


def _crop_box_128(rgb: np.ndarray, xc: float, yc: float, bw: float, bh: float) -> np.ndarray:
    oh, ow = rgb.shape[:2]
    bx, by = round(bw * ow), round(bh * oh)
    cx, cy = round(xc * ow), round(yc * oh)
    pad_x = max(14, round(bx * 0.35))
    pad_y = max(14, round(by * 0.35))
    side_min = min(min(ow, oh), 88)
    hw = max(bx // 2 + pad_x, side_min // 2)
    hh = max(by // 2 + pad_y, side_min // 2)
    x0, x1 = max(0, cx - hw), min(ow, cx + hw)
    y0, y1 = max(0, cy - hh), min(oh, cy + hh)
    lb, _ = preprocess_image(rgb[y0:y1, x0:x1], target_size=ROI_SIZE)
    return lb


def _load_coco_boxes(manifest: dict[str, Any], split: str) -> list[tuple[Path, list[dict[str, Any]]]]:
    seg_recs = {ROOT / r["rel_path"] for r in manifest["pcb_defect_seg_records"] if r["split"] == split}
    seg_dir = ROOT / "data" / "datasets" / "pcb_defect_seg" / split
    ann_file = seg_dir / "_annotations.coco.json"
    out = []
    if not ann_file.exists():
        return out
    coco = json.loads(ann_file.read_text(encoding="utf-8"))
    cats = {c["id"]: c["name"] for c in coco.get("categories", [])}
    anns_by_img: dict[int, list[dict[str, Any]]] = {}
    for a in coco.get("annotations", []):
        anns_by_img.setdefault(a["image_id"], []).append(a)
    for im_info in coco.get("images", []):
        p = seg_dir / im_info["file_name"]
        if p not in seg_recs:
            continue
        iw, ih = max(float(im_info["width"]), 1.0), max(float(im_info["height"]), 1.0)
        bxs = []
        for a in anns_by_img.get(im_info["id"], []):
            mapped = SEG_TO_TRAINED.get(cats.get(a["category_id"], ""))
            if mapped and len(a.get("bbox", [])) == 4:
                bx, by, bw, bh = a["bbox"]
                bxs.append({"class_name": mapped, "xc": (bx + 0.5 * bw) / iw, "yc": (by + 0.5 * bh) / ih, "w": bw / iw, "h": bh / ih})
        if bxs:
            out.append((p, bxs))
    return out


def _collect_solder_and_visa_crops(
    manifest: dict[str, Any], split: str, rng: np.random.Generator, per_cls_cap: int,
    *, include_quarantined_only: bool = False, rare_caps: dict[str, int] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    buckets: dict[int, list[tuple[Path, dict[str, Any]]]] = {i: [] for i in range(1, len(TRAINED_CLASSES))}
    for r in manifest["solder_9cls_records"]:
        if include_quarantined_only:
            if r["split"] != "quarantined_synthetic_corruption" or r.get("original_v2_split") != split:
                continue
        elif r["split"] != split:
            continue
        if not r.get("boxes"):
            continue
        p = ROOT / r["rel_path"]
        for b in r["boxes"]:
            cid = cls_to_id.get(b["class_name"])
            if cid is not None and cid > 0:
                buckets[cid].append((p, b))
    if not include_quarantined_only:
        for p, bxs in _load_coco_boxes(manifest, split):
            for b in bxs:
                cid = cls_to_id.get(b["class_name"])
                if cid is not None and cid > 0:
                    buckets[cid].append((p, b))
    chosen: dict[Path, list[tuple[int, dict[str, Any]]]] = {}
    for cid, entries in buckets.items():
        cap = (rare_caps or {}).get(TRAINED_CLASSES[cid], per_cls_cap)
        if len(entries) > cap:
            idxs = rng.choice(len(entries), size=cap, replace=False)
            entries = [entries[int(k)] for k in idxs]
        for p, b in entries:
            chosen.setdefault(p, []).append((cid, b))
    crops, labels = [], []
    for p, lst in chosen.items():
        rgb = _load_rgb(p)
        for cid, b in lst:
            crops.append(_crop_box_128(rgb, b["xc"], b["yc"], b["w"], b["h"]))
            labels.append(cid)
        if not include_quarantined_only and (split != "train" or rng.random() < 0.35):
            for _ in range(4):
                rx, ry, rw = float(rng.uniform(0.15, 0.85)), float(rng.uniform(0.15, 0.85)), float(rng.uniform(0.08, 0.16))
                if not any(abs(rx - b["xc"]) < 0.5 * (rw + b["w"]) and abs(ry - b["yc"]) < 0.5 * (rw + b["h"]) for _, b in lst):
                    crops.append(_crop_box_128(rgb, rx, ry, rw, rw))
                    labels.append(0)
                    break
    if not include_quarantined_only:
        n_visa = 32 if split == "train" else 12
        for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
            ndir = ROOT / "data" / "datasets" / vcat / split / "normal"
            for p in sorted(ndir.glob("*.*"))[:n_visa]:
                rgb = _load_rgb(p)
                for _ in range(3 if split == "train" else 2):
                    rx, ry, rw = float(rng.uniform(0.18, 0.82)), float(rng.uniform(0.18, 0.82)), float(rng.uniform(0.08, 0.18))
                    crops.append(_crop_box_128(rgb, rx, ry, rw, rw))
                    labels.append(0)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _collect_visa_anomaly_crops(manifest: dict[str, Any], split: str) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    crops, labels = [], []
    for r in manifest.get("visa_anomaly_records", []):
        if r["split"] != split:
            continue
        cid = cls_to_id.get(r["unified_class"])
        if cid is None or cid == 0:
            continue
        rgb = _load_rgb(ROOT / r["rel_path"])
        b = r["bbox_norm"]
        crops.append(_crop_box_128(rgb, b["xc"], b["yc"], b["w"], b["h"]))
        labels.append(cid)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _collect_pcbsp_crops(manifest: dict[str, Any], split: str, rng: np.random.Generator, per_cls_cap: int) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    buckets: dict[int, list[Path]] = {i: [] for i in range(len(TRAINED_CLASSES))}
    for r in manifest["pcbsp_records"]:
        if r["split"] != split:
            continue
        cid = cls_to_id.get(r["unified_class"])
        if cid is not None:
            buckets[cid].append(ROOT / r["rel_path"])
    crops, labels = [], []
    for cid in sorted(buckets):
        paths = buckets[cid]
        if len(paths) > per_cls_cap:
            idxs = rng.choice(len(paths), size=per_cls_cap, replace=False)
            paths = [paths[int(k)] for k in idxs]
        for p in paths:
            rgb = _load_rgb(p)
            lb, _ = preprocess_image(rgb, target_size=ROI_SIZE)
            crops.append(lb)
            labels.append(cid)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _collect_v5_wiki_crops(manifest: dict[str, Any], rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Extract multi-scale crops from the 31 NEW real Wikimedia Commons train-only photos."""
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    crops, labels = [], []
    for r in manifest.get("v5_wikimedia_train_records", []):
        cid = cls_to_id.get(r["verified_category"])
        if cid is None:
            continue
        rgb = _load_rgb(ROOT / r["local_rel_path"])
        # Always include full-frame view (teaches studio white borders & global board geometry!)
        lb_full, _ = preprocess_image(rgb, target_size=ROI_SIZE)
        repeats = 6 if cid == 1 else (4 if cid == 8 else 3)
        for _ in range(repeats):
            crops.append(lb_full)
            labels.append(cid)
        # Add random interior multi-scale crops (connectors, headers, silkscreen, caps, scorched areas)
        n_sub = 12 if cid == 0 else (10 if cid == 1 else 6)
        for _ in range(n_sub):
            rx = float(rng.uniform(0.22, 0.78))
            ry = float(rng.uniform(0.22, 0.78))
            rw = float(rng.uniform(0.28, 0.62))
            rh = float(rng.uniform(0.28, 0.62))
            crops.append(_crop_box_128(rgb, rx, ry, rw, rh))
            labels.append(cid)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _crops_to_tensor(crops_u8: np.ndarray, augment: bool, rng: np.random.Generator) -> torch.Tensor:
    out = crops_u8.astype(np.float32) / 255.0
    if augment:
        for i in range(len(out)):
            if rng.random() < 0.5:
                out[i] = np.fliplr(out[i])
            if rng.random() < 0.5:
                out[i] = np.flipud(out[i])
            k = int(rng.integers(0, 4))
            if k:
                out[i] = np.rot90(out[i], k)
            gain = rng.uniform(0.85, 1.15, size=(1, 1, 3)).astype(np.float32)
            bias = float(rng.uniform(-0.05, 0.05))
            out[i] = np.clip(out[i] * gain + bias, 0.0, 1.0)
    out = (out - _IMAGENET_MEAN) / _IMAGENET_STD
    return torch.from_numpy(out).permute(0, 3, 1, 2)


def _predict_probs(model: Any, crops: np.ndarray, temp: float, rng: np.random.Generator) -> np.ndarray:
    if len(crops) == 0:
        return np.empty((0, len(TRAINED_CLASSES)), dtype=np.float32)
    t_all = _crops_to_tensor(crops, augment=False, rng=rng)
    parts = []
    model.eval()
    with torch.no_grad():
        for s in range(0, len(t_all), 64):
            parts.append(torch.softmax(model(t_all[s : s + 64]) / max(temp, 1e-3), dim=1).numpy())
    return np.concatenate(parts, axis=0)


def _metrics_bundle(y_true: np.ndarray, probs: np.ndarray, name: str) -> dict[str, Any]:
    if len(y_true) == 0:
        return {"name": name, "sample_count": 0}
    preds = probs.argmax(axis=1)
    rep = classification_report(
        y_true, preds, labels=list(range(len(TRAINED_CLASSES))), target_names=list(TRAINED_CLASSES),
        output_dict=True, zero_division=0,
    )
    cm = confusion_matrix(y_true, preds, labels=list(range(len(TRAINED_CLASSES)))).tolist()
    bin_m = evaluate_predictions((y_true > 0).astype(int), 1.0 - probs[:, 0], threshold=0.50).to_dict()
    correct = int(np.sum(preds == y_true))
    return {
        "name": name, "sample_count": int(len(y_true)),
        "accuracy": round(float(rep["accuracy"]), 4),
        "accuracy_95_wilson_ci": _wilson_ci(correct, len(y_true)),
        "macro_f1": round(float(rep["macro avg"]["f1-score"]), 4),
        "weighted_f1": round(float(rep["weighted avg"]["f1-score"]), 4),
        "binary_metrics": bin_m, "per_class": rep, "confusion_matrix": cm,
        "classes": list(TRAINED_CLASSES),
    }


def _train_constrained_rl(
    states: np.ndarray, y_bin: np.ndarray, is_crit: np.ndarray,
    cm: TriageCostMatrix, max_esc_rate: float = 0.15, episodes: int = 120, seed: int = 42,
) -> tuple[RLTriagePolicy, list[dict[str, float]]]:
    """Lagrangian constrained contextual bandit: penalizes escalation rate above `max_esc_rate`."""
    n, d = states.shape
    rng = np.random.default_rng(seed)
    w = np.zeros((3, d), dtype=np.float64)
    # Initialize gently from p_defect so policy starts sensible instead of trivial 100% review!
    w[ACTION_AUTO_PASS, 0] = 1.0
    w[ACTION_AUTO_PASS, 1] = -3.0
    w[ACTION_AUTO_FAIL, 0] = -1.0
    w[ACTION_AUTO_FAIL, 1] = 3.0
    w[ACTION_ESCALATE_REVIEW, 0] = -0.3
    lam = 0.0
    baseline = -2.0
    hist = []
    lr = 0.15
    for ep in range(1, episodes + 1):
        perm = rng.permutation(n)
        grad = np.zeros_like(w)
        ep_r, ep_esc = [], []
        for idx in perm:
            s = states[idx].astype(np.float64)
            z = w @ s
            z -= np.max(z)
            probs = np.exp(np.clip(z, -30, 30))
            probs /= np.sum(probs)
            a = int(rng.choice(3, p=probs))
            r_raw = cm.reward(a, int(y_bin[idx]), bool(is_crit[idx]))
            esc_i = 1.0 if a == ACTION_ESCALATE_REVIEW else 0.0
            # Lagrangian reward subtracts dual penalty on escalation!
            r = r_raw - lam * esc_i
            ep_r.append(r_raw)
            ep_esc.append(esc_i)
            adv = (r - baseline) / 25.0
            oh = np.zeros(3, dtype=np.float64)
            oh[a] = 1.0
            grad += adv * np.outer(oh - probs, s)
        grad /= max(n, 1)
        w += lr * grad
        esc_rate = float(np.mean(ep_esc))
        lam = max(0.0, min(60.0, lam + 1.5 * (esc_rate - max_esc_rate)))
        mr = float(np.mean(ep_r))
        baseline = 0.85 * baseline + 0.15 * mr
        if ep in (1, 30, 60, 90, episodes):
            hist.append({"episode": float(ep), "mean_reward": round(mr, 3), "esc_rate": round(esc_rate, 3), "lambda": round(lam, 2)})
    return RLTriagePolicy(weights=w.astype(np.float32), cost_matrix=cm, version="rl_constrained_lagrangian_v2"), hist


def _render_heatmap(prob_map: np.ndarray) -> np.ndarray:
    u8 = np.clip(prob_map * 255.0, 0, 255).astype(np.uint8)
    return cv2.cvtColor(cv2.applyColorMap(u8, cv2.COLORMAP_INFERNO), cv2.COLOR_BGR2RGB)


def _save_preview(rgb: np.ndarray, path: Path, max_side: int = 800) -> None:
    h, w = rgb.shape[:2]
    if max(h, w) > max_side:
        sc = max_side / float(max(h, w))
        rgb = cv2.resize(rgb, (max(1, round(w * sc)), max(1, round(h * sc))), interpolation=cv2.INTER_AREA)
    Image.fromarray(rgb).save(path, format="JPEG", quality=84, optimize=True)


def _eval_image_set(
    recs: list[dict[str, Any]], id_key: str, models: dict[str, Any], assets_dir: Path, prefix: str,
) -> list[dict[str, Any]]:
    out = []
    for rec in recs:
        cid = rec[id_key]
        img_p = ROOT / rec["local_rel_path"]
        rgb = _load_rgb(img_p)
        mk = detect_markup_contamination(rgb)
        excl = build_markup_exclusion_mask(rgb, mk)
        cc = detect_composite_collage(rgb)
        pin_res = None if cc.is_composite else inspect_header_pins(rgb).to_dict()
        burn_sal = compute_burn_saliency_mask(rgb)

        per_m: dict[str, Any] = {}
        preds_obj = {}
        for mkey, det in models.items():
            po = det.predict(rgb, exclude_mask=excl)
            preds_obj[mkey] = po
            regs = [r.to_dict() for r in po.regions[:4]]
            for rr in regs:
                x0, y0 = max(0, rr["x"]), max(0, rr["y"])
                x1, y1 = min(rgb.shape[1], x0 + rr["width"]), min(rgb.shape[0], y0 + rr["height"])
                sal_f = float(burn_sal[y0:y1, x0:x1].mean()) if (burn_sal is not None and x1 > x0 and y1 > y0) else 0.0
                rr["thermal_saliency_fraction"] = round(sal_f, 4)
            per_m[mkey] = {
                "model_version": po.model_version,
                "image_defect_probability": round(float(po.image_defect_probability), 4),
                "anomaly_detected": bool(po.anomaly_detected),
                "affected_area_pct": round(float(po.affected_area_pct), 4),
                "primary_category_key": regs[0]["category_key"] if regs else po.primary_category_key,
                "primary_confidence": round(float(regs[0]["classification_confidence"]), 4) if regs else 0.0,
                "region_count": len(po.regions),
                "inference_ms": round(float(po.inference_ms), 2),
                "regions": regs,
            }

        # Save JPEG preview assets (compact & crisp for PDF!)
        a_orig = assets_dir / f"{prefix}_{cid}_orig.jpg"
        a_v3 = assets_dir / f"{prefix}_{cid}_v3.jpg"
        a_v4 = assets_dir / f"{prefix}_{cid}_v4.jpg"
        a_v5 = assets_dir / f"{prefix}_{cid}_v5.jpg"
        a_hm = assets_dir / f"{prefix}_{cid}_hm.jpg"
        a_msk = assets_dir / f"{prefix}_{cid}_msk.jpg"
        _save_preview(rgb, a_orig)
        _save_preview(render_classified_defect_overlay(rgb, preds_obj["v3"].binary_mask_full, [r.to_dict() for r in preds_obj["v3"].regions], mk.markup_regions), a_v3)
        _save_preview(render_classified_defect_overlay(rgb, preds_obj["v4"].binary_mask_full, [r.to_dict() for r in preds_obj["v4"].regions], mk.markup_regions), a_v4)
        _save_preview(render_classified_defect_overlay(rgb, preds_obj["v5"].binary_mask_full, [r.to_dict() for r in preds_obj["v5"].regions], mk.markup_regions), a_v5)
        _save_preview(_render_heatmap(preds_obj["v5"].defect_prob_map_full), a_hm)
        _save_preview(np.repeat((preds_obj["v5"].binary_mask_full > 0).astype(np.uint8)[:, :, None] * 255, 3, axis=2), a_msk)

        gt_cat = rec["verified_category"]
        gt_bin = int(rec["binary_is_defect"])
        is_comp = bool(rec["is_composite_challenge"])
        s5 = per_m["v5"]
        if is_comp:
            verdict = "VERIFIED CORRECT" if cc.is_composite else "FALSE NEGATIVE"
        elif gt_bin == 0:
            verdict = "VERIFIED CORRECT" if not s5["anomaly_detected"] else "FALSE POSITIVE"
        elif not s5["anomaly_detected"]:
            verdict = "FALSE NEGATIVE"
        elif s5["primary_category_key"] == gt_cat:
            verdict = "VERIFIED CORRECT"
        elif s5["primary_category_key"] == "unclassified":
            verdict = "PARTIALLY CORRECT"
        else:
            verdict = "MISCLASSIFIED"

        out.append({
            "id": cid,
            "original_filename": rec["original_filename"],
            "license": rec["license"],
            "author": rec.get("author", "unknown"),
            "resolution": rec["resolution"],
            "original_resolution": rec.get("original_resolution", rec["resolution"]),
            "sha256": rec["sha256"],
            "board_group_id": rec.get("board_group_id", cid),
            "verified_category": gt_cat,
            "binary_is_defect": gt_bin,
            "is_composite_challenge": is_comp,
            "human_inspection_note": rec.get("human_inspection_note", ""),
            "composite_check": cc.to_dict(),
            "markup_detected": mk.markup_detected,
            "pin_inspection": pin_res,
            **per_m,
            "v5_verdict": verdict,
            "assets": {
                "orig": a_orig.relative_to(ROOT).as_posix(),
                "v3": a_v3.relative_to(ROOT).as_posix(),
                "v4": a_v4.relative_to(ROOT).as_posix(),
                "v5": a_v5.relative_to(ROOT).as_posix(),
                "heatmap": a_hm.relative_to(ROOT).as_posix(),
                "mask": a_msk.relative_to(ROOT).as_posix(),
            },
        })
    return out


def _summarize_ext(items: list[dict[str, Any]], key: str, thr: float) -> dict[str, Any]:
    single = [x for x in items if not x["is_composite_challenge"]]
    yb = np.array([x["binary_is_defect"] for x in single], dtype=np.int64)
    sc = np.array([x[key]["image_defect_probability"] for x in single], dtype=np.float64)
    bm = evaluate_predictions(yb, sc, threshold=thr).to_dict()
    cat_ok = sum(1 for x in single if x["binary_is_defect"] == 1 and x[key]["primary_category_key"] == x["verified_category"])
    norm_ok = sum(1 for x in single if x["binary_is_defect"] == 0 and (x[key]["primary_category_key"] == "normal" or not x[key]["anomaly_detected"]))
    def_n = sum(1 for x in single if x["binary_is_defect"] == 1)
    norm_n = sum(1 for x in single if x["binary_is_defect"] == 0)
    return {
        "binary_metrics": bm,
        "defect_exact_hits": cat_ok,
        "defect_total": def_n,
        "defect_exact_rate": round(cat_ok / max(def_n, 1), 4),
        "normal_pass_or_normal_cls": norm_ok,
        "normal_total": norm_n,
    }


def main() -> int:
    t0 = time.perf_counter()
    settings = get_settings()
    manifest = json.loads((ROOT / "data/datasets/pcb_unified_manifest_v5.json").read_text(encoding="utf-8"))
    chal_mf = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))
    seal_mf = json.loads((ROOT / "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json").read_text(encoding="utf-8"))

    v2_path = settings.models_dir / "pcb_defect_detector_v2.pt"
    v3_path = settings.models_dir / "pcb_defect_detector_v3.pt"
    v4_path = settings.models_dir / "pcb_defect_detector_v4.pt"
    v2_det = SupervisedPCBDefectDetectorV2(v2_path)
    v3_det = SupervisedPCBDefectDetectorV2(v3_path)
    v4_det = SupervisedPCBDefectDetectorV2(v4_path)
    v2_raw = torch.load(v2_path, map_location="cpu", weights_only=True)

    rng = np.random.default_rng(20270105)
    print("[1/6] Extracting V5 balanced crops (V3 clean + PCBSP 175/cls + ALL solder_void + VisA anom + 31 Wikimedia)...", flush=True)
    rare_caps = {"solder_void": 900, "burn": 600, "physical_damage": 600}
    tr_s, tr_ys = _collect_solder_and_visa_crops(manifest, "train", rng, per_cls_cap=320, rare_caps=rare_caps)
    tr_p, tr_yp = _collect_pcbsp_crops(manifest, "train", rng, per_cls_cap=175)
    tr_v, tr_yv = _collect_visa_anomaly_crops(manifest, "train")
    tr_w, tr_yw = _collect_v5_wiki_crops(manifest, rng)
    tr_crops = np.concatenate([tr_s, tr_p, tr_v, tr_w], axis=0)
    tr_y = np.concatenate([tr_ys, tr_yp, tr_yv, tr_yw], axis=0)
    del tr_s, tr_p, tr_v, tr_w
    gc.collect()

    va_s, va_ys = _collect_solder_and_visa_crops(manifest, "val", rng, per_cls_cap=9999)
    va_p, va_yp = _collect_pcbsp_crops(manifest, "val", rng, per_cls_cap=120)
    va_v, va_yv = _collect_visa_anomaly_crops(manifest, "val")
    va_crops = np.concatenate([va_s, va_p, va_v], axis=0)
    va_y = np.concatenate([va_ys, va_yp, va_yv], axis=0)
    del va_s, va_p, va_v
    gc.collect()

    print(f"  V5 Train crops: {len(tr_crops)} | counts={np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)
    print(f"  V5 Val crops:   {len(va_crops)} | counts={np.bincount(va_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)

    # [2/6] Train V5 Stage 2 with PROVEN Weighted CrossEntropy (NOT Focal CE!)
    s2_cache = ROOT / ".cache" / "pcb_defect_v5_stage2.pt"
    model = build_roi_mobilenet_classifier(num_classes=len(TRAINED_CLASSES))
    va_t = _crops_to_tensor(va_crops, augment=False, rng=rng)
    if s2_cache.exists():
        print(f"[2/6] Resuming V5 Stage 2 cache {s2_cache.name}...", flush=True)
        saved = torch.load(s2_cache, map_location="cpu", weights_only=True)
        best_state = saved["roi_state_dict"]
        s2_meta = saved["stage2_meta"]
        model.load_state_dict(best_state)
    else:
        print("[2/6] Training V5 Stage 2 (Weighted CE ls=0.04, 14 epochs, best val Macro F1)...", flush=True)
        pretrained, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
        model.features.load_state_dict(pretrained.features.state_dict())
        for p in model.features[:4].parameters():
            p.requires_grad = False

        counts = np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).astype(np.float32)
        cls_w = np.clip(np.sqrt(np.median(counts[counts > 0]) / np.maximum(counts, 1.0)), 0.55, 3.2)
        loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(cls_w, dtype=torch.float32), label_smoothing=0.04)
        opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=5e-4, weight_decay=1e-3)
        epochs = 14
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

        best_mf1 = -1.0
        best_state = None
        ep_hist = []
        bs = 32
        t_tr = time.perf_counter()
        for ep in range(1, epochs + 1):
            model.train()
            perm = rng.permutation(len(tr_crops))
            losses = []
            for s in range(0, len(tr_crops), bs):
                idxs = perm[s : s + bs]
                xb = _crops_to_tensor(tr_crops[idxs], augment=True, rng=rng)
                yb = torch.from_numpy(tr_y[idxs])
                opt.zero_grad()
                loss = loss_fn(model(xb), yb)
                loss.backward()
                opt.step()
                losses.append(float(loss.item()))
            sched.step()
            model.eval()
            vp_parts = []
            with torch.no_grad():
                for s in range(0, len(va_t), 64):
                    vp_parts.append(model(va_t[s : s + 64]).argmax(dim=1).numpy())
            mf1 = float(f1_score(va_y, np.concatenate(vp_parts), average="macro", zero_division=0))
            mloss = float(np.mean(losses))
            ep_hist.append({"epoch": ep, "train_loss": round(mloss, 4), "val_macro_f1": round(mf1, 4)})
            if mf1 > best_mf1:
                best_mf1 = mf1
                best_state = {k: v.clone() for k, v in model.state_dict().items()}
            print(f"    [V5] ep {ep:02d}/{epochs} ({time.perf_counter()-t_tr:.1f}s): loss={mloss:.4f} val_macro_f1={mf1:.4f} (best={best_mf1:.4f})", flush=True)

        model.load_state_dict(best_state)
        model.eval()
        with torch.no_grad():
            vl = torch.cat([model(va_t[s : s + 64]) for s in range(0, len(va_t), 64)], dim=0)
        vy_t = torch.from_numpy(va_y)
        best_temp, best_nll = 1.0, float("inf")
        for temp in np.linspace(0.6, 2.5, 39):
            nll = float(F.cross_entropy(vl / float(temp), vy_t).item())
            if nll < best_nll:
                best_nll, best_temp = nll, float(temp)

        s2_meta = {
            "val_macro_f1": round(best_mf1, 4),
            "roi_temperature": round(best_temp, 3),
            "val_normal_veto_threshold": 0.65,
            "val_class_conf_threshold": 0.40,
            "train_crop_count": int(len(tr_crops)),
            "val_crop_count": int(len(va_crops)),
            "loss": "WeightedCrossEntropy(label_smoothing=0.04)",
            "epoch_history": ep_hist,
        }
        torch.save({"roi_state_dict": best_state, "stage2_meta": s2_meta}, s2_cache)

    del tr_crops
    gc.collect()

    v5_path = settings.models_dir / "pcb_defect_detector_v5.pt"
    torch.save({"fpn_state_dict": v2_raw["fpn_state_dict"], "roi_state_dict": best_state}, v5_path)
    v5_sha = hashlib.sha256(v5_path.read_bytes()).hexdigest()
    v5_meta = {
        "model_version": "pcb_defect_detector_v5",
        "trained_at": datetime.now(UTC).isoformat(),
        "classes": list(TRAINED_CLASSES),
        "seg_input_size": v2_det.seg_input_size,
        "roi_size": ROI_SIZE,
        "seg_temperature": v2_det.seg_temperature,
        "roi_temperature": s2_meta["roi_temperature"],
        "val_defect_prob_threshold": v2_det.defect_prob_threshold,
        "val_normal_veto_threshold": s2_meta["val_normal_veto_threshold"],
        "val_class_conf_threshold": s2_meta["val_class_conf_threshold"],
        "val_macro_f1": s2_meta["val_macro_f1"],
        "val_pixel_dice": v2_det.meta.get("val_pixel_dice"),
        "stage2_meta": s2_meta,
        "checkpoint_sha256": v5_sha,
        "reused_stage1_from": "pcb_defect_detector_v2.pt",
        "dataset_manifest": "data/datasets/pcb_unified_manifest_v5.json",
    }
    v5_path.with_suffix(".json").write_text(json.dumps(v5_meta, indent=2), encoding="utf-8")
    v5_det = SupervisedPCBDefectDetectorV2(v5_path)
    print(f"[3/6] Saved V5 candidate: {v5_path.name} (sha={v5_sha[:12]}..., T={v5_det.roi_temperature}, val_mf1={v5_meta['val_macro_f1']})", flush=True)

    # [4/6] Locked Test Splits: V3 vs V4 vs V5
    print("[4/6] Evaluating FROZEN V3 vs V4 vs V5 on all 4 locked crop splits...", flush=True)
    erng = np.random.default_rng(777)
    te_clean_x, te_clean_y = _collect_solder_and_visa_crops(manifest, "test", erng, per_cls_cap=9999)
    te_pcbsp_x, te_pcbsp_y = _collect_pcbsp_crops(manifest, "test", erng, per_cls_cap=150)
    te_visa_x, te_visa_y = _collect_visa_anomaly_crops(manifest, "test")
    te_quar_x, te_quar_y = _collect_solder_and_visa_crops(manifest, "test", erng, per_cls_cap=9999, include_quarantined_only=True)

    v5_clean_probs = _predict_probs(v5_det.roi_model, te_clean_x, v5_det.roi_temperature, erng)
    comparisons = {
        "v3_clean_test": {
            "v3": _metrics_bundle(te_clean_y, _predict_probs(v3_det.roi_model, te_clean_x, v3_det.roi_temperature, erng), "V3"),
            "v4": _metrics_bundle(te_clean_y, _predict_probs(v4_det.roi_model, te_clean_x, v4_det.roi_temperature, erng), "V4"),
            "v5": _metrics_bundle(te_clean_y, v5_clean_probs, "V5"),
        },
        "pcbsp_locked_test": {
            "v3": _metrics_bundle(te_pcbsp_y, _predict_probs(v3_det.roi_model, te_pcbsp_x, v3_det.roi_temperature, erng), "V3"),
            "v4": _metrics_bundle(te_pcbsp_y, _predict_probs(v4_det.roi_model, te_pcbsp_x, v4_det.roi_temperature, erng), "V4"),
            "v5": _metrics_bundle(te_pcbsp_y, _predict_probs(v5_det.roi_model, te_pcbsp_x, v5_det.roi_temperature, erng), "V5"),
        },
        "visa_anomaly_locked_test": {
            "v3": _metrics_bundle(te_visa_y, _predict_probs(v3_det.roi_model, te_visa_x, v3_det.roi_temperature, erng), "V3"),
            "v4": _metrics_bundle(te_visa_y, _predict_probs(v4_det.roi_model, te_visa_x, v4_det.roi_temperature, erng), "V4"),
            "v5": _metrics_bundle(te_visa_y, _predict_probs(v5_det.roi_model, te_visa_x, v5_det.roi_temperature, erng), "V5"),
        },
        "quarantined_synthetic_cutout_test": {
            "v3": _metrics_bundle(te_quar_y, _predict_probs(v3_det.roi_model, te_quar_x, v3_det.roi_temperature, erng), "V3"),
            "v4": _metrics_bundle(te_quar_y, _predict_probs(v4_det.roi_model, te_quar_x, v4_det.roi_temperature, erng), "V4"),
            "v5": _metrics_bundle(te_quar_y, _predict_probs(v5_det.roi_model, te_quar_x, v5_det.roi_temperature, erng), "V5"),
        },
    }

    # [5/6] Constrained Lagrangian RL Triage vs Analytical Bayes (escalation cap 15%!)
    print("[5/6] Running Constrained Lagrangian RL Triage (cap<=15%) vs Bayes optimal...", flush=True)
    va_probs_v5 = _predict_probs(v5_det.roi_model, va_crops, v5_det.roi_temperature, erng)
    va_states = np.stack([build_triage_state(p) for p in va_probs_v5], axis=0)
    va_bin = (va_y > 0).astype(np.int64)
    va_crit = np.isin(va_y, [1, 4, 8])
    cm = TriageCostMatrix(fn_cost=-100.0, fp_cost=-25.0, review_cost=-5.0, critical_fn_multiplier=1.5)
    rl_pol, rl_hist = _train_constrained_rl(va_states, va_bin, va_crit, cm, max_esc_rate=0.15, episodes=120, seed=42)

    te_states = np.stack([build_triage_state(p) for p in v5_clean_probs], axis=0)
    te_bin = (te_clean_y > 0).astype(np.int64)
    te_crit = np.isin(te_clean_y, [1, 4, 8])
    te_pd = 1.0 - v5_clean_probs[:, 0]
    te_cp = v5_clean_probs[:, 1] + v5_clean_probs[:, 4] + v5_clean_probs[:, 8]
    rl_acts = np.array([rl_pol.predict_action(s, deterministic=True)[0] for s in te_states], dtype=np.int64)
    bayes_acts = bayes_optimal_triage_actions(te_pd, te_cp, cost_matrix=cm)
    fixed_acts = np.where(te_pd >= 0.50, ACTION_AUTO_FAIL, ACTION_AUTO_PASS).astype(np.int64)
    band_acts = np.where(te_pd >= 0.70, ACTION_AUTO_FAIL, np.where(te_pd <= 0.25, ACTION_AUTO_PASS, ACTION_ESCALATE_REVIEW)).astype(np.int64)

    rl_report = {
        "policy_meta": rl_pol.to_dict(),
        "training_history": rl_hist,
        "locked_test_comparison": {
            "fixed_0_50": evaluate_triage_policy(fixed_acts, te_bin, te_crit, cm, "Fixed threshold 0.50"),
            "band_0_25_0_70": evaluate_triage_policy(band_acts, te_bin, te_crit, cm, "Static band [0.25, 0.70]"),
            "bayes_optimal": evaluate_triage_policy(bayes_acts, te_bin, te_crit, cm, "Analytical Bayes cost-optimal"),
            "constrained_rl_v2": evaluate_triage_policy(rl_acts, te_bin, te_crit, cm, "Constrained Lagrangian RL (cap<=15%)"),
        },
    }
    del va_crops
    gc.collect()

    # [6/6] Evaluate BOTH Historical Regression CHAL-01..33 AND NEW Sealed SEAL-01..20!
    print("[6/6] Evaluating CHAL-01..33 (historical regression) + SEAL-01..20 (NEW sealed external challenge)...", flush=True)
    out_dir = ROOT / "docs" / "validation" / "v5_remediation"
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    models = {"v3": v3_det, "v4": v4_det, "v5": v5_det}

    chal_items = _eval_image_set(chal_mf["records"], "challenge_id", models, assets_dir, "chal")
    seal_items = _eval_image_set(seal_mf["records"], "sealed_id", models, assets_dir, "seal")

    thr = float(v5_det.defect_prob_threshold)
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_time_s": round(time.perf_counter() - t0, 2),
        "rss_memory_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "v5_checkpoint_meta": v5_meta,
        "comparisons": comparisons,
        "rl_constrained_experiment": rl_report,
        "chal_regression_summary": {
            "total": len(chal_items),
            "collage_rejected": sum(1 for x in chal_items if x["is_composite_challenge"] and x["composite_check"]["is_composite"]),
            "single_collage_fp": sum(1 for x in chal_items if not x["is_composite_challenge"] and x["composite_check"]["is_composite"]),
            "v3": _summarize_ext(chal_items, "v3", thr),
            "v4": _summarize_ext(chal_items, "v4", thr),
            "v5": _summarize_ext(chal_items, "v5", thr),
            "v5_verdicts": {v: sum(1 for x in chal_items if x["v5_verdict"] == v) for v in sorted({x["v5_verdict"] for x in chal_items})},
        },
        "sealed_challenge_summary": {
            "total": len(seal_items),
            "collage_rejected": sum(1 for x in seal_items if x["is_composite_challenge"] and x["composite_check"]["is_composite"]),
            "single_collage_fp": sum(1 for x in seal_items if not x["is_composite_challenge"] and x["composite_check"]["is_composite"]),
            "v3": _summarize_ext(seal_items, "v3", thr),
            "v4": _summarize_ext(seal_items, "v4", thr),
            "v5": _summarize_ext(seal_items, "v5", thr),
            "v5_verdicts": {v: sum(1 for x in seal_items if x["v5_verdict"] == v) for v in sorted({x["v5_verdict"] for x in seal_items})},
        },
        "chal_regression_records": chal_items,
        "sealed_challenge_records": seal_items,
    }
    out_j = out_dir / "v3_v4_v5_complete_remediation_results.json"
    out_j.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== LOCKED CROP SPLITS (V3 vs V4 vs V5) ===")
    for sp, d in comparisons.items():
        print(f"  {sp:35s} (n={d['v5']['sample_count']:4d}): V3={d['v3']['accuracy']:.4f} (mf1={d['v3']['macro_f1']:.4f}) | V4={d['v4']['accuracy']:.4f} (mf1={d['v4']['macro_f1']:.4f}) | V5={d['v5']['accuracy']:.4f} (mf1={d['v5']['macro_f1']:.4f})")
    print("\n=== V3 CLEAN TEST PER-CLASS F1 (V3 -> V4 -> V5) ===")
    for c in TRAINED_CLASSES:
        f3 = comparisons["v3_clean_test"]["v3"]["per_class"][c]["f1-score"]
        f4 = comparisons["v3_clean_test"]["v4"]["per_class"][c]["f1-score"]
        f5 = comparisons["v3_clean_test"]["v5"]["per_class"][c]["f1-score"]
        sup = int(comparisons["v3_clean_test"]["v5"]["per_class"][c]["support"])
        print(f"  {c:20s}: V3={f3:.3f} | V4={f4:.3f} | V5={f5:.3f} (n={sup})")
    print("\n=== CHAL-01..33 REGRESSION (0% in V5 train!) ===")
    cs = report["chal_regression_summary"]
    print(f"  Collage gate: {cs['collage_rejected']}/1 caught, single-board FP: {cs['single_collage_fp']}/32")
    for mk in ("v3", "v4", "v5"):
        m = cs[mk]
        print(f"  {mk.upper()}: AUROC={m['binary_metrics']['auroc']} FPR={m['binary_metrics']['fpr']:.3f} R={m['binary_metrics']['recall']:.3f} | defect_exact={m['defect_exact_hits']}/{m['defect_total']} ({m['defect_exact_rate']*100:.1f}%) | norm_ok={m['normal_pass_or_normal_cls']}/{m['normal_total']}")
    print("\n=== NEW SEALED EXTERNAL CHALLENGE SEAL-01..20 ===")
    ss = report["sealed_challenge_summary"]
    print(f"  Collage gate: {ss['collage_rejected']}/1 caught, single-board FP: {ss['single_collage_fp']}/19")
    for mk in ("v3", "v4", "v5"):
        m = ss[mk]
        print(f"  {mk.upper()}: AUROC={m['binary_metrics']['auroc']} FPR={m['binary_metrics']['fpr']:.3f} R={m['binary_metrics']['recall']:.3f} | defect_exact={m['defect_exact_hits']}/{m['defect_total']} ({m['defect_exact_rate']*100:.1f}%) | norm_ok={m['normal_pass_or_normal_cls']}/{m['normal_total']}")
    print("\n=== CONSTRAINED RL vs BAYES (locked test, lower cost better) ===")
    for k, v in rl_report["locked_test_comparison"].items():
        print(f"  {k:22s}: cost={v['total_cost_per_1000_boards']:7.1f} | FN_esc={v['escaped_fn_count']:2d} | rev={v['human_escalation_rate']*100:.1f}%")
    print(f"\nSaved: {out_j}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
