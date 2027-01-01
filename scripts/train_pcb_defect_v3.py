"""Train & Calibrate AEGIS PCB Defect Detector V3 (Clean Hygiene + PCBSPDefect CC BY 4.0).

Preserves `pcb_defect_detector_v2.pt` and `pcb_unified_manifest_v2.json` completely untouched!
- Reuses V2's Stage 1 FPN weights (`fpn_state_dict`).
- Trains a NEW Stage 2 128x128 ROI classifier (`pcb_defect_detector_v3.pt`) strictly on
  `pcb_unified_manifest_v3.json` `train` split (clean cutout-free ParsaVictor + keremberke +
  PCBSPDefect `train_20_percent` + VisA `train/normal`).
- Calibrates temperature strictly on `val` with best val Macro-F1 early stopping.
- Evaluates FROZEN V2 vs FROZEN V3 side-by-side on identical locked test sets:
  1) Clean V3 locked test (ParsaVictor clean + keremberke + VisA normal)
  2) PCBSPDefect locked test (unseen real DIP/FFC industrial solder photos)
  3) Quarantined synthetic-cutout test subset (reported separately, never hidden)
  4) Individual HIST-01..HIST-07 regression cases (HIST-06 marked duplicate of HIST-04)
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


def _wilson_ci(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4 * n)) / n) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def _load_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8)


def _crop_box_128(rgb: np.ndarray, xc: float, yc: float, bw: float, bh: float) -> np.ndarray:
    oh, ow = rgb.shape[:2]
    bx = round(bw * ow)
    by = round(bh * oh)
    cx = round(xc * ow)
    cy = round(yc * oh)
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
    include_quarantined_only: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    buckets: dict[int, list[tuple[Path, dict[str, Any]]]] = {i: [] for i in range(1, len(TRAINED_CLASSES))}

    for r in manifest["solder_9cls_records"]:
        if include_quarantined_only:
            if r["split"] != "quarantined_synthetic_corruption" or r.get("original_v2_split") != split:
                continue
        else:
            if r["split"] != split:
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
        if len(entries) > per_cls_cap:
            idxs = rng.choice(len(entries), size=per_cls_cap, replace=False)
            entries = [entries[int(k)] for k in idxs]
        for p, b in entries:
            chosen_by_path.setdefault(p, []).append((cid, b))

    crops: list[np.ndarray] = []
    labels: list[int] = []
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
        visa_sp = "train" if split == "train" else split
        n_visa = 32 if split == "train" else 12
        for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
            ndir = ROOT / "data" / "datasets" / vcat / visa_sp / "normal"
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


def _collect_pcbsp_crops(
    manifest: dict[str, Any], split: str, rng: np.random.Generator, per_cls_cap: int
) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    buckets: dict[int, list[Path]] = {i: [] for i in range(len(TRAINED_CLASSES))}
    for r in manifest["pcbsp_records"]:
        if r["split"] != split:
            continue
        cid = cls_to_id.get(r["unified_class"])
        if cid is not None:
            buckets[cid].append(ROOT / r["rel_path"])

    crops: list[np.ndarray] = []
    labels: list[int] = []
    for cid, paths in default_dict_items(buckets):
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


def default_dict_items(d: dict[int, list[Path]]):
    return sorted(d.items(), key=lambda kv: kv[0])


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
            gain = float(rng.uniform(0.86, 1.14))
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
            logits = model(t_all[s : s + 64]) / max(temp, 1e-3)
            parts.append(torch.softmax(logits, dim=1).numpy())
    return np.concatenate(parts, axis=0)


def _metrics_bundle(y_true: np.ndarray, probs: np.ndarray, name: str) -> dict[str, Any]:
    if len(y_true) == 0:
        return {"name": name, "sample_count": 0}
    preds = probs.argmax(axis=1)
    rep = classification_report(
        y_true,
        preds,
        labels=list(range(len(TRAINED_CLASSES))),
        target_names=list(TRAINED_CLASSES),
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(y_true, preds, labels=list(range(len(TRAINED_CLASSES)))).tolist()
    bin_m = evaluate_predictions((y_true > 0).astype(int), 1.0 - probs[:, 0], threshold=0.50).to_dict()
    correct = int(np.sum(preds == y_true))
    acc_ci = _wilson_ci(correct, len(y_true))
    return {
        "name": name,
        "sample_count": int(len(y_true)),
        "accuracy": round(float(rep["accuracy"]), 4),
        "accuracy_95_wilson_ci": list(acc_ci),
        "macro_f1": round(float(rep["macro avg"]["f1-score"]), 4),
        "weighted_f1": round(float(rep["weighted avg"]["f1-score"]), 4),
        "binary_metrics": bin_m,
        "per_class": rep,
        "confusion_matrix": cm,
        "classes": list(TRAINED_CLASSES),
    }


def main() -> int:
    t0 = time.perf_counter()
    settings = get_settings()
    manifest = json.loads((ROOT / "data" / "datasets" / "pcb_unified_manifest_v3.json").read_text(encoding="utf-8"))
    v2_ckpt_path = settings.models_dir / "pcb_defect_detector_v2.pt"
    v2_det = SupervisedPCBDefectDetectorV2(v2_ckpt_path)
    v2_state_raw = torch.load(v2_ckpt_path, map_location="cpu", weights_only=True)

    rng = np.random.default_rng(20270101)
    print("[1/5] Extracting clean V3 training & validation ROI crops...", flush=True)
    tr_s, tr_ys = _collect_solder_and_visa_crops(manifest, "train", rng, per_cls_cap=300)
    tr_p, tr_yp = _collect_pcbsp_crops(manifest, "train", rng, per_cls_cap=160)
    tr_crops = np.concatenate([tr_s, tr_p], axis=0)
    tr_y = np.concatenate([tr_ys, tr_yp], axis=0)
    del tr_s, tr_p
    gc.collect()

    va_s, va_ys = _collect_solder_and_visa_crops(manifest, "val", rng, per_cls_cap=9999)
    va_p, va_yp = _collect_pcbsp_crops(manifest, "val", rng, per_cls_cap=120)
    va_crops = np.concatenate([va_s, va_p], axis=0)
    va_y = np.concatenate([va_ys, va_yp], axis=0)
    del va_s, va_p
    gc.collect()

    print(f"  Train crops: {len(tr_crops)} | counts={np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)
    print(f"  Val crops:   {len(va_crops)} | counts={np.bincount(va_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)

    # Train V3 Stage 2 ROI Classifier (initialize from pretrained ImageNet MobileNetV3-Small cache)
    s2_v3_cache = ROOT / ".cache" / "pcb_defect_v3_stage2.pt"
    model = build_roi_mobilenet_classifier(num_classes=len(TRAINED_CLASSES))
    if s2_v3_cache.exists():
        print(f"[2/5] Resuming V3 Stage 2 checkpoint {s2_v3_cache.name}...", flush=True)
        saved = torch.load(s2_v3_cache, map_location="cpu", weights_only=True)
        best_state = saved["roi_state_dict"]
        s2_meta = saved["stage2_meta"]
        model.load_state_dict(best_state)
    else:
        print("[2/5] Training V3 clean 128x128 ROI classifier (14 epochs, best val Macro F1)...", flush=True)
        pretrained, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
        model.features.load_state_dict(pretrained.features.state_dict())
        for p in model.features[:4].parameters():
            p.requires_grad = False

        counts = np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).astype(np.float32)
        cls_w = np.clip(np.sqrt(np.median(counts[counts > 0]) / np.maximum(counts, 1.0)), 0.5, 3.5)
        loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(cls_w, dtype=torch.float32), label_smoothing=0.04)
        opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=5e-4, weight_decay=1e-3)
        epochs = 14
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

        va_t = _crops_to_tensor(va_crops, augment=False, rng=rng)
        best_mf1 = -1.0
        best_state = None
        epoch_history = []
        bs = 32
        t_tr = time.perf_counter()
        for ep in range(1, epochs + 1):
            model.train()
            perm = rng.permutation(len(tr_crops))
            ep_losses = []
            for s in range(0, len(tr_crops), bs):
                idxs = perm[s : s + bs]
                xb = _crops_to_tensor(tr_crops[idxs], augment=True, rng=rng)
                yb = torch.from_numpy(tr_y[idxs])
                opt.zero_grad()
                loss = loss_fn(model(xb), yb)
                loss.backward()
                opt.step()
                ep_losses.append(float(loss.item()))
            sched.step()

            model.eval()
            vp_parts = []
            with torch.no_grad():
                for s in range(0, len(va_t), 64):
                    vp_parts.append(model(va_t[s : s + 64]).argmax(dim=1).numpy())
            vp = np.concatenate(vp_parts)
            mf1 = float(f1_score(va_y, vp, average="macro", zero_division=0))
            mean_loss = float(np.mean(ep_losses))
            epoch_history.append({"epoch": ep, "train_loss": round(mean_loss, 4), "val_macro_f1": round(mf1, 4)})
            if mf1 > best_mf1:
                best_mf1 = mf1
                best_state = {k: v.clone() for k, v in model.state_dict().items()}
            print(f"    [V3] ep {ep:02d}/{epochs} ({time.perf_counter() - t_tr:.1f}s): loss={mean_loss:.4f} val_macro_f1={mf1:.4f} (best={best_mf1:.4f})", flush=True)

        model.load_state_dict(best_state)
        model.eval()
        vl_parts = []
        with torch.no_grad():
            for s in range(0, len(va_t), 64):
                vl_parts.append(model(va_t[s : s + 64]))
        val_logits_t = torch.cat(vl_parts, dim=0)
        val_y_t = torch.from_numpy(va_y)
        best_temp, best_nll = 1.0, float("inf")
        for temp in np.linspace(0.6, 2.5, 39):
            nll = float(F.cross_entropy(val_logits_t / float(temp), val_y_t).item())
            if nll < best_nll:
                best_nll = nll
                best_temp = float(temp)

        s2_meta = {
            "val_macro_f1": round(best_mf1, 4),
            "roi_temperature": round(best_temp, 3),
            "val_normal_veto_threshold": 0.65,
            "val_class_conf_threshold": 0.40,
            "train_crop_count": int(len(tr_crops)),
            "val_crop_count": int(len(va_crops)),
            "epoch_history": epoch_history,
        }
        torch.save({"roi_state_dict": best_state, "stage2_meta": s2_meta}, s2_v3_cache)

    del tr_crops, va_crops
    gc.collect()

    # Bundle V3 checkpoint (reuses V2 Stage 1 FPN weights untouched!)
    v3_path = settings.models_dir / "pcb_defect_detector_v3.pt"
    torch.save({"fpn_state_dict": v2_state_raw["fpn_state_dict"], "roi_state_dict": best_state}, v3_path)
    v3_sha = hashlib.sha256(v3_path.read_bytes()).hexdigest()
    v3_meta = {
        "model_version": "pcb_defect_detector_v3",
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
        "checkpoint_sha256": v3_sha,
        "reused_stage1_from": "pcb_defect_detector_v2.pt",
        "dataset_manifest": "data/datasets/pcb_unified_manifest_v3.json",
    }
    v3_path.with_suffix(".json").write_text(json.dumps(v3_meta, indent=2), encoding="utf-8")
    v3_det = SupervisedPCBDefectDetectorV2(v3_path)
    print(f"[3/5] Saved bundled V3 checkpoint: {v3_path.name} (sha={v3_sha[:12]}..., T={v3_det.roi_temperature})", flush=True)

    # =========================================================================
    # [4/5] APPLES-TO-APPLES LOCKED TEST EVALUATION (FROZEN V2 vs FROZEN V3)
    # =========================================================================
    print("[4/5] Evaluating FROZEN V2 vs FROZEN V3 on identical locked test splits...", flush=True)
    eval_rng = np.random.default_rng(777)
    te_clean_x, te_clean_y = _collect_solder_and_visa_crops(manifest, "test", eval_rng, per_cls_cap=9999)
    te_pcbsp_x, te_pcbsp_y = _collect_pcbsp_crops(manifest, "test", eval_rng, per_cls_cap=150)
    te_quar_x, te_quar_y = _collect_solder_and_visa_crops(manifest, "test", eval_rng, per_cls_cap=9999, include_quarantined_only=True)

    comp = {
        "v3_clean_test": {
            "v2": _metrics_bundle(te_clean_y, _predict_probs(v2_det.roi_model, te_clean_x, v2_det.roi_temperature, eval_rng), "V2 on V3 clean test"),
            "v3": _metrics_bundle(te_clean_y, _predict_probs(v3_det.roi_model, te_clean_x, v3_det.roi_temperature, eval_rng), "V3 on V3 clean test"),
        },
        "pcbsp_locked_test": {
            "v2": _metrics_bundle(te_pcbsp_y, _predict_probs(v2_det.roi_model, te_pcbsp_x, v2_det.roi_temperature, eval_rng), "V2 on PCBSPDefect locked test"),
            "v3": _metrics_bundle(te_pcbsp_y, _predict_probs(v3_det.roi_model, te_pcbsp_x, v3_det.roi_temperature, eval_rng), "V3 on PCBSPDefect locked test"),
        },
        "quarantined_synthetic_cutout_test": {
            "v2": _metrics_bundle(te_quar_y, _predict_probs(v2_det.roi_model, te_quar_x, v2_det.roi_temperature, eval_rng), "V2 on quarantined cutout test"),
            "v3": _metrics_bundle(te_quar_y, _predict_probs(v3_det.roi_model, te_quar_x, v3_det.roi_temperature, eval_rng), "V3 on quarantined cutout test"),
        },
    }

    # [5/5] HIST-01..HIST-07 individual regression with composite gate, pin inspector & burn transparency
    print("[5/5] Evaluating HIST-01..HIST-07 regression cases (V2 vs V3 + safety modules)...", flush=True)
    hist_specs = [
        ("HIST-01", ROOT / "docs/validation/five_image_independent_validation/originals/img1_media_1798424788818_e1e5d3c0.jpg", False),
        ("HIST-02", ROOT / "docs/validation/five_image_independent_validation/originals/img2_media_1798424805120_2983f1c2.jpg", False),
        ("HIST-03", ROOT / "docs/validation/five_image_independent_validation/originals/img3_media_1798424809727_9e16871f.jpg", False),
        ("HIST-04", ROOT / "docs/validation/five_image_independent_validation/originals/img4_media_1798424813070_42d66088.jpg", False),
        ("HIST-05", ROOT / "docs/validation/five_image_independent_validation/originals/img5_media_1798424817008_30d56e03.jpg", False),
        ("HIST-06", ROOT / "data/uploads/8121608aa61a4b468ab94f3db2c944b1.jpg", True),  # duplicate/re-encoded HIST-04
        ("HIST-07", ROOT / "data/uploads/b8f556d6929d47259e5b039fa0aab9cd.jpg", False),
    ]
    hist_results = []
    for hid, p, is_dup in hist_specs:
        rgb = _load_rgb(p)
        mk = detect_markup_contamination(rgb)
        excl = build_markup_exclusion_mask(rgb, mk)
        cc = detect_composite_collage(rgb)
        pin_res = None if cc.is_composite else inspect_header_pins(rgb)
        burn_sal = compute_burn_saliency_mask(rgb)

        out_v2 = v2_det.predict(rgb, exclude_mask=excl)
        out_v3 = v3_det.predict(rgb, exclude_mask=excl)

        def _fmt_top(out_obj):
            regs = []
            for r in out_obj.regions[:4]:
                x0, y0 = max(0, r.x), max(0, r.y)
                x1, y1 = min(rgb.shape[1], x0 + r.width), min(rgb.shape[0], y0 + r.height)
                sal_f = float(burn_sal[y0:y1, x0:x1].mean()) if (burn_sal is not None and x1 > x0 and y1 > y0) else 0.0
                regs.append({
                    "code": r.region_code,
                    "raw_category": r.category_key,
                    "raw_confidence": r.classification_confidence,
                    "runner_up": r.runner_up_category,
                    "runner_up_confidence": r.runner_up_confidence,
                    "detection_confidence": r.detection_confidence,
                    "thermal_saliency_fraction": round(sal_f, 4),
                    "override_to_burn": bool(sal_f >= 0.08 and r.category_key != "burn"),
                    "bbox": [r.x, r.y, r.width, r.height],
                    "area_pct": r.affected_area_pct,
                })
            return {
                "image_prob": out_obj.image_defect_probability,
                "affected_area_pct": out_obj.affected_area_pct,
                "regions": regs,
                "inference_ms": out_obj.inference_ms,
            }

        hist_results.append({
            "image_id": hid,
            "is_duplicate_of_hist04": is_dup,
            "composite_check": cc.to_dict(),
            "markup_detected": mk.markup_detected,
            "pin_inspection": pin_res.to_dict() if pin_res is not None else None,
            "v2": _fmt_top(out_v2),
            "v3": _fmt_top(out_v3),
        })

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_time_s": round(time.perf_counter() - t0, 2),
        "rss_memory_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "v3_checkpoint_meta": v3_meta,
        "comparisons": comp,
        "hist_01_to_07": hist_results,
    }
    out_rep = ROOT / "docs" / "validation" / "complete_history" / "v2_vs_v3_locked_comparison.json"
    out_rep.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== LOCKED TEST COMPARISON: FROZEN V2 vs FROZEN V3 ===")
    for k, pair in comp.items():
        b2, b3 = pair["v2"], pair["v3"]
        print(f"  {k} (n={b2['sample_count']}):")
        print(f"    V2: acc={b2.get('accuracy')} CI={b2.get('accuracy_95_wilson_ci')} macro_F1={b2.get('macro_f1')}")
        print(f"    V3: acc={b3.get('accuracy')} CI={b3.get('accuracy_95_wilson_ci')} macro_F1={b3.get('macro_f1')}")
    print("\n  Per-class V2 -> V3 on V3 clean test:")
    for cname in TRAINED_CLASSES:
        r2 = comp["v3_clean_test"]["v2"]["per_class"][cname]
        r3 = comp["v3_clean_test"]["v3"]["per_class"][cname]
        print(f"    {cname:20s}: V2 F1={r2['f1-score']:.3f} -> V3 F1={r3['f1-score']:.3f} (n={int(r3['support'])})")
    print(f"\nSaved report: {out_rep}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
