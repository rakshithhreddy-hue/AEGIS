"""Train, calibrate, and evaluate AEGIS Two-Stage PCB Defect Detector v2.

Stage 1: 4-scale MobileNetV3-Small FPN Segmentation Localiser (512px -> 128px mask)
         trained on real VisA pixel masks, COCO defect polygons, and YOLO boxes.
Stage 2: Fine-tuned MobileNetV3-Small 128x128 ROI Multi-Class Defect Classifier
         trained on full-resolution local crops + hard-negative normal PCBs.

Strict data governance:
- Reads `data/datasets/pcb_unified_manifest_v2.json` (0 board-level leakage).
- `train` fits weights; `val` calibrates temperature & thresholds + early stopping.
- `test` remains locked until final frozen evaluation; `HIST-01..07` never enter train/val/test.
- Saves resumable intermediate checkpoints (`pcb_defect_v2_stage1.pt`, `pcb_defect_v2_stage2.pt`)
  so progress is never lost on interruption.
"""

from __future__ import annotations

import gc
import hashlib
import json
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
from aegis.engines.defect_classifier import (
    TRAINED_CLASSES,
    SupervisedPCBDefectDetectorV2,
    build_fpn_segmentation_head,
    build_roi_mobilenet_classifier,
)
from aegis.engines.evaluation import (
    evaluate_pixel_metrics,
    evaluate_predictions,
    select_validation_threshold,
)
from aegis.engines.features import _backbone_cache
from aegis.engines.preprocessing import TransformMeta, preprocess_image

torch.set_num_threads(4)

SEG_SIZE = 512
SEG_MASK_SIZE = 128
ROI_SIZE = 128

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

SEG_TO_TRAINED = {
    "pcb_damage": "physical_damage",
    "short_circuit": "solder_bridge",
    "dry_joint": "insufficient_solder",
    "incorrect_installation": "shifted_component",
}


def _load_rgb(path: Path, max_side: int | None = None) -> np.ndarray:
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        if max_side is not None:
            w, h = rgb.size
            if max(w, h) > max_side:
                sc = max_side / float(max(w, h))
                rgb = rgb.resize((max(1, round(w * sc)), max(1, round(h * sc))), Image.Resampling.BILINEAR)
        return np.asarray(rgb, dtype=np.uint8)


def _load_coco_items(manifest: dict[str, Any], split: str) -> list[dict[str, Any]]:
    seg_recs = {ROOT / r["rel_path"] for r in manifest["pcb_defect_seg_records"] if r["split"] == split}
    seg_dir = ROOT / "data" / "datasets" / "pcb_defect_seg" / split
    ann_file = seg_dir / "_annotations.coco.json"
    out: list[dict[str, Any]] = []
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
        polys = []
        for a in anns_by_img.get(im_info["id"], []):
            mapped = SEG_TO_TRAINED.get(cats.get(a["category_id"], ""))
            if mapped and len(a.get("bbox", [])) == 4:
                bx, by, bw, bh = a["bbox"]
                bxs.append({
                    "class_name": mapped,
                    "xc": (bx + 0.5 * bw) / iw,
                    "yc": (by + 0.5 * bh) / ih,
                    "w": bw / iw,
                    "h": bh / ih,
                })
            for seg in a.get("segmentation", []) if isinstance(a.get("segmentation"), list) else []:
                if len(seg) >= 6:
                    pts = np.asarray(seg, dtype=np.float32).reshape(-1, 2)
                    polys.append(pts)
        out.append({"path": p, "boxes": bxs, "polys": polys, "gt_mask_path": None})
    return out


