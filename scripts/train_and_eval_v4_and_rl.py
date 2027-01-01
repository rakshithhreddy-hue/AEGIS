"""Train & Calibrate AEGIS V4 Candidate + RL Triage Research + 33-Image Challenge Eval.

Strict invariants:
- Preserves V2 (`pcb_defect_detector_v2.pt`) and V3 (`pcb_defect_detector_v3.pt`) UNTOUCHED.
- External 33-image challenge set (`CHAL-01..CHAL-33`) is NEVER used for training or threshold tuning.
- RL triage policy (`rl_triage_reinforce_v1`) is trained strictly on `val` and compared honestly
  against Bayes cost-optimal and fixed-threshold baselines on locked `test`.
- Active-learning queue marks `auto_labeling_allowed=False` and requires human approval.
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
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
from aegis.engines.active_learning import (
    AcquisitionCandidate,
    ActiveLearningQueue,
    compute_uncertainty_scores,
    score_acquisition,
    select_informative_candidates,
)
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
    ACTION_NAMES,
    TriageCostMatrix,
    bayes_optimal_triage_actions,
    build_triage_state,
    evaluate_triage_policy,
    train_reinforce_triage_policy,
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


class FocalCrossEntropyLoss(nn.Module):
    def __init__(self, weight: torch.Tensor | None = None, gamma: float = 1.5, label_smoothing: float = 0.03) -> None:
        super().__init__()
        self.weight = weight
        self.gamma = gamma
        self.label_smoothing = label_smoothing

    def forward(self, logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
        ce = F.cross_entropy(logits, targets, weight=self.weight, label_smoothing=self.label_smoothing, reduction="none")
        pt = torch.exp(-F.cross_entropy(logits, targets, reduction="none").clamp(max=20.0))
        return (((1.0 - pt) ** self.gamma) * ce).mean()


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
    manifest: dict[str, Any],
    split: str,
    rng: np.random.Generator,
    per_cls_cap: int,
    *,
    include_quarantined_only: bool = False,
    rare_boost_caps: dict[str, int] | None = None,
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

    chosen_by_path: dict[Path, list[tuple[int, dict[str, Any]]]] = {}
    for cid, entries in buckets.items():
        cap = (rare_boost_caps or {}).get(TRAINED_CLASSES[cid], per_cls_cap)
        if len(entries) > cap:
            idxs = rng.choice(len(entries), size=cap, replace=False)
            entries = [entries[int(k)] for k in idxs]
        for p, b in entries:
            chosen_by_path.setdefault(p, []).append((cid, b))

    crops, labels = [], []
    for p, lst in chosen_by_path.items():
        rgb = _load_rgb(p)
        for cid, b in lst:
            crops.append(_crop_box_128(rgb, b["xc"], b["yc"], b["w"], b["h"]))
            labels.append(cid)
        if not include_quarantined_only and (split != "train" or rng.random() < 0.35):
            for _ in range(4):
                rx = float(rng.uniform(0.15, 0.85))
                ry = float(rng.uniform(0.15, 0.85))
                rw = float(rng.uniform(0.08, 0.16))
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
                    rx = float(rng.uniform(0.18, 0.82))
                    ry = float(rng.uniform(0.18, 0.82))
                    rw = float(rng.uniform(0.08, 0.18))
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
            # Stronger illumination + slight white-balance jitter for real-world camera invariance
            gain = rng.uniform(0.82, 1.18, size=(1, 1, 3)).astype(np.float32)
            bias = float(rng.uniform(-0.06, 0.06))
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
        "name": name,
        "sample_count": int(len(y_true)),
        "accuracy": round(float(rep["accuracy"]), 4),
        "accuracy_95_wilson_ci": _wilson_ci(correct, len(y_true)),
        "macro_f1": round(float(rep["macro avg"]["f1-score"]), 4),
        "weighted_f1": round(float(rep["weighted avg"]["f1-score"]), 4),
        "binary_metrics": bin_m,
        "per_class": rep,
        "confusion_matrix": cm,
        "classes": list(TRAINED_CLASSES),
    }


def _render_heatmap(prob_map: np.ndarray) -> np.ndarray:
    u8 = np.clip(prob_map * 255.0, 0, 255).astype(np.uint8)
    bgr = cv2.applyColorMap(u8, cv2.COLORMAP_INFERNO)
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _save_preview(rgb: np.ndarray, path: Path, max_side: int = 960) -> None:
    h, w = rgb.shape[:2]
    if max(h, w) > max_side:
        scale = max_side / float(max(h, w))
        rgb = cv2.resize(rgb, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    Image.fromarray(rgb).save(path, format="PNG", optimize=True)


def _draw_pin_boxes(rgb: np.ndarray, pin_res: dict[str, Any] | None) -> np.ndarray:
    out = rgb.copy()
    if not pin_res or not pin_res.get("findings"):
        return out
    for f in pin_res["findings"]:
        x, y, w, h = int(f["x"]), int(f["y"]), int(f["width"]), int(f["height"])
        cv2.rectangle(out, (x, y), (x + w, y + h), (34, 211, 238), max(3, min(out.shape[:2]) // 200))
    return out


def main() -> int:
    t0 = time.perf_counter()
    settings = get_settings()
    manifest = json.loads((ROOT / "data/datasets/pcb_unified_manifest_v4.json").read_text(encoding="utf-8"))
    chal_mf = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))

    v2_path = settings.models_dir / "pcb_defect_detector_v2.pt"
    v3_path = settings.models_dir / "pcb_defect_detector_v3.pt"
    v2_det = SupervisedPCBDefectDetectorV2(v2_path)
    v3_det = SupervisedPCBDefectDetectorV2(v3_path)
    v2_raw = torch.load(v2_path, map_location="cpu", weights_only=True)

    rng = np.random.default_rng(20270102)
    print("[1/6] Extracting clean V4 train & val crops (with real pixel-masked VisA anomalies + rare-class balance)...", flush=True)
    # Remove artificial bottleneck on solder_void, burn, physical_damage; cap PCBSP to avoid drowning solder_void
    rare_caps = {"solder_void": 800, "burn": 600, "physical_damage": 600, "oxidation": 500}
    tr_s, tr_ys = _collect_solder_and_visa_crops(manifest, "train", rng, per_cls_cap=320, rare_boost_caps=rare_caps)
    tr_p, tr_yp = _collect_pcbsp_crops(manifest, "train", rng, per_cls_cap=140)
    tr_v, tr_yv = _collect_visa_anomaly_crops(manifest, "train")
    tr_crops = np.concatenate([tr_s, tr_p, tr_v], axis=0)
    tr_y = np.concatenate([tr_ys, tr_yp, tr_yv], axis=0)
    del tr_s, tr_p, tr_v
    gc.collect()

    va_s, va_ys = _collect_solder_and_visa_crops(manifest, "val", rng, per_cls_cap=9999)
    va_p, va_yp = _collect_pcbsp_crops(manifest, "val", rng, per_cls_cap=120)
    va_v, va_yv = _collect_visa_anomaly_crops(manifest, "val")
    va_crops = np.concatenate([va_s, va_p, va_v], axis=0)
    va_y = np.concatenate([va_ys, va_yp, va_yv], axis=0)
    del va_s, va_p, va_v
    gc.collect()

    print(f"  V4 Train crops: {len(tr_crops)} | counts={np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)
    print(f"  V4 Val crops:   {len(va_crops)} | counts={np.bincount(va_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)

    # [2/6] Train V4 Stage 2 ROI Classifier with Focal CE Loss + Stronger Augmentation (preserve V3!)
    s2_cache = ROOT / ".cache" / "pcb_defect_v4_stage2.pt"
    model = build_roi_mobilenet_classifier(num_classes=len(TRAINED_CLASSES))
    va_t = _crops_to_tensor(va_crops, augment=False, rng=rng)
    if s2_cache.exists():
        print(f"[2/6] Resuming V4 Stage 2 cache {s2_cache.name}...", flush=True)
        saved = torch.load(s2_cache, map_location="cpu", weights_only=True)
        best_state = saved["roi_state_dict"]
        s2_meta = saved["stage2_meta"]
        model.load_state_dict(best_state)
    else:
        print("[2/6] Training V4 Stage 2 (Focal CE gamma=1.5 + lighting jitter + VisA anomalies, 16 epochs)...", flush=True)
        pretrained, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
        model.features.load_state_dict(pretrained.features.state_dict())
        for p in model.features[:3].parameters():
            p.requires_grad = False

        counts = np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).astype(np.float32)
        cls_w = np.clip(np.sqrt(np.median(counts[counts > 0]) / np.maximum(counts, 1.0)), 0.55, 3.8)
        loss_fn = FocalCrossEntropyLoss(weight=torch.tensor(cls_w, dtype=torch.float32), gamma=1.5, label_smoothing=0.03)
        opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=5e-4, weight_decay=1e-3)
        epochs = 16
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
            print(f"    [V4] ep {ep:02d}/{epochs} ({time.perf_counter()-t_tr:.1f}s): loss={mloss:.4f} val_macro_f1={mf1:.4f} (best={best_mf1:.4f})", flush=True)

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
            "loss": "FocalCrossEntropy(gamma=1.5, label_smoothing=0.03)",
            "epoch_history": ep_hist,
        }
        torch.save({"roi_state_dict": best_state, "stage2_meta": s2_meta}, s2_cache)

    del tr_crops
    gc.collect()

    # Save V4 checkpoint cleanly (V2 & V3 untouched!)
    v4_path = settings.models_dir / "pcb_defect_detector_v4.pt"
    torch.save({"fpn_state_dict": v2_raw["fpn_state_dict"], "roi_state_dict": best_state}, v4_path)
    v4_sha = hashlib.sha256(v4_path.read_bytes()).hexdigest()
    v4_meta = {
        "model_version": "pcb_defect_detector_v4",
        "trained_at": datetime.now(timezone.utc).isoformat(),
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
        "checkpoint_sha256": v4_sha,
        "reused_stage1_from": "pcb_defect_detector_v2.pt",
        "dataset_manifest": "data/datasets/pcb_unified_manifest_v4.json",
    }
    v4_path.with_suffix(".json").write_text(json.dumps(v4_meta, indent=2), encoding="utf-8")
    v4_det = SupervisedPCBDefectDetectorV2(v4_path)
    print(f"[3/6] Saved V4 checkpoint: {v4_path.name} (sha={v4_sha[:12]}..., T={v4_det.roi_temperature}, val_macro_f1={v4_meta['val_macro_f1']})", flush=True)

    # [4/6] Locked Test Comparisons: FROZEN V2 vs FROZEN V3 vs FROZEN V4
    print("[4/6] Evaluating FROZEN V2 vs V3 vs V4 on locked test splits...", flush=True)
    erng = np.random.default_rng(777)
    te_clean_x, te_clean_y = _collect_solder_and_visa_crops(manifest, "test", erng, per_cls_cap=9999)
    te_pcbsp_x, te_pcbsp_y = _collect_pcbsp_crops(manifest, "test", erng, per_cls_cap=150)
    te_visa_x, te_visa_y = _collect_visa_anomaly_crops(manifest, "test")
    te_quar_x, te_quar_y = _collect_solder_and_visa_crops(manifest, "test", erng, per_cls_cap=9999, include_quarantined_only=True)

    v4_clean_probs = _predict_probs(v4_det.roi_model, te_clean_x, v4_det.roi_temperature, erng)
    comparisons = {
        "v3_clean_test": {
            "v2": _metrics_bundle(te_clean_y, _predict_probs(v2_det.roi_model, te_clean_x, v2_det.roi_temperature, erng), "V2 on V3 clean test"),
            "v3": _metrics_bundle(te_clean_y, _predict_probs(v3_det.roi_model, te_clean_x, v3_det.roi_temperature, erng), "V3 on V3 clean test"),
            "v4": _metrics_bundle(te_clean_y, v4_clean_probs, "V4 on V3 clean test"),
        },
        "pcbsp_locked_test": {
            "v2": _metrics_bundle(te_pcbsp_y, _predict_probs(v2_det.roi_model, te_pcbsp_x, v2_det.roi_temperature, erng), "V2 on PCBSPDefect locked test"),
            "v3": _metrics_bundle(te_pcbsp_y, _predict_probs(v3_det.roi_model, te_pcbsp_x, v3_det.roi_temperature, erng), "V3 on PCBSPDefect locked test"),
            "v4": _metrics_bundle(te_pcbsp_y, _predict_probs(v4_det.roi_model, te_pcbsp_x, v4_det.roi_temperature, erng), "V4 on PCBSPDefect locked test"),
        },
        "visa_anomaly_locked_test": {
            "v2": _metrics_bundle(te_visa_y, _predict_probs(v2_det.roi_model, te_visa_x, v2_det.roi_temperature, erng), "V2 on VisA anomaly locked test"),
            "v3": _metrics_bundle(te_visa_y, _predict_probs(v3_det.roi_model, te_visa_x, v3_det.roi_temperature, erng), "V3 on VisA anomaly locked test"),
            "v4": _metrics_bundle(te_visa_y, _predict_probs(v4_det.roi_model, te_visa_x, v4_det.roi_temperature, erng), "V4 on VisA anomaly locked test"),
        },
        "quarantined_synthetic_cutout_test": {
            "v2": _metrics_bundle(te_quar_y, _predict_probs(v2_det.roi_model, te_quar_x, v2_det.roi_temperature, erng), "V2 on quarantined cutout test"),
            "v3": _metrics_bundle(te_quar_y, _predict_probs(v3_det.roi_model, te_quar_x, v3_det.roi_temperature, erng), "V3 on quarantined cutout test"),
            "v4": _metrics_bundle(te_quar_y, _predict_probs(v4_det.roi_model, te_quar_x, v4_det.roi_temperature, erng), "V4 on quarantined cutout test"),
        },
    }

    # [5/6] Experimental Contextual-Bandit REINFORCE Triage Policy (trained strictly on val!)
    print("[5/6] Training & evaluating experimental RL Triage Policy (REINFORCE on val -> locked test)...", flush=True)
    va_probs_v4 = _predict_probs(v4_det.roi_model, va_crops, v4_det.roi_temperature, erng)
    va_states = np.stack([build_triage_state(p) for p in va_probs_v4], axis=0)
    va_bin = (va_y > 0).astype(np.int64)
    va_crit = np.isin(va_y, [1, 4, 8])  # burn, solder_bridge, physical_damage

    cm = TriageCostMatrix(fn_cost=-100.0, fp_cost=-25.0, review_cost=-5.0, critical_fn_multiplier=1.5)
    rl_policy, rl_hist = train_reinforce_triage_policy(va_states, va_bin, va_crit, cost_matrix=cm, episodes=80, lr=0.08, seed=42)

    te_states = np.stack([build_triage_state(p) for p in v4_clean_probs], axis=0)
    te_bin = (te_clean_y > 0).astype(np.int64)
    te_crit = np.isin(te_clean_y, [1, 4, 8])
    te_pd = 1.0 - v4_clean_probs[:, 0]
    te_crit_p = v4_clean_probs[:, 1] + v4_clean_probs[:, 4] + v4_clean_probs[:, 8]

    rl_acts = np.array([rl_policy.predict_action(s, deterministic=True)[0] for s in te_states], dtype=np.int64)
    bayes_acts = bayes_optimal_triage_actions(te_pd, te_crit_p, cost_matrix=cm)
    fixed_acts = np.where(te_pd >= 0.50, ACTION_AUTO_FAIL, ACTION_AUTO_PASS).astype(np.int64)
    unc_band_acts = np.where(te_pd >= 0.70, ACTION_AUTO_FAIL, np.where(te_pd <= 0.25, ACTION_AUTO_PASS, ACTION_ESCALATE_REVIEW)).astype(np.int64)

    rl_report = {
        "policy_meta": rl_policy.to_dict(),
        "training_history": rl_hist,
        "locked_test_comparison": {
            "fixed_threshold_0_50": evaluate_triage_policy(fixed_acts, te_bin, te_crit, cm, "Fixed threshold 0.50 (no review)"),
            "uncertainty_band_0_25_0_70": evaluate_triage_policy(unc_band_acts, te_bin, te_crit, cm, "Static review band [0.25, 0.70]"),
            "bayes_cost_optimal": evaluate_triage_policy(bayes_acts, te_bin, te_crit, cm, "Analytical Bayes cost-optimal"),
            "rl_reinforce_v1": evaluate_triage_policy(rl_acts, te_bin, te_crit, cm, "REINFORCE contextual bandit (RL)"),
        },
        "safety_guard_verified": (
            rl_policy.predict_action(np.array([1, 0.01, 0.99, 0.98, 0.02, 0.0, 1.0, 0.0, 0.0], dtype=np.float32))[0] == ACTION_ESCALATE_REVIEW
            and rl_policy.predict_action(np.array([1, 0.01, 0.99, 0.98, 0.02, 0.0, 0.0, 0.0, 1.0], dtype=np.float32))[0] == ACTION_ESCALATE_REVIEW
        ),
    }
    del va_crops
    gc.collect()

    # [6/6] SINGLE UNTOUCHED EVALUATION ON 33-IMAGE LOCKED EXTERNAL CHALLENGE SET (V2 vs V3 vs V4)
    print("[6/6] Running single frozen evaluation on CHAL-01..CHAL-33 External Challenge Set...", flush=True)
    out_dir = ROOT / "docs" / "validation" / "external_challenge_v4"
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    chal_results = []
    al_candidates: list[AcquisitionCandidate] = []
    chal_shas: set[str] = set()

    for rec in chal_mf["records"]:
        cid = rec["challenge_id"]
        chal_shas.add(rec["sha256"])
        img_p = ROOT / rec["local_rel_path"]
        rgb = _load_rgb(img_p)
        mk = detect_markup_contamination(rgb)
        excl = build_markup_exclusion_mask(rgb, mk)
        cc = detect_composite_collage(rgb)
        pin_res = None if cc.is_composite else inspect_header_pins(rgb).to_dict()
        burn_sal = compute_burn_saliency_mask(rgb)

        out_v2 = v2_det.predict(rgb, exclude_mask=excl)
        out_v3 = v3_det.predict(rgb, exclude_mask=excl)
        out_v4 = v4_det.predict(rgb, exclude_mask=excl)

        def _summarize(out_obj):
            regs = [r.to_dict() for r in out_obj.regions[:4]]
            for rr in regs:
                x0, y0 = max(0, rr["x"]), max(0, rr["y"])
                x1, y1 = min(rgb.shape[1], x0 + rr["width"]), min(rgb.shape[0], y0 + rr["height"])
                sal_f = float(burn_sal[y0:y1, x0:x1].mean()) if (burn_sal is not None and x1 > x0 and y1 > y0) else 0.0
                rr["thermal_saliency_fraction"] = round(sal_f, 4)
            return {
                "model_version": out_obj.model_version,
                "image_defect_probability": round(float(out_obj.image_defect_probability), 4),
                "anomaly_detected": bool(out_obj.anomaly_detected),
                "affected_area_pct": round(float(out_obj.affected_area_pct), 4),
                "primary_category_key": regs[0]["category_key"] if regs else out_obj.primary_category_key,
                "primary_confidence": round(float(regs[0]["classification_confidence"]), 4) if regs else 0.0,
                "region_count": len(out_obj.regions),
                "inference_ms": round(float(out_obj.inference_ms), 2),
                "regions": regs,
            }

        s2, s3, s4 = _summarize(out_v2), _summarize(out_v3), _summarize(out_v4)

        # Save visual artifacts for PDF report (Original, V2, V3, V4, Heatmap, Mask, Final Marked)
        orig_out = assets_dir / f"{cid}_orig.png"
        v2_out = assets_dir / f"{cid}_v2.png"
        v3_out = assets_dir / f"{cid}_v3.png"
        v4_out = assets_dir / f"{cid}_v4.png"
        hm_out = assets_dir / f"{cid}_heatmap.png"
        msk_out = assets_dir / f"{cid}_mask.png"

        _save_preview(rgb, orig_out)
        _save_preview(render_classified_defect_overlay(rgb, out_v2.binary_mask_full, [r.to_dict() for r in out_v2.regions], mk.markup_regions), v2_out)
        _save_preview(_draw_pin_boxes(render_classified_defect_overlay(rgb, out_v3.binary_mask_full, [r.to_dict() for r in out_v3.regions], mk.markup_regions), pin_res), v3_out)
        _save_preview(_draw_pin_boxes(render_classified_defect_overlay(rgb, out_v4.binary_mask_full, [r.to_dict() for r in out_v4.regions], mk.markup_regions), pin_res), v4_out)
        _save_preview(_render_heatmap(out_v4.defect_prob_map_full), hm_out)
        _save_preview(np.repeat((out_v4.binary_mask_full > 0).astype(np.uint8)[:, :, None] * 255, 3, axis=2), msk_out)

        # Honest verdict assignment for V4
        gt_cat = rec["verified_category"]
        gt_bin = int(rec["binary_is_defect"])
        is_comp = bool(rec["is_composite_challenge"])
        pred_cat = s4["primary_category_key"]
        pred_bin = int(s4["anomaly_detected"])
        if is_comp:
            verdict = "VERIFIED CORRECT" if cc.is_composite else "FALSE NEGATIVE"
            v_note = f"Composite gate {'REJECTED 2x2 collage' if cc.is_composite else 'MISSED 2x2 collage'} (lr_corr={cc.left_right_correlation}, tb_corr={cc.top_bottom_correlation})."
        elif gt_bin == 0:
            verdict = "VERIFIED CORRECT" if pred_bin == 0 else "FALSE POSITIVE"
            v_note = "Normal board passed cleanly." if pred_bin == 0 else f"Normal board flagged as '{pred_cat}' (p_def={s4['image_defect_probability']})."
        else:
            if pred_bin == 0 and (pin_res is None or pin_res["defects_found"] == 0):
                verdict = "FALSE NEGATIVE"
                v_note = f"Missed defect ({gt_cat}); p_def={s4['image_defect_probability']} below threshold {v4_det.defect_prob_threshold}."
            elif pred_cat == gt_cat:
                verdict = "VERIFIED CORRECT"
                v_note = f"Detected and matched '{gt_cat}' ({s4['primary_confidence']*100:.1f}% conf, area={s4['affected_area_pct']}%)."
            elif pred_cat == "unclassified":
                verdict = "PARTIALLY CORRECT"
                v_note = f"Localized anomaly (p_def={s4['image_defect_probability']}), abstained honestly as Unclassified (expected '{gt_cat}')."
            else:
                verdict = "MISCLASSIFIED"
                v_note = f"Localized anomaly (p_def={s4['image_defect_probability']}), predicted '{pred_cat}' instead of '{gt_cat}'."

        chal_results.append({
            **{k: rec[k] for k in ("challenge_id", "image_id", "original_filename", "wiki_title", "source_page_url", "license", "author", "resolution", "original_resolution", "sha256", "dhash", "board_group_id", "verified_category", "binary_is_defect", "is_composite_challenge", "human_inspection_note", "ground_truth_status", "download_date")},
            "composite_check": cc.to_dict(),
            "markup_detected": mk.markup_detected,
            "pin_inspection": pin_res,
            "v2": s2, "v3": s3, "v4": s4,
            "v4_verdict": verdict,
            "v4_verdict_note": v_note,
            "assets": {
                "orig": orig_out.relative_to(ROOT).as_posix(),
                "v2": v2_out.relative_to(ROOT).as_posix(),
                "v3": v3_out.relative_to(ROOT).as_posix(),
                "v4": v4_out.relative_to(ROOT).as_posix(),
                "heatmap": hm_out.relative_to(ROOT).as_posix(),
                "mask": msk_out.relative_to(ROOT).as_posix(),
            },
        })

        # Add to human-review active-learning queue demonstration (marked pending_human_review, forbidden from leaking!)
        p_vec = [1.0 - s4["image_defect_probability"], s4["primary_confidence"] * s4["image_defect_probability"]]
        if len(s4["regions"]) and s4["regions"][0].get("runner_up_confidence", 0.0) > 0:
            p_vec.append(s4["regions"][0]["runner_up_confidence"] * s4["image_defect_probability"])
        top1, margin, ent = compute_uncertainty_scores(p_vec)
        acq_s, acq_r = score_acquisition(
            p_vec,
            model_disagreement=(s3["primary_category_key"] != s4["primary_category_key"]),
            is_confirmed_error=(verdict in ("FALSE POSITIVE", "FALSE NEGATIVE", "MISCLASSIFIED")),
            rare_class_hint=(gt_cat in ("solder_void", "burn", "solder_bridge", "shifted_component")),
        )
        al_candidates.append(AcquisitionCandidate(
            sample_id=cid, rel_path=rec["local_rel_path"], sha256=rec["sha256"],
            source="wikimedia_external_challenge",
            predicted_label=pred_cat, predicted_confidence=s4["primary_confidence"],
            runner_up_label=s4["regions"][0].get("runner_up_category", "") if s4["regions"] else "",
            runner_up_confidence=s4["regions"][0].get("runner_up_confidence", 0.0) if s4["regions"] else 0.0,
            margin=margin, entropy=ent,
            model_disagreement=(s3["primary_category_key"] != s4["primary_category_key"]),
            ood_detected=False, acquisition_score=acq_s, reason=acq_r,
        ))

    # Build summary stats on single-board external challenge images (n=32, excluding collage test CHAL-21)
    single_res = [x for x in chal_results if not x["is_composite_challenge"]]
    def _chal_summary(key: str):
        yb = np.array([x["binary_is_defect"] for x in single_res], dtype=np.int64)
        sc = np.array([x[key]["image_defect_probability"] for x in single_res], dtype=np.float64)
        bm = evaluate_predictions(yb, sc, threshold=float(v4_det.defect_prob_threshold)).to_dict()
        cat_ok = sum(1 for x in single_res if x["binary_is_defect"] == 1 and x[key]["primary_category_key"] == x["verified_category"])
        def_n = sum(1 for x in single_res if x["binary_is_defect"] == 1)
        return {"binary_metrics": bm, "exact_defect_category_hits": cat_ok, "total_defect_images": def_n, "exact_defect_cat_rate": round(cat_ok / max(def_n, 1), 4)}

    # Active-learning queue (never auto-labels; demonstrates blocked challenge-set leakage export!)
    al_selected = select_informative_candidates(al_candidates, budget=15, min_score=0.25)
    al_q = ActiveLearningQueue(items=al_selected)
    al_q_path = al_q.save(ROOT / "data/active_learning/v4_review_queue.json", root=ROOT)

    # Save master report JSON
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_time_s": round(time.perf_counter() - t0, 2),
        "rss_memory_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "v4_checkpoint_meta": v4_meta,
        "comparisons": comparisons,
        "rl_triage_experiment": rl_report,
        "external_challenge_summary": {
            "total_images": len(chal_results),
            "single_board_count": len(single_res),
            "composite_collage_count": len(chal_results) - len(single_res),
            "collage_rejected": sum(1 for x in chal_results if x["is_composite_challenge"] and x["composite_check"]["is_composite"]),
            "single_board_collage_false_positives": sum(1 for x in single_res if x["composite_check"]["is_composite"]),
            "v2": _chal_summary("v2"),
            "v3": _chal_summary("v3"),
            "v4": _chal_summary("v4"),
            "v4_verdict_counts": {v: sum(1 for x in chal_results if x["v4_verdict"] == v) for v in sorted({x["v4_verdict"] for x in chal_results})},
        },
        "external_challenge_records": chal_results,
        "active_learning_queue_path": al_q_path.relative_to(ROOT).as_posix(),
    }
    out_json = out_dir / "v2_v3_v4_external_challenge_results.json"
    out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== LOCKED TEST COMPARISON: V2 vs V3 vs V4 ===")
    for sp, d in comparisons.items():
        print(f"  {sp} (n={d['v4']['sample_count']}): V2 acc={d['v2'].get('accuracy')} mf1={d['v2'].get('macro_f1')} | V3 acc={d['v3'].get('accuracy')} mf1={d['v3'].get('macro_f1')} | V4 acc={d['v4'].get('accuracy')} mf1={d['v4'].get('macro_f1')}")
    print("\n=== V4 CLEAN TEST PER-CLASS F1 (V2 -> V3 -> V4) ===")
    for c in TRAINED_CLASSES:
        f2 = comparisons["v3_clean_test"]["v2"]["per_class"][c]["f1-score"]
        f3 = comparisons["v3_clean_test"]["v3"]["per_class"][c]["f1-score"]
        f4 = comparisons["v3_clean_test"]["v4"]["per_class"][c]["f1-score"]
        sup = int(comparisons["v3_clean_test"]["v4"]["per_class"][c]["support"])
        print(f"  {c:20s}: V2={f2:.3f} -> V3={f3:.3f} -> V4={f4:.3f} (n={sup})")
    print("\n=== 33-IMAGE EXTERNAL CHALLENGE SUMMARY ===")
    es = report["external_challenge_summary"]
    print(f"  Single-board (n={es['single_board_count']}): V2 AUROC={es['v2']['binary_metrics']['auroc']} | V3 AUROC={es['v3']['binary_metrics']['auroc']} | V4 AUROC={es['v4']['binary_metrics']['auroc']}")
    print(f"  V4 Verdicts: {es['v4_verdict_counts']} | Collage rejected: {es['collage_rejected']}/{es['composite_collage_count']} | Single-board collage FP: {es['single_board_collage_false_positives']}")
    print("\n=== RL TRIAGE EXPERIMENT (locked test cost/1000 boards, lower is better) ===")
    for pk, pv in rl_report["locked_test_comparison"].items():
        print(f"  {pk:28s}: cost={pv['total_cost_per_1000_boards']:7.1f} | FN_esc={pv['escaped_fn_count']:2d} ({pv['escaped_fn_rate']:.3f}) | rev={pv['human_escalation_rate']:.3f}")
    print(f"\nSaved master results: {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