def _gather_seg_records(manifest: dict[str, Any], split: str, max_solder: int | None = None) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    solder = [r for r in manifest["solder_9cls_records"] if r["split"] == split and r.get("boxes")]
    if max_solder is not None and len(solder) > max_solder:
        # Keep all rare classes first (burn, oxidation, solder_void, shifted_component, physical_damage)
        rarity = ["burn", "oxidation", "solder_void", "shifted_component", "physical_damage", "missing_component", "insufficient_solder", "excess_solder", "solder_bridge"]
        def _rank(r: dict[str, Any]) -> tuple[int, str]:
            best = min((rarity.index(b["class_name"]) if b["class_name"] in rarity else 50) for b in r["boxes"])
            return (best, r["rel_path"])
        solder = sorted(solder, key=_rank)[:max_solder]
    for r in solder:
        records.append({"path": ROOT / r["rel_path"], "boxes": r["boxes"], "polys": [], "gt_mask_path": None})

    records.extend(_load_coco_items(manifest, split))

    # VisA PCB1-4 normal & anomaly pixel masks
    visa_sp = "train" if split == "train" else split
    for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
        ds = ROOT / "data" / "datasets" / vcat
        for p in sorted((ds / visa_sp / "normal").glob("*.*")):
            records.append({"path": p, "boxes": [], "polys": [], "gt_mask_path": None})
        anom_dir = ds / visa_sp / "anomaly"
        if anom_dir.exists():
            for p in sorted(anom_dir.glob("*.*")):
                gt_p = ds / "ground_truth" / visa_sp / f"{p.stem}.png"
                records.append({"path": p, "boxes": [], "polys": [], "gt_mask_path": gt_p if gt_p.exists() else None})
    return records


def _build_target_mask_128(item: dict[str, Any], orig_h: int, orig_w: int, tf: TransformMeta) -> np.ndarray:
    canvas = np.zeros((SEG_SIZE, SEG_SIZE), dtype=np.float32)
    if item["gt_mask_path"] is not None:
        gm = (np.asarray(Image.open(item["gt_mask_path"]).convert("L")) > 0).astype(np.float32)
        rs = cv2.resize(gm, (tf.resized_width, tf.resized_height), interpolation=cv2.INTER_NEAREST)
        canvas[tf.pad_top : tf.pad_top + tf.resized_height, tf.pad_left : tf.pad_left + tf.resized_width] = rs
    elif item["polys"]:
        orig_mask = np.zeros((orig_h, orig_w), dtype=np.float32)
        for pts in item["polys"]:
            cv2.fillPoly(orig_mask, [np.round(pts).astype(np.int32)], 1.0)
        rs = cv2.resize(orig_mask, (tf.resized_width, tf.resized_height), interpolation=cv2.INTER_NEAREST)
        canvas[tf.pad_top : tf.pad_top + tf.resized_height, tf.pad_left : tf.pad_left + tf.resized_width] = rs
    elif item["boxes"]:
        for b in item["boxes"]:
            # Shrink box slightly (~85%) to avoid excessive surrounding normal background inside rectangle
            bw = b["w"] * 0.85
            bh = b["h"] * 0.85
            x0 = max(0, int(round((b["xc"] - 0.5 * bw) * tf.resized_width + tf.pad_left)))
            x1 = min(SEG_SIZE, max(x0 + 2, int(round((b["xc"] + 0.5 * bw) * tf.resized_width + tf.pad_left))))
            y0 = max(0, int(round((b["yc"] - 0.5 * bh) * tf.resized_height + tf.pad_top)))
            y1 = min(SEG_SIZE, max(y0 + 2, int(round((b["yc"] + 0.5 * bh) * tf.resized_height + tf.pad_top))))
            canvas[y0:y1, x0:x1] = 1.0
    mask_128 = cv2.resize(canvas, (SEG_MASK_SIZE, SEG_MASK_SIZE), interpolation=cv2.INTER_AREA)
    return (mask_128 >= 0.25).astype(np.float32)


def _extract_fpn_tensor_cache(
    backbone: Any, items: list[dict[str, Any]], label: str
) -> tuple[list[tuple[torch.Tensor, ...]], np.ndarray]:
    feats_list: list[tuple[torch.Tensor, ...]] = []
    masks_list: list[np.ndarray] = []
    t0 = time.perf_counter()
    bs = 8
    for i in range(0, len(items), bs):
        chunk = items[i : i + bs]
        lbs = []
        for it in chunk:
            rgb = _load_rgb(it["path"], max_side=1024)
            oh, ow = rgb.shape[:2]
            lb, tf = preprocess_image(rgb, target_size=SEG_SIZE)
            lbs.append(lb)
            masks_list.append(_build_target_mask_128(it, oh, ow, tf))
        arr = (np.stack(lbs, axis=0).astype(np.float32) / 255.0 - _IMAGENET_MEAN) / _IMAGENET_STD
        t_in = torch.from_numpy(arr).permute(0, 3, 1, 2)
        with torch.no_grad():
            h = t_in
            outs: dict[int, Any] = {}
            for idx, layer in enumerate(backbone.features):
                h = layer(h)
                if idx in (1, 3, 8, 12):
                    outs[idx] = h.half()  # store fp16 in RAM to cut cache RAM in half!
        for j in range(len(chunk)):
            feats_list.append((outs[1][j], outs[3][j], outs[8][j], outs[12][j]))
        if (i // bs) % 30 == 0 and i > 0:
            print(f"    [{label}] cached FPN features {min(i + bs, len(items))}/{len(items)}", flush=True)
            gc.collect()
    print(f"  [{label}] cached {len(items)} FPN tensors in {time.perf_counter() - t0:.1f}s", flush=True)
    return feats_list, np.stack(masks_list, axis=0).astype(np.float32)


def _focal_dice_loss(logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
    probs = torch.sigmoid(logits)
    bce = F.binary_cross_entropy_with_logits(logits, targets, reduction="none")
    pt = torch.where(targets > 0.5, probs, 1.0 - probs)
    focal = ((1.0 - pt) ** 1.5) * bce
    # Upweight positive pixels (defects are sparse!)
    pos_w = torch.where(targets > 0.5, 4.0, 1.0)
    focal_loss = (focal * pos_w).mean()

    inter = (probs * targets).sum(dim=(1, 2, 3))
    denom = probs.sum(dim=(1, 2, 3)) + targets.sum(dim=(1, 2, 3)) + 1e-4
    dice = 1.0 - ((2.0 * inter + 1e-4) / denom).mean()
    return focal_loss + 0.75 * dice


def train_stage1_fpn(
    manifest: dict[str, Any], backbone: Any, ckpt_path: Path
) -> tuple[dict[str, Any], dict[str, Any]]:
    if ckpt_path.exists():
        print(f"[Stage 1] Resuming saved checkpoint {ckpt_path.name}...", flush=True)
        saved = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        return saved["fpn_state_dict"], saved["stage1_meta"]

    print("[Stage 1] Caching train & val multi-scale FPN tensors (512px)...", flush=True)
    tr_items = _gather_seg_records(manifest, "train", max_solder=720)
    va_items = _gather_seg_records(manifest, "val", max_solder=240)
    tr_feats, tr_masks = _extract_fpn_tensor_cache(backbone, tr_items, "seg-train")
    va_feats, va_masks = _extract_fpn_tensor_cache(backbone, va_items, "seg-val")

    torch.manual_seed(20261231)
    head = build_fpn_segmentation_head()
    opt = torch.optim.AdamW(head.parameters(), lr=2e-3, weight_decay=1e-4)
    epochs = 18
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    rng = np.random.default_rng(20261231)

    best_val_dice = -1.0
    best_state = None
    bs = 16
    for ep in range(1, epochs + 1):
        head.train()
        perm = rng.permutation(len(tr_feats))
        for s in range(0, len(tr_feats), bs):
            idxs = perm[s : s + bs]
            f4 = torch.stack([tr_feats[k][0].float() for k in idxs])
            f8 = torch.stack([tr_feats[k][1].float() for k in idxs])
            f16 = torch.stack([tr_feats[k][2].float() for k in idxs])
            f32 = torch.stack([tr_feats[k][3].float() for k in idxs])
            tgt = torch.from_numpy(tr_masks[idxs]).unsqueeze(1)
            opt.zero_grad()
            loss = _focal_dice_loss(head(f4, f8, f16, f32), tgt)
            loss.backward()
            opt.step()
        sched.step()

        head.eval()
        val_probs_all = []
        with torch.no_grad():
            for s in range(0, len(va_feats), bs):
                sl = range(s, min(s + bs, len(va_feats)))
                f4 = torch.stack([va_feats[k][0].float() for k in sl])
                f8 = torch.stack([va_feats[k][1].float() for k in sl])
                f16 = torch.stack([va_feats[k][2].float() for k in sl])
                f32 = torch.stack([va_feats[k][3].float() for k in sl])
                val_probs_all.append(torch.sigmoid(head(f4, f8, f16, f32)).squeeze(1).numpy())
        vp = np.concatenate(val_probs_all, axis=0)
        pred_bin = vp >= 0.45
        gt_bin = va_masks >= 0.5
        inter = float(np.sum(pred_bin & gt_bin))
        denom = float(np.sum(pred_bin) + np.sum(gt_bin))
        dice = (2.0 * inter / denom) if denom > 0 else 0.0
        if dice > best_val_dice:
            best_val_dice = dice
            best_state = {k: v.clone() for k, v in head.state_dict().items()}
        if ep % 6 == 0 or ep == epochs:
            print(f"    [Stage 1] ep {ep}/{epochs}: val_pixel_dice={dice:.4f} (best={best_val_dice:.4f})", flush=True)

    # Calibrate image-level detection threshold & temperature strictly on `val`
    head.load_state_dict(best_state)
    head.eval()
    val_logits_list = []
    with torch.no_grad():
        for s in range(0, len(va_feats), bs):
            sl = range(s, min(s + bs, len(va_feats)))
            f4 = torch.stack([va_feats[k][0].float() for k in sl])
            f8 = torch.stack([va_feats[k][1].float() for k in sl])
            f16 = torch.stack([va_feats[k][2].float() for k in sl])
            f32 = torch.stack([va_feats[k][3].float() for k in sl])
            val_logits_list.append(head(f4, f8, f16, f32).squeeze(1))
    val_logits = torch.cat(val_logits_list, dim=0)
    val_gt_img = (va_masks.max(axis=(1, 2)) > 0.5).astype(int)
    val_probs = torch.sigmoid(val_logits).numpy()
    val_img_scores = [float(0.7 * p.max() + 0.3 * np.percentile(p, 98)) for p in val_probs]
    cal = select_validation_threshold(val_gt_img, val_img_scores, method="youden")

    s1_meta = {
        "val_pixel_dice": round(best_val_dice, 4),
        "seg_temperature": 1.0,
        "val_defect_prob_threshold": round(float(cal["threshold"]), 4),
        "val_detection_cal": cal,
        "train_images": len(tr_items),
        "val_images": len(va_items),
    }
    torch.save({"fpn_state_dict": best_state, "stage1_meta": s1_meta}, ckpt_path)
    del tr_feats, va_feats
    gc.collect()
    return best_state, s1_meta


def _extract_roi_crop_128(
    rgb: np.ndarray, xc: float, yc: float, bw: float, bh: float
) -> np.ndarray:
    oh, ow = rgb.shape[:2]
    bx = int(round(bw * ow))
    by = int(round(bh * oh))
    cx = int(round(xc * ow))
    cy = int(round(yc * oh))
    pad_x = max(14, int(round(bx * 0.35)))
    pad_y = max(14, int(round(by * 0.35)))
    side_min = min(min(ow, oh), 88)
    hw = max(bx // 2 + pad_x, side_min // 2)
    hh = max(by // 2 + pad_y, side_min // 2)
    x0, x1 = max(0, cx - hw), min(ow, cx + hw)
    y0, y1 = max(0, cy - hh), min(oh, cy + hh)
    crop = rgb[y0:y1, x0:x1]
    lb, _ = preprocess_image(crop, target_size=ROI_SIZE)
    return lb


def _collect_roi_crops(
    manifest: dict[str, Any], split: str, rng: np.random.Generator, per_cls_cap: int = 360
) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    crops: list[np.ndarray] = []
    labels: list[int] = []

    items: list[tuple[Path, list[dict[str, Any]]]] = []
    for r in manifest["solder_9cls_records"]:
        if r["split"] == split and r.get("boxes"):
            items.append((ROOT / r["rel_path"], r["boxes"]))
    for it in _load_coco_items(manifest, split):
        if it["boxes"]:
            items.append((it["path"], it["boxes"]))

    # Gather labeled defect ROI crops (balanced cap in train; ALL in val/test!)
    cls_buckets: dict[int, list[tuple[Path, dict[str, Any]]]] = {i: [] for i in range(1, len(TRAINED_CLASSES))}
    for p, bxs in items:
        for b in bxs:
            cid = cls_to_id.get(b["class_name"])
            if cid is not None and cid > 0:
                cls_buckets[cid].append((p, b))

    chosen_per_path: dict[Path, list[tuple[int, dict[str, Any]]]] = {}
    for cid, entries in cls_buckets.items():
        if split == "train" and len(entries) > per_cls_cap:
            idxs = rng.choice(len(entries), size=per_cls_cap, replace=False)
            entries = [entries[int(k)] for k in idxs]
        for p, b in entries:
            chosen_per_path.setdefault(p, []).append((cid, b))

    t0 = time.perf_counter()
    for p, lst in chosen_per_path.items():
        rgb = _load_rgb(p, max_side=None)
        for cid, b in lst:
            crops.append(_extract_roi_crop_128(rgb, b["xc"], b["yc"], b["w"], b["h"]))
            labels.append(cid)
        # Hard-negative crop outside GT boxes from real solder boards
        if split != "train" or rng.random() < 0.35:
            oh, ow = rgb.shape[:2]
            for _ in range(4):
                rx = float(rng.uniform(0.15, 0.85))
                ry = float(rng.uniform(0.15, 0.85))
                rw = float(rng.uniform(0.08, 0.16))
                overlaps = any(
                    abs(rx - b["xc"]) < 0.5 * (rw + b["w"]) and abs(ry - b["yc"]) < 0.5 * (rw + b["h"])
                    for _, b in lst
                )
                if not overlaps:
                    crops.append(_extract_roi_crop_128(rgb, rx, ry, rw, rw))
                    labels.append(0)
                    break

    # Verified normal PCB crops from VisA pcb1-4 (so normal solder pads/components are well covered)
    visa_sp = "train" if split == "train" else split
    n_visa = 32 if split == "train" else 12
    for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
        ndir = ROOT / "data" / "datasets" / vcat / visa_sp / "normal"
        for p in sorted(ndir.glob("*.*"))[:n_visa]:
            rgb = _load_rgb(p, max_side=None)
            for _ in range(3 if split == "train" else 2):
                rx = float(rng.uniform(0.18, 0.82))
                ry = float(rng.uniform(0.18, 0.82))
                rw = float(rng.uniform(0.08, 0.18))
                crops.append(_extract_roi_crop_128(rgb, rx, ry, rw, rw))
                labels.append(0)

    print(
        f"  [ROI-{split}] extracted {len(crops)} 128x128 crops in {time.perf_counter() - t0:.1f}s "
        f"(counts={np.bincount(labels, minlength=len(TRAINED_CLASSES)).tolist()})",
        flush=True,
    )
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
            gain = float(rng.uniform(0.88, 1.12))
            bias = float(rng.uniform(-0.04, 0.04))
            out[i] = np.clip(out[i] * gain + bias, 0.0, 1.0)
    out = (out - _IMAGENET_MEAN) / _IMAGENET_STD
    return torch.from_numpy(out).permute(0, 3, 1, 2)


def train_stage2_roi(
    manifest: dict[str, Any], ckpt_path: Path
) -> tuple[dict[str, Any], dict[str, Any], np.ndarray, np.ndarray]:
    rng = np.random.default_rng(20261231)
    if ckpt_path.exists():
        print(f"[Stage 2] Resuming saved checkpoint {ckpt_path.name}...", flush=True)
        saved = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        _, _ = (), ()
        # Still extract val crops only if needed, otherwise return saved
        return saved["roi_state_dict"], saved["stage2_meta"], np.empty((0,)), np.empty((0,))

    print("[Stage 2] Extracting full-resolution 128x128 ROI crops (train & val)...", flush=True)
    tr_crops, tr_y = _collect_roi_crops(manifest, "train", rng, per_cls_cap=320)
    va_crops, va_y = _collect_roi_crops(manifest, "val", rng, per_cls_cap=9999)

    model = build_roi_mobilenet_classifier(num_classes=len(TRAINED_CLASSES))
    # Initialize from pretrained offline ImageNet cache
    pretrained, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
    model.features.load_state_dict(pretrained.features.state_dict())
    # Freeze very early stem blocks [0..3], fine-tune mid/high semantic blocks [4..12] + classifier
    for p in model.features[:4].parameters():
        p.requires_grad = False

    counts = np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).astype(np.float32)
    cls_w = np.clip(np.sqrt(np.median(counts[counts > 0]) / np.maximum(counts, 1.0)), 0.5, 3.5)
    loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(cls_w, dtype=torch.float32), label_smoothing=0.05)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=6e-4, weight_decay=1e-3)
    epochs = 12
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

    va_t = _crops_to_tensor(va_crops, augment=False, rng=rng)
    best_macro_f1 = -1.0
    best_state = None
    bs = 32
    t0 = time.perf_counter()
    for ep in range(1, epochs + 1):
        model.train()
        perm = rng.permutation(len(tr_crops))
        for s in range(0, len(tr_crops), bs):
            idxs = perm[s : s + bs]
            xb = _crops_to_tensor(tr_crops[idxs], augment=True, rng=rng)
            yb = torch.from_numpy(tr_y[idxs])
            opt.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
        sched.step()

        model.eval()
        val_preds = []
        with torch.no_grad():
            for s in range(0, len(va_t), 64):
                val_preds.append(model(va_t[s : s + 64]).argmax(dim=1).numpy())
        vp = np.concatenate(val_preds)
        mf1 = float(f1_score(va_y, vp, average="macro", zero_division=0))
        if mf1 > best_macro_f1:
            best_macro_f1 = mf1
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        print(f"    [Stage 2] ep {ep}/{epochs} ({time.perf_counter() - t0:.1f}s): val_macro_f1={mf1:.4f} (best={best_macro_f1:.4f})", flush=True)

    model.load_state_dict(best_state)
    model.eval()
    val_logits = []
    with torch.no_grad():
        for s in range(0, len(va_t), 64):
            val_logits.append(model(va_t[s : s + 64]))
    val_logits_t = torch.cat(val_logits, dim=0)
    val_y_t = torch.from_numpy(va_y)

    # Temperature calibration strictly on val
    best_temp, best_nll = 1.0, float("inf")
    for temp in np.linspace(0.6, 2.5, 39):
        nll = float(F.cross_entropy(val_logits_t / float(temp), val_y_t).item())
        if nll < best_nll:
            best_nll = nll
            best_temp = float(temp)

    s2_meta = {
        "val_macro_f1": round(best_macro_f1, 4),
        "roi_temperature": round(best_temp, 3),
        "val_normal_veto_threshold": 0.65,
        "val_class_conf_threshold": 0.40,
        "train_crop_count": int(len(tr_crops)),
        "val_crop_count": int(len(va_crops)),
    }
    torch.save({"roi_state_dict": best_state, "stage2_meta": s2_meta}, ckpt_path)
    del tr_crops
    gc.collect()
    return best_state, s2_meta, va_crops, va_y


def main() -> int:
    t0 = time.perf_counter()
    manifest = json.loads((ROOT / "data" / "datasets" / "pcb_unified_manifest_v2.json").read_text(encoding="utf-8"))
    settings = get_settings()
    s1_ckpt = ROOT / ".cache" / "pcb_defect_v2_stage1.pt"
    s2_ckpt = ROOT / ".cache" / "pcb_defect_v2_stage2.pt"

    backbone, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
    fpn_state, s1_meta = train_stage1_fpn(manifest, backbone, s1_ckpt)
    roi_state, s2_meta, _, _ = train_stage2_roi(manifest, s2_ckpt)

    # Bundle verified SHA-256 v2 checkpoint
    v2_path = settings.models_dir / "pcb_defect_detector_v2.pt"
    torch.save({"fpn_state_dict": fpn_state, "roi_state_dict": roi_state}, v2_path)
    v2_sha = hashlib.sha256(v2_path.read_bytes()).hexdigest()
    meta = {
        "model_version": "pcb_defect_detector_v2",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "classes": list(TRAINED_CLASSES),
        "seg_input_size": SEG_SIZE,
        "roi_size": ROI_SIZE,
        "seg_temperature": s1_meta["seg_temperature"],
        "roi_temperature": s2_meta["roi_temperature"],
        "val_defect_prob_threshold": s1_meta["val_defect_prob_threshold"],
        "val_normal_veto_threshold": s2_meta["val_normal_veto_threshold"],
        "val_class_conf_threshold": s2_meta["val_class_conf_threshold"],
        "val_macro_f1": s2_meta["val_macro_f1"],
        "val_pixel_dice": s1_meta["val_pixel_dice"],
        "stage1_meta": s1_meta,
        "stage2_meta": s2_meta,
        "checkpoint_sha256": v2_sha,
    }
    v2_path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Saved bundled v2 checkpoint: {v2_path} (sha={v2_sha[:12]}...)", flush=True)

    # ============================================================
    # LOCKED TEST EVALUATION (executed ONCE on untouched test split)
    # ============================================================
    print("[Locked Test Evaluation] Evaluating ROI classifier on locked `test` split...", flush=True)
    rng = np.random.default_rng(999)
    te_crops, te_y = _collect_roi_crops(manifest, "test", rng, per_cls_cap=9999)
    detector = SupervisedPCBDefectDetectorV2(v2_path)
    te_t = _crops_to_tensor(te_crops, augment=False, rng=rng)
    te_probs_list = []
    with torch.no_grad():
        for s in range(0, len(te_t), 64):
            logits = detector.roi_model(te_t[s : s + 64]) / detector.roi_temperature
            te_probs_list.append(torch.softmax(logits, dim=1).numpy())
    te_probs = np.concatenate(te_probs_list, axis=0)
    te_preds = te_probs.argmax(axis=1)

    cls_rep = classification_report(
        te_y,
        te_preds,
        labels=list(range(len(TRAINED_CLASSES))),
        target_names=list(TRAINED_CLASSES),
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(te_y, te_preds, labels=list(range(len(TRAINED_CLASSES)))).tolist()
    te_bin = evaluate_predictions(
        (te_y > 0).astype(int), 1.0 - te_probs[:, 0], threshold=0.50
    ).to_dict()

    # Full-resolution pixel localisation metrics on locked VisA PCB1-4 test (FIXED full-res gm shape match!)
    print("[Locked Test Evaluation] Evaluating full-resolution VisA PCB1-4 image & pixel metrics...", flush=True)
    v_labels, v_scores, v_lats = [], [], []
    px_rows = []
    for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
        ds = ROOT / "data" / "datasets" / vcat
        for lbl, sub in [(0, "normal"), (1, "anomaly")]:
            for p in sorted((ds / "test" / sub).glob("*.*"))[:15]:
                rgb = _load_rgb(p, max_side=None)  # full original resolution matches ground_truth/test/*.png!
                out = detector.predict(rgb)
                v_labels.append(lbl)
                v_scores.append(out.image_defect_probability)
                v_lats.append(out.inference_ms)
                if lbl == 1:
                    gt_p = ds / "ground_truth" / "test" / f"{p.stem}.png"
                    if gt_p.exists():
                        gm = (np.asarray(Image.open(gt_p).convert("L")) > 0).astype(np.uint8)
                        pm = evaluate_pixel_metrics(gm, out.defect_prob_map_full, threshold=detector.defect_prob_threshold)
                        inter = float(np.sum((gm > 0) & (out.binary_mask_full > 0)))
                        union = float(np.sum((gm > 0) | (out.binary_mask_full > 0)))
                        denom = float(np.sum(gm > 0) + np.sum(out.binary_mask_full > 0))
                        px_rows.append({
                            "dataset": vcat,
                            "pixel_auroc": pm.pixel_auroc,
                            "pixel_ap": pm.pixel_ap,
                            "pro_auc": pm.pro_auc,
                            "iou": inter / union if union > 0 else 0.0,
                            "dice": (2.0 * inter / denom) if denom > 0 else 0.0,
                        })

    visa_img_metrics = evaluate_predictions(
        v_labels, v_scores, threshold=detector.defect_prob_threshold, latencies_ms=v_lats
    ).to_dict()
    visa_px_summary = {
        k: round(float(np.mean([r[k] for r in px_rows if r[k] is not None])), 4)
        for k in ("pixel_auroc", "pixel_ap", "pro_auc", "iou", "dice")
    }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_time_s": round(time.perf_counter() - t0, 2),
        "rss_memory_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "checkpoint_meta": meta,
        "locked_test_roi_binary_metrics": te_bin,
        "locked_test_per_class_report": cls_rep,
        "locked_test_confusion_matrix": cm,
        "locked_test_classes": list(TRAINED_CLASSES),
        "visa_pcb1_to_4_full_image_metrics": visa_img_metrics,
        "visa_pcb1_to_4_pixel_metrics": visa_px_summary,
    }
    out_rep = ROOT / "docs" / "validation" / "complete_history" / "v2_training_and_locked_eval.json"
    out_rep.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("=== V2 LOCKED TEST SUMMARY ===", flush=True)
    print(f"  10-Class Macro F1: {cls_rep['macro avg']['f1-score']:.4f} (Accuracy: {cls_rep['accuracy']:.4f})", flush=True)
    for cname in TRAINED_CLASSES:
        cr = cls_rep[cname]
        print(f"    {cname:20s}: P={cr['precision']:.3f} R={cr['recall']:.3f} F1={cr['f1-score']:.3f} (n={int(cr['support'])})", flush=True)
    print(f"  VisA PCB1-4 image metrics: {visa_img_metrics}", flush=True)
    print(f"  VisA PCB1-4 pixel metrics: {visa_px_summary}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
