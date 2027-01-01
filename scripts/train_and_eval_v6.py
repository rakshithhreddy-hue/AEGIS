"""Train & Evaluate AEGIS V6 — RAM-Safe Disk-Sharded Hard-Negative Stage 1 FPN + Stage 2 ROI + Ablations.

Preserves V1, V2, V3 (default production baseline), V4, and V5 checkpoints completely untouched!

Key improvements over previous draft:
1. Disk-backed fp16 FPN feature shards (`.cache/v6_fpn_shards/`) keep peak RAM < 400 MB on 7.83 GB host.
2. Each unique image is extracted & cached ONCE; hard-normal upweighting is performed via epoch index sampling.
3. Explicit hard-negative peak suppression loss (top-64 + p99 squared probability penalty on clean boards).
4. Validation-only Stage 1 temperature calibration (NLL) + recall-constrained hard-normal-aware threshold selection.
5. Controlled ablation comparing V6-A (retrained FPN + V5 Stage 2) vs V6-B (retrained FPN + V6 Stage 2 with
   hard-normal multi-scale ROIs + any verified V6 real defect training photos).
6. Full apples-to-apples evaluation of V3, V4, V5, and V6 across ALL 7 existing domains + fresh V6SEAL:
   - v3_clean_test, pcbsp_locked_test, visa_anomaly_locked_test, quarantined_synthetic_cutout_test
   - visa_stage1_seg (pixel AUROC, AP, IoU, Dice, AU-PRO)
   - HIST-01..07, CHAL-01..33, SEAL-01..20, and fresh independent V6SEAL
   - Stage 3 Bayes cost-optimal triage vs fixed/band baselines + latency & RSS RAM + Wilson 95% CIs.

Zero leakage invariant: CHAL-01..33, SEAL-01..20, and V6SEAL are 100% excluded from train/val/calibration.
"""

from __future__ import annotations

import gc
import hashlib
import json
import math
import os
import shutil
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
from sklearn.metrics import classification_report, confusion_matrix, f1_score, roc_auc_score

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
from aegis.engines.pin_inspector import inspect_header_pins
from aegis.engines.preprocessing import TransformMeta, preprocess_image
from aegis.engines.reliability import (
    build_markup_exclusion_mask,
    detect_composite_collage,
    detect_markup_contamination,
)
from aegis.engines.rl_triage import (
    ACTION_AUTO_FAIL,
    ACTION_AUTO_PASS,
    ACTION_ESCALATE_REVIEW,
    TriageCostMatrix,
    bayes_optimal_triage_actions,
    evaluate_triage_policy,
)
from aegis.engines.spatial import render_classified_defect_overlay

torch.set_num_threads(4)

SEG_SIZE = 512
SEG_MASK_SIZE = 128
ROI_SIZE = 128
SHARD_SIZE = 64
SHARD_ROOT = ROOT / ".cache" / "v6_fpn_shards"
_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

SEG_TO_TRAINED = {
    "pcb_damage": "physical_damage",
    "short_circuit": "solder_bridge",
    "dry_joint": "insufficient_solder",
    "incorrect_installation": "shifted_component",
}

HIST_GROUND_TRUTH: dict[str, tuple[str, int, bool, str]] = {
    "HIST-01": ("solder_bridge", 1, False, "Macro green thru-hole PCB — solder bridge blob"),
    "HIST-02": ("physical_damage", 1, False, "Blue PCB with arrow markup + damaged SMD/stain"),
    "HIST-03": ("burn", 1, False, "High-res green PCB — catastrophic thermal burn crater"),
    "HIST-04": ("solder_void", 1, False, "Macro green PCB — central solder cavity + cluster"),
    "HIST-05": ("physical_damage", 1, False, "Blue HC-SR04 — bent Vcc header pin (J1)"),
    "HIST-06": ("solder_void", 1, False, "Re-encoded duplicate capture of HIST-04 view"),
    "HIST-07": ("composite_collage", 1, True, "Side-by-side 817 optocoupler comparison collage"),
}


def _wilson_ci(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4 * n)) / n) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def _load_rgb(path: Path, max_side: int | None = None) -> np.ndarray:
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        if max_side is not None:
            w, h = rgb.size
            if max(w, h) > max_side:
                sc = max_side / float(max(w, h))
                rgb = rgb.resize((max(1, round(w * sc)), max(1, round(h * sc))), Image.Resampling.BILINEAR)
        return np.asarray(rgb, dtype=np.uint8)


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


def _load_coco_items(manifest: dict[str, Any], split: str) -> list[dict[str, Any]]:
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
        bxs, polys = [], []
        for a in anns_by_img.get(im_info["id"], []):
            mapped = SEG_TO_TRAINED.get(cats.get(a["category_id"], ""))
            if mapped and len(a.get("bbox", [])) == 4:
                bx, by, bw, bh = a["bbox"]
                bxs.append({"class_name": mapped, "xc": (bx + 0.5 * bw) / iw, "yc": (by + 0.5 * bh) / ih, "w": bw / iw, "h": bh / ih})
            for seg in a.get("segmentation", []) if isinstance(a.get("segmentation"), list) else []:
                if len(seg) >= 6:
                    polys.append(np.asarray(seg, dtype=np.float32).reshape(-1, 2))
        out.append({"path": p, "boxes": bxs, "polys": polys, "gt_mask_path": None, "is_hard_normal": False, "is_wiki_hn": False, "repeat": 1})
    return out


def _gather_v6_seg_items(manifest: dict[str, Any], split: str, max_solder: int, max_pcbsp_norm: int) -> list[dict[str, Any]]:
    """Collect UNIQUE images (with `repeat` metadata for epoch sampling, zero cache duplication)."""
    items: list[dict[str, Any]] = []
    # 1. Clean ParsaVictor defect boxes (prioritize rare classes!)
    solder = [r for r in manifest["solder_9cls_records"] if r["split"] == split and r.get("boxes")]
    rarity = ["burn", "oxidation", "solder_void", "shifted_component", "physical_damage", "missing_component", "insufficient_solder", "excess_solder", "solder_bridge"]

    def _rank(r: dict[str, Any]) -> tuple[int, str]:
        return (min((rarity.index(b["class_name"]) if b["class_name"] in rarity else 50) for b in r["boxes"]), r["rel_path"])

    for r in sorted(solder, key=_rank)[:max_solder]:
        items.append({"path": ROOT / r["rel_path"], "boxes": r["boxes"], "polys": [], "gt_mask_path": None, "is_hard_normal": False, "is_wiki_hn": False, "repeat": 1})

    # 2. keremberke COCO defect polygons
    items.extend(_load_coco_items(manifest, split))

    # 3. Real pixel-masked VisA PCB1-4 anomalies (HIST-05 already quarantined!)
    for r in manifest.get("visa_anomaly_records", []):
        if r["split"] != split:
            continue
        items.append({
            "path": ROOT / r["rel_path"], "boxes": [], "polys": [],
            "gt_mask_path": ROOT / r["mask_rel_path"], "is_hard_normal": False, "is_wiki_hn": False, "repeat": 1,
        })

    # 4. VisA normal boards (overhead clean)
    n_visa = 22 if split == "train" else 10
    for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
        for p in sorted((ROOT / "data/datasets" / vcat / split / "normal").glob("*.*"))[:n_visa]:
            items.append({"path": p, "boxes": [], "polys": [], "gt_mask_path": None, "is_hard_normal": True, "is_wiki_hn": False, "repeat": 1})

    # 5. PCBSPDefect normal boards (zero-mask real industrial solder joints)
    pcbsp_n = [r for r in manifest["pcbsp_records"] if r["split"] == split and r["unified_class"] == "normal"]
    for r in pcbsp_n[:max_pcbsp_norm]:
        items.append({"path": ROOT / r["rel_path"], "boxes": [], "polys": [], "gt_mask_path": None, "is_hard_normal": True, "is_wiki_hn": False, "repeat": 1})

    # 6. Visually audited diverse Wikimedia hard-normal PCBs (repeat=3 in train for strong suppression!)
    for r in manifest.get("v6_hard_normal_records", []):
        if r["split"] == split:
            items.append({"path": ROOT / r["local_rel_path"], "boxes": [], "polys": [], "gt_mask_path": None, "is_hard_normal": True, "is_wiki_hn": True, "repeat": 3 if split == "train" else 1})

    # 7. V5 Wikimedia clean studio dev boards in train (repeat=3!)
    if split == "train":
        for r in manifest.get("v5_wikimedia_train_records", []):
            if r["verified_category"] == "normal":
                items.append({"path": ROOT / r["local_rel_path"], "boxes": [], "polys": [], "gt_mask_path": None, "is_hard_normal": True, "is_wiki_hn": True, "repeat": 3})

    return items


def _build_mask_128(item: dict[str, Any], orig_h: int, orig_w: int, tf: TransformMeta) -> np.ndarray:
    canvas = np.zeros((SEG_SIZE, SEG_SIZE), dtype=np.float32)
    if item["gt_mask_path"] is not None and Path(item["gt_mask_path"]).is_file():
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
            bw, bh = b["w"] * 0.85, b["h"] * 0.85
            x0 = max(0, int(round((b["xc"] - 0.5 * bw) * tf.resized_width + tf.pad_left)))
            x1 = min(SEG_SIZE, max(x0 + 2, int(round((b["xc"] + 0.5 * bw) * tf.resized_width + tf.pad_left))))
            y0 = max(0, int(round((b["yc"] - 0.5 * bh) * tf.resized_height + tf.pad_top)))
            y1 = min(SEG_SIZE, max(y0 + 2, int(round((b["yc"] + 0.5 * bh) * tf.resized_height + tf.pad_top))))
            canvas[y0:y1, x0:x1] = 1.0
    m128 = cv2.resize(canvas, (SEG_MASK_SIZE, SEG_MASK_SIZE), interpolation=cv2.INTER_AREA)
    return (m128 >= 0.25).astype(np.float32)


def _extract_fpn_shards(backbone: Any, items: list[dict[str, Any]], tag: str) -> dict[str, Any]:
    """Write fp16 FPN tensors to disk shards so RAM stays < 350 MB."""
    sdir = SHARD_ROOT / tag
    meta_p = sdir / "meta.json"
    if meta_p.is_file():
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        if meta.get("count") == len(items) and meta.get("balanced_shuffle") is True and all((sdir / f).is_file() for f in meta["shards"]):
            print(f"  [{tag}] reusing {len(meta['shards'])} balanced disk shards ({meta['count']} unique imgs)", flush=True)
            return meta
    if sdir.exists():
        shutil.rmtree(sdir)
    sdir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    shard_names: list[str] = []
    bs = 8
    for sh_idx, start in enumerate(range(0, len(items), SHARD_SIZE)):
        chunk = items[start : start + SHARD_SIZE]
        f4_l, f8_l, f16_l, f32_l = [], [], [], []
        masks_l, hn_l, w_l, rep_l = [], [], [], []
        for i in range(0, len(chunk), bs):
            sub = chunk[i : i + bs]
            lbs = []
            for it in sub:
                rgb = _load_rgb(it["path"], max_side=960)
                oh, ow = rgb.shape[:2]
                lb, tf = preprocess_image(rgb, target_size=SEG_SIZE)
                lbs.append(lb)
                masks_l.append(_build_mask_128(it, oh, ow, tf))
                hn_l.append(1.0 if it["is_hard_normal"] else 0.0)
                w_l.append(1.0 if it["is_wiki_hn"] else 0.0)
                rep_l.append(int(it["repeat"]))
            arr = (np.stack(lbs, axis=0).astype(np.float32) / 255.0 - _IMAGENET_MEAN) / _IMAGENET_STD
            t_in = torch.from_numpy(arr).permute(0, 3, 1, 2)
            with torch.no_grad():
                h = t_in
                outs: dict[int, Any] = {}
                for idx, layer in enumerate(backbone.features):
                    h = layer(h)
                    if idx in (1, 3, 8, 12):
                        outs[idx] = h.half()
            f4_l.append(outs[1])
            f8_l.append(outs[3])
            f16_l.append(outs[8])
            f32_l.append(outs[12])
        sname = f"shard_{sh_idx:03d}.pt"
        torch.save({
            "f4": torch.cat(f4_l, dim=0),
            "f8": torch.cat(f8_l, dim=0),
            "f16": torch.cat(f16_l, dim=0),
            "f32": torch.cat(f32_l, dim=0),
            "masks": torch.from_numpy(np.stack(masks_l, axis=0).astype(np.float32)),
            "is_hn": torch.from_numpy(np.asarray(hn_l, dtype=np.float32)),
            "is_wiki_hn": torch.from_numpy(np.asarray(w_l, dtype=np.float32)),
            "repeats": rep_l,
        }, sdir / sname)
        shard_names.append(sname)
        del f4_l, f8_l, f16_l, f32_l, masks_l, hn_l, w_l, rep_l
        gc.collect()
        if (sh_idx + 1) % 4 == 0 or start + SHARD_SIZE >= len(items):
            rss = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
            print(f"    [{tag}] shard {sh_idx+1} ({min(start+SHARD_SIZE, len(items))}/{len(items)}) RSS={rss:.0f} MB", flush=True)

    meta = {"tag": tag, "count": len(items), "balanced_shuffle": True, "shards": shard_names, "elapsed_s": round(time.perf_counter() - t0, 1)}
    meta_p.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"  [{tag}] saved {len(shard_names)} shards ({len(items)} unique imgs) in {meta['elapsed_s']}s", flush=True)
    return meta


def _v6_stage1_loss(
    logits: torch.Tensor, targets: torch.Tensor, is_hard_normal: torch.Tensor, is_wiki_hn: torch.Tensor
) -> torch.Tensor:
    """Balanced positive-weighted Focal-BCE + soft Dice + image-level top-k BCE + gentle HN suppression.

    Diagnostic fix: the previous draft used pos_w=3.0 against hn_penalty=8.8 which collapsed
    Stage 1 probabilities to 0 (val_dice=0.0000, auc_wiki=0.227). Balancing pos_w=10.0, dice=1.1,
    and an explicit image-level peak BCE ensures real defect regions stay sharp while clean
    diverse normal boards (incl. white-bg studio PCBs) are pushed cleanly below threshold.
    """
    probs = torch.sigmoid(logits)
    bce = F.binary_cross_entropy_with_logits(logits, targets, reduction="none")
    pt = torch.where(targets > 0.5, probs, 1.0 - probs)
    focal = ((1.0 - pt) ** 1.0) * bce
    pos_w = torch.where(targets > 0.5, 10.0, 1.0)
    focal_loss = (focal * pos_w).mean()

    has_pos = targets.amax(dim=(1, 2, 3)) > 0.5
    if has_pos.any():
        pp, tt = probs[has_pos], targets[has_pos]
        inter = (pp * tt).sum(dim=(1, 2, 3))
        denom = pp.sum(dim=(1, 2, 3)) + tt.sum(dim=(1, 2, 3)) + 1e-4
        dice = 1.0 - ((2.0 * inter + 1e-4) / denom).mean()
    else:
        dice = torch.tensor(0.0, device=logits.device)

    # Image-level top-k logit BCE directly aligns training with 0.7*max + 0.3*p98 scoring!
    flat_lg = logits.flatten(1)
    top32_lg = torch.topk(flat_lg, k=min(32, flat_lg.shape[1]), dim=1).values
    img_lg = 0.5 * flat_lg.amax(dim=1) + 0.5 * top32_lg.mean(dim=1)
    img_tgt = has_pos.float()
    # Gentle upweight for Wikimedia hard-normal boards (1.5x instead of 8.8x!)
    img_w = torch.where(is_wiki_hn > 0.5, 1.5, 1.0)
    img_bce = (F.binary_cross_entropy_with_logits(img_lg, img_tgt, reduction="none") * img_w).mean()

    # Gentle hard-negative peak suppression on clean boards
    neg_mask = is_hard_normal > 0.5
    if neg_mask.any():
        neg_p = probs[neg_mask].flatten(1)
        topk = torch.topk(neg_p, k=min(64, neg_p.shape[1]), dim=1).values
        hn_penalty = (topk ** 2).mean() * 0.35
    else:
        hn_penalty = torch.tensor(0.0, device=logits.device)

    return focal_loss + 1.10 * dice + 0.35 * img_bce + hn_penalty


def _eval_stage1_shards(head: Any, va_meta: dict[str, Any], temp: float = 1.0) -> dict[str, Any]:
    head.eval()
    va_dir = SHARD_ROOT / va_meta["tag"]
    all_logits_img, all_probs_max_p98 = [], []
    all_gt_img, all_is_hn, all_is_wiki = [], [], []
    inter_tot, denom_tot = 0.0, 0.0
    bs = 16
    with torch.no_grad():
        for sname in va_meta["shards"]:
            sh = torch.load(va_dir / sname, map_location="cpu", weights_only=True)
            n = sh["f4"].shape[0]
            for s in range(0, n, bs):
                sl = slice(s, min(s + bs, n))
                lg = head(sh["f4"][sl].float(), sh["f8"][sl].float(), sh["f16"][sl].float(), sh["f32"][sl].float()).squeeze(1)
                pr = torch.sigmoid(lg / max(temp, 1e-3)).numpy()
                gt_m = sh["masks"][sl].numpy()
                gt_bin = gt_m >= 0.5
                pr_bin = pr >= 0.45
                inter_tot += float(np.sum(pr_bin & gt_bin))
                denom_tot += float(np.sum(pr_bin) + np.sum(gt_bin))
                all_gt_img.append((gt_m.max(axis=(1, 2)) > 0.5).astype(int))
                all_is_hn.append(sh["is_hn"][sl].numpy())
                all_is_wiki.append(sh["is_wiki_hn"][sl].numpy())
                lg_np = lg.numpy()
                for p_i, l_i in zip(pr, lg_np):
                    all_probs_max_p98.append(float(0.7 * p_i.max() + 0.3 * np.percentile(p_i, 98)))
                    all_logits_img.append(float(0.7 * l_i.max() + 0.3 * np.percentile(l_i, 98)))
            del sh
    gt_img = np.concatenate(all_gt_img)
    is_hn = np.concatenate(all_is_hn)
    is_wiki = np.concatenate(all_is_wiki)
    scores = np.asarray(all_probs_max_p98, dtype=np.float64)
    img_logits = np.asarray(all_logits_img, dtype=np.float64)
    dice = (2.0 * inter_tot / denom_tot) if denom_tot > 0 else 0.0
    auroc_all = float(roc_auc_score(gt_img, scores)) if len(set(gt_img)) > 1 else 0.0
    # Specific AUROC separating defect images vs Wikimedia hard-normal boards!
    wiki_mask = (gt_img == 1) | (is_wiki > 0.5)
    auroc_wiki = float(roc_auc_score(gt_img[wiki_mask], scores[wiki_mask])) if len(set(gt_img[wiki_mask])) > 1 else auroc_all
    return {
        "dice": dice, "auroc_all": auroc_all, "auroc_wiki": auroc_wiki,
        "gt_img": gt_img, "is_hn": is_hn, "is_wiki": is_wiki, "scores": scores, "img_logits": img_logits,
    }


def _select_hn_aware_threshold(ev: dict[str, Any]) -> dict[str, Any]:
    """Validation-only recall-constrained hard-normal-aware threshold (NEVER touches sealed/chal)."""
    gt = ev["gt_img"]
    sc = ev["scores"]
    is_wiki = ev["is_wiki"] > 0.5
    cal_youden = select_validation_threshold(gt, sc, method="youden")
    best_thr = float(cal_youden["threshold"])
    best_obj = -1e9
    best_stats: dict[str, Any] = {}
    for thr in np.linspace(0.25, 0.85, 121):
        pred = sc >= thr
        tp = int(np.sum(pred & (gt == 1)))
        fn = int(np.sum((~pred) & (gt == 1)))
        fp_all = int(np.sum(pred & (gt == 0)))
        fp_wiki = int(np.sum(pred & is_wiki))
        rec = tp / max(tp + fn, 1)
        fpr_all = fp_all / max(int(np.sum(gt == 0)), 1)
        fpr_wiki = fp_wiki / max(int(np.sum(is_wiki)), 1)
        if rec < 0.94:
            continue
        # Maximize (recall - 0.65*fpr_wiki - 0.35*fpr_all)
        obj = rec - 0.65 * fpr_wiki - 0.35 * fpr_all
        if obj > best_obj or (abs(obj - best_obj) < 1e-6 and thr > best_thr):
            best_obj = obj
            best_thr = float(thr)
            best_stats = {"val_recall": round(rec, 4), "val_fpr_all": round(fpr_all, 4), "val_fpr_wiki": round(fpr_wiki, 4), "fp_wiki": fp_wiki, "n_wiki": int(np.sum(is_wiki))}
    if not best_stats:
        best_stats = {"fallback": "youden", **cal_youden}
    return {"threshold": round(best_thr, 4), "method": "val_recall_ge_94_hn_aware", "youden_reference": cal_youden, **best_stats}


def train_v6_stage1(manifest: dict[str, Any], backbone: Any, ckpt_path: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if ckpt_path.exists():
        print(f"[Stage 1 V6] Resuming {ckpt_path.name}...", flush=True)
        sv = torch.load(ckpt_path, map_location="cpu", weights_only=True)
        return sv["fpn_state_dict"], sv["stage1_meta"]

    print("[Stage 1 V6] Preparing balanced-shuffled RAM-safe disk shards (incl. diverse hard-normal Wikimedia + VisA anomalies)...", flush=True)
    tr_items = _gather_v6_seg_items(manifest, "train", max_solder=520, max_pcbsp_norm=90)
    va_items = _gather_v6_seg_items(manifest, "val", max_solder=160, max_pcbsp_norm=30)
    # CRITICAL FIX: Shuffle deterministically BEFORE sharding so EVERY shard & BatchNorm batch
    # sees a balanced mix of defects, VisA/PCBSP normals, and Wikimedia hard normals!
    shuf_rng = np.random.default_rng(20270106)
    shuf_rng.shuffle(tr_items)
    shuf_rng.shuffle(va_items)
    tr_pos = sum(1 for x in tr_items if not x["is_hard_normal"])
    va_pos = sum(1 for x in va_items if not x["is_hard_normal"])
    tr_wiki = sum(1 for x in tr_items if x["is_wiki_hn"])
    va_wiki = sum(1 for x in va_items if x["is_wiki_hn"])
    print(f"  Train UNIQUE: {len(tr_items)} ({tr_pos} defect, {len(tr_items)-tr_pos} norm incl. {tr_wiki} wiki HN)", flush=True)
    print(f"  Val   UNIQUE: {len(va_items)} ({va_pos} defect, {len(va_items)-va_pos} norm incl. {va_wiki} wiki HN)", flush=True)

    tr_meta = _extract_fpn_shards(backbone, tr_items, "train")
    va_meta = _extract_fpn_shards(backbone, va_items, "val")

    torch.manual_seed(20270106)
    head = build_fpn_segmentation_head()
    opt = torch.optim.AdamW(head.parameters(), lr=3.0e-3, weight_decay=2.0e-4)
    epochs = 14
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    rng = np.random.default_rng(20270106)
    tr_dir = SHARD_ROOT / tr_meta["tag"]

    best_score = -1.0
    best_state = None
    best_stats: dict[str, Any] = {}
    ep_hist = []
    bs = 24
    t_tr = time.perf_counter()

    for ep in range(1, epochs + 1):
        head.train()
        sh_order = rng.permutation(len(tr_meta["shards"]))
        losses = []
        for s_idx in sh_order:
            sh = torch.load(tr_dir / tr_meta["shards"][int(s_idx)], map_location="cpu", weights_only=True)
            # Repeat Wikimedia hard-normal indices 2x max (balanced, avoids normal dominance!)
            idxs_list: list[int] = []
            for j, rep in enumerate(sh["repeats"]):
                idxs_list.extend([j] * min(int(rep), 2))
            perm = rng.permutation(idxs_list)
            for s in range(0, len(perm), bs):
                b = torch.as_tensor(perm[s : s + bs], dtype=torch.long)
                f4 = sh["f4"][b].float()
                f8 = sh["f8"][b].float()
                f16 = sh["f16"][b].float()
                f32 = sh["f32"][b].float()
                tgt = sh["masks"][b].unsqueeze(1)
                hn_t = sh["is_hn"][b]
                wk_t = sh["is_wiki_hn"][b]
                opt.zero_grad()
                loss = _v6_stage1_loss(head(f4, f8, f16, f32), tgt, hn_t, wk_t)
                loss.backward()
                opt.step()
                losses.append(float(loss.item()))
            del sh
        sched.step()
        gc.collect()

        ev = _eval_stage1_shards(head, va_meta, temp=1.0)
        comb = 0.40 * ev["dice"] + 0.30 * ev["auroc_all"] + 0.30 * ev["auroc_wiki"]
        ep_hist.append({
            "epoch": ep,
            "train_loss": round(float(np.mean(losses)), 4),
            "val_dice": round(ev["dice"], 4),
            "val_auroc_all": round(ev["auroc_all"], 4),
            "val_auroc_wiki": round(ev["auroc_wiki"], 4),
            "combined": round(comb, 4),
        })
        if comb > best_score:
            best_score = comb
            best_state = {k: v.clone() for k, v in head.state_dict().items()}
            best_stats = {"val_dice": ev["dice"], "val_auroc_all": ev["auroc_all"], "val_auroc_wiki": ev["auroc_wiki"]}
        if ep in (1, 2, 4, 6, 8, 10, 12, epochs):
            rss = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
            print(
                f"    [Stage 1 V6] ep {ep:02d}/{epochs} ({time.perf_counter()-t_tr:.1f}s, RSS={rss:.0f}MB): "
                f"loss={np.mean(losses):.4f} dice={ev['dice']:.4f} auc_all={ev['auroc_all']:.4f} auc_wiki={ev['auroc_wiki']:.4f}",
                flush=True,
            )

    # Temperature calibrate Stage 1 on val image-level NLL!
    head.load_state_dict(best_state)
    ev_raw = _eval_stage1_shards(head, va_meta, temp=1.0)
    lg_t = torch.from_numpy(ev_raw["img_logits"].astype(np.float32))
    gt_t = torch.from_numpy(ev_raw["gt_img"].astype(np.float32))
    best_temp, best_nll = 1.0, float("inf")
    for temp in np.linspace(0.6, 2.5, 39):
        nll = float(F.binary_cross_entropy_with_logits(lg_t / float(temp), gt_t).item())
        if nll < best_nll:
            best_nll, best_temp = nll, float(temp)

    ev_cal = _eval_stage1_shards(head, va_meta, temp=best_temp)
    cal = _select_hn_aware_threshold(ev_cal)
    hn_scores = ev_cal["scores"][ev_cal["is_hn"] > 0.5]
    wk_scores = ev_cal["scores"][ev_cal["is_wiki"] > 0.5]
    s1_meta = {
        "val_pixel_dice": round(float(best_stats["val_dice"]), 4),
        "val_img_auroc": round(float(ev_cal["auroc_all"]), 4),
        "val_wiki_hn_auroc": round(float(ev_cal["auroc_wiki"]), 4),
        "seg_temperature": round(best_temp, 3),
        "val_nll_after_temp": round(best_nll, 4),
        "val_defect_prob_threshold": float(cal["threshold"]),
        "val_detection_cal": cal,
        "val_hard_normal_p95": round(float(np.percentile(hn_scores, 95)), 4) if len(hn_scores) else None,
        "val_wiki_hn_p95": round(float(np.percentile(wk_scores, 95)), 4) if len(wk_scores) else None,
        "train_unique_images": len(tr_items),
        "train_wiki_hard_normals": tr_wiki,
        "val_unique_images": len(va_items),
        "val_wiki_hard_normals": va_wiki,
        "epoch_history": ep_hist,
    }
    torch.save({"fpn_state_dict": best_state, "stage1_meta": s1_meta}, ckpt_path)
    gc.collect()
    print(f"  [Stage 1 V6 DONE] T_seg={best_temp:.3f} thr={cal['threshold']:.4f} auc_all={ev_cal['auroc_all']:.4f} auc_wiki={ev_cal['auroc_wiki']:.4f} dice={best_stats['val_dice']:.4f} wiki_p95={s1_meta['val_wiki_hn_p95']}", flush=True)
    return best_state, s1_meta


def _collect_solder_visa_crops(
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
        for it in _load_coco_items(manifest, split):
            for b in it["boxes"]:
                cid = cls_to_id.get(b["class_name"])
                if cid is not None and cid > 0:
                    buckets[cid].append((it["path"], b))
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
            for p in sorted((ROOT / "data/datasets" / vcat / split / "normal").glob("*.*"))[:n_visa]:
                rgb = _load_rgb(p)
                for _ in range(3 if split == "train" else 2):
                    rx, ry, rw = float(rng.uniform(0.18, 0.82)), float(rng.uniform(0.18, 0.82)), float(rng.uniform(0.08, 0.18))
                    crops.append(_crop_box_128(rgb, rx, ry, rw, rw))
                    labels.append(0)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _collect_visa_anom_crops(manifest: dict[str, Any], split: str) -> tuple[np.ndarray, np.ndarray]:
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


def _collect_pcbsp_crops(manifest: dict[str, Any], split: str, rng: np.random.Generator, cap: int) -> tuple[np.ndarray, np.ndarray]:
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
        if len(paths) > cap:
            idxs = rng.choice(len(paths), size=cap, replace=False)
            paths = [paths[int(k)] for k in idxs]
        for p in paths:
            rgb = _load_rgb(p)
            lb, _ = preprocess_image(rgb, target_size=ROI_SIZE)
            crops.append(lb)
            labels.append(cid)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _collect_wiki_roi_crops(manifest: dict[str, Any], split: str, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    crops, labels = [], []
    if split == "train":
        for r in manifest.get("v5_wikimedia_train_records", []):
            cid = cls_to_id.get(r["verified_category"])
            if cid is None:
                continue
            rgb = _load_rgb(ROOT / r["local_rel_path"], max_side=960)
            lb, _ = preprocess_image(rgb, target_size=ROI_SIZE)
            for _ in range(5 if cid == 1 else 3):
                crops.append(lb)
                labels.append(cid)
            for _ in range(8 if cid == 0 else 6):
                crops.append(_crop_box_128(rgb, float(rng.uniform(0.2, 0.8)), float(rng.uniform(0.2, 0.8)), float(rng.uniform(0.25, 0.60)), float(rng.uniform(0.25, 0.60))))
                labels.append(cid)
    for r in manifest.get("v6_hard_normal_records", []):
        if r["split"] != split:
            continue
        rgb = _load_rgb(ROOT / r["local_rel_path"], max_side=960)
        lb, _ = preprocess_image(rgb, target_size=ROI_SIZE)
        crops.append(lb)
        labels.append(0)
        for _ in range(4 if split == "train" else 2):
            crops.append(_crop_box_128(rgb, float(rng.uniform(0.2, 0.8)), float(rng.uniform(0.2, 0.8)), float(rng.uniform(0.22, 0.55)), float(rng.uniform(0.22, 0.55))))
            labels.append(0)
    # Also incorporate any visually audited V6 real defect training images!
    for r in manifest.get("v6_defect_train_records", []):
        if r.get("split") != split:
            continue
        cid = cls_to_id.get(r["verified_category"])
        if cid is None or cid == 0:
            continue
        rgb = _load_rgb(ROOT / r["local_rel_path"], max_side=960)
        lb, _ = preprocess_image(rgb, target_size=ROI_SIZE)
        for _ in range(4 if split == "train" else 1):
            crops.append(lb)
            labels.append(cid)
        for _ in range(5 if split == "train" else 1):
            crops.append(_crop_box_128(rgb, float(rng.uniform(0.25, 0.75)), float(rng.uniform(0.25, 0.75)), float(rng.uniform(0.28, 0.62)), float(rng.uniform(0.28, 0.62))))
            labels.append(cid)
    if not crops:
        return np.empty((0, ROI_SIZE, ROI_SIZE, 3), dtype=np.uint8), np.empty((0,), dtype=np.int64)
    return np.stack(crops, axis=0), np.asarray(labels, dtype=np.int64)


def _to_t(crops_u8: np.ndarray, augment: bool, rng: np.random.Generator) -> torch.Tensor:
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
            gain = rng.uniform(0.84, 1.16, size=(1, 1, 3)).astype(np.float32)
            bias = float(rng.uniform(-0.06, 0.06))
            out[i] = np.clip(out[i] * gain + bias, 0.0, 1.0)
    out = (out - _IMAGENET_MEAN) / _IMAGENET_STD
    return torch.from_numpy(out).permute(0, 3, 1, 2)


def _predict_probs(model: Any, crops: np.ndarray, temp: float, rng: np.random.Generator) -> np.ndarray:
    if len(crops) == 0:
        return np.empty((0, len(TRAINED_CLASSES)), dtype=np.float32)
    parts = []
    model.eval()
    with torch.no_grad():
        for s in range(0, len(crops), 64):
            t_b = _to_t(crops[s : s + 64], False, rng)
            parts.append(torch.softmax(model(t_b) / max(temp, 1e-3), dim=1).numpy())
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
    bm = evaluate_predictions((y_true > 0).astype(int), 1.0 - probs[:, 0], threshold=0.50).to_dict()
    correct = int(np.sum(preds == y_true))
    return {
        "name": name, "sample_count": int(len(y_true)),
        "accuracy": round(float(rep["accuracy"]), 4),
        "accuracy_95_wilson_ci": _wilson_ci(correct, len(y_true)),
        "macro_f1": round(float(rep["macro avg"]["f1-score"]), 4),
        "weighted_f1": round(float(rep["weighted avg"]["f1-score"]), 4),
        "binary_metrics": bm, "per_class": rep, "confusion_matrix": cm,
        "classes": list(TRAINED_CLASSES),
    }


def _render_hm(pm: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(cv2.applyColorMap(np.clip(pm * 255.0, 0, 255).astype(np.uint8), cv2.COLORMAP_INFERNO), cv2.COLOR_BGR2RGB)


def _save_jpg(rgb: np.ndarray, path: Path, max_side: int = 760) -> None:
    h, w = rgb.shape[:2]
    if max(h, w) > max_side:
        sc = max_side / float(max(h, w))
        rgb = cv2.resize(rgb, (max(1, round(w * sc)), max(1, round(h * sc))), interpolation=cv2.INTER_AREA)
    Image.fromarray(rgb).save(path, format="JPEG", quality=82, optimize=True)


def _eval_domain(recs: list[dict[str, Any]], id_key: str, models: dict[str, Any], assets_dir: Path, prefix: str) -> list[dict[str, Any]]:
    out = []
    for rec in recs:
        cid = rec[id_key]
        rgb = _load_rgb(ROOT / rec["local_rel_path"])
        mk = detect_markup_contamination(rgb)
        excl = build_markup_exclusion_mask(rgb, mk)
        cc = detect_composite_collage(rgb)
        pin_res = None if cc.is_composite else inspect_header_pins(rgb).to_dict()
        per_m, preds = {}, {}
        for k, det in models.items():
            po = det.predict(rgb, exclude_mask=excl)
            preds[k] = po
            regs = [r.to_dict() for r in po.regions[:4]]
            per_m[k] = {
                "image_defect_probability": round(float(po.image_defect_probability), 4),
                "defect_prob_threshold": round(float(po.defect_prob_threshold), 4),
                "anomaly_detected": bool(po.anomaly_detected),
                "affected_area_pct": round(float(po.affected_area_pct), 4),
                "primary_category_key": regs[0]["category_key"] if regs else po.primary_category_key,
                "primary_confidence": round(float(regs[0]["classification_confidence"]), 4) if regs else 0.0,
                "region_count": len(po.regions),
                "inference_ms": round(float(po.inference_ms), 2),
                "regions": regs,
            }
        a_orig = assets_dir / f"{prefix}_{cid}_orig.jpg"
        a_v3 = assets_dir / f"{prefix}_{cid}_v3.jpg"
        a_v4 = assets_dir / f"{prefix}_{cid}_v4.jpg"
        a_v5 = assets_dir / f"{prefix}_{cid}_v5.jpg"
        a_v6 = assets_dir / f"{prefix}_{cid}_v6.jpg"
        a_hm = assets_dir / f"{prefix}_{cid}_hm.jpg"
        a_msk = assets_dir / f"{prefix}_{cid}_msk.jpg"
        _save_jpg(rgb, a_orig)
        _save_jpg(render_classified_defect_overlay(rgb, preds["v3"].binary_mask_full, [r.to_dict() for r in preds["v3"].regions], mk.markup_regions), a_v3)
        _save_jpg(render_classified_defect_overlay(rgb, preds["v4"].binary_mask_full, [r.to_dict() for r in preds["v4"].regions], mk.markup_regions), a_v4)
        _save_jpg(render_classified_defect_overlay(rgb, preds["v5"].binary_mask_full, [r.to_dict() for r in preds["v5"].regions], mk.markup_regions), a_v5)
        _save_jpg(render_classified_defect_overlay(rgb, preds["v6"].binary_mask_full, [r.to_dict() for r in preds["v6"].regions], mk.markup_regions), a_v6)
        _save_jpg(_render_hm(preds["v6"].defect_prob_map_full), a_hm)
        _save_jpg(np.repeat((preds["v6"].binary_mask_full > 0).astype(np.uint8)[:, :, None] * 255, 3, axis=2), a_msk)

        gt_cat = rec["verified_category"]
        gt_bin = int(rec["binary_is_defect"])
        is_comp = bool(rec.get("is_composite_challenge", False))
        s6 = per_m["v6"]
        if is_comp:
            verdict = "VERIFIED CORRECT" if cc.is_composite else "FALSE NEGATIVE"
        elif gt_bin == 0:
            verdict = "VERIFIED CORRECT" if not s6["anomaly_detected"] else "FALSE POSITIVE"
        elif not s6["anomaly_detected"]:
            verdict = "FALSE NEGATIVE"
        elif s6["primary_category_key"] == gt_cat:
            verdict = "VERIFIED CORRECT"
        elif s6["primary_category_key"] == "unclassified":
            verdict = "PARTIALLY CORRECT"
        else:
            verdict = "MISCLASSIFIED"

        out.append({
            "id": cid, "original_filename": rec.get("original_filename", ""), "license": rec.get("license", ""),
            "original_resolution": rec.get("original_resolution", rec.get("resolution", "")), "sha256": rec.get("sha256", ""),
            "verified_category": gt_cat, "binary_is_defect": gt_bin, "is_composite_challenge": is_comp,
            "human_inspection_note": rec.get("human_inspection_note", ""),
            "composite_check": cc.to_dict(), "pin_inspection": pin_res,
            **per_m, "v6_verdict": verdict,
            "assets": {
                "orig": a_orig.relative_to(ROOT).as_posix(), "v3": a_v3.relative_to(ROOT).as_posix(),
                "v4": a_v4.relative_to(ROOT).as_posix(), "v5": a_v5.relative_to(ROOT).as_posix(),
                "v6": a_v6.relative_to(ROOT).as_posix(), "heatmap": a_hm.relative_to(ROOT).as_posix(),
                "mask": a_msk.relative_to(ROOT).as_posix(),
            },
        })
    return out


def _sum_domain(items: list[dict[str, Any]], key: str) -> dict[str, Any]:
    single = [x for x in items if not x["is_composite_challenge"]]
    comp = [x for x in items if x["is_composite_challenge"]]
    yb = np.array([x["binary_is_defect"] for x in single], dtype=np.int64)
    sc = np.array([x[key]["image_defect_probability"] for x in single], dtype=np.float64)
    thr = single[0][key]["defect_prob_threshold"] if single else 0.50
    pred_bin = np.array([1 if x[key]["anomaly_detected"] else 0 for x in single], dtype=np.int64)
    latencies = [float(x[key]["inference_ms"]) for x in single]
    tp = int(np.sum((pred_bin == 1) & (yb == 1)))
    fn = int(np.sum((pred_bin == 0) & (yb == 1)))
    fp = int(np.sum((pred_bin == 1) & (yb == 0)))
    tn = int(np.sum((pred_bin == 0) & (yb == 0)))
    def_n = tp + fn
    norm_n = fp + tn
    prec = tp / max(tp + fp, 1)
    rec = tp / max(tp + fn, 1)
    f1 = (2 * prec * rec / max(prec + rec, 1e-8)) if (prec + rec) > 0 else 0.0
    fpr = fp / max(norm_n, 1)
    fnr = fn / max(def_n, 1)
    bm = evaluate_predictions(yb, sc, threshold=thr).to_dict() if len(set(yb)) > 1 else {}
    bm_out = {
        "sample_count": len(single), "normal_count": norm_n, "anomaly_count": def_n,
        "threshold": thr,
        "auroc": bm.get("auroc"),
        "average_precision": bm.get("average_precision"),
        "tp": tp, "tn": tn, "fp": fp, "fn": fn,
        "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
        "fpr": round(fpr, 4), "fnr": round(fnr, 4),
        "fpr_95_wilson_ci": _wilson_ci(fp, norm_n) if norm_n else None,
        "recall_95_wilson_ci": _wilson_ci(tp, def_n) if def_n else None,
        "mean_latency_ms": round(float(np.mean(latencies)), 2) if latencies else None,
        "p95_latency_ms": round(float(np.percentile(latencies, 95)), 2) if latencies else None,
    }
    cat_ok = sum(1 for x in single if x["binary_is_defect"] == 1 and x[key]["anomaly_detected"] and x[key]["primary_category_key"] == x["verified_category"])
    comp_ok = sum(1 for x in comp if x["composite_check"]["is_composite"])
    return {
        "binary_metrics": bm_out,
        "defect_exact_hits": cat_ok,
        "defect_total": def_n,
        "defect_exact_rate": round(cat_ok / max(def_n, 1), 4) if def_n else None,
        "defect_exact_95_wilson_ci": _wilson_ci(cat_ok, def_n) if def_n else None,
        "normal_pass": tn,
        "normal_total": norm_n,
        "collage_caught": comp_ok,
        "collage_total": len(comp),
    }


def _train_or_load_stage2(
    manifest: dict[str, Any], backbone: Any, s2_cache: Path
) -> tuple[dict[str, Any], dict[str, Any]]:
    if s2_cache.exists():
        print(f"[Stage 2 V6] Resuming {s2_cache.name}...", flush=True)
        sv = torch.load(s2_cache, map_location="cpu", weights_only=True)
        return sv["roi_state_dict"], sv["stage2_meta"]

    rng = np.random.default_rng(20270106)
    print("[Stage 2 V6] Extracting balanced crops (+ hard-normal Wikimedia + V6 defect ROIs)...", flush=True)
    rare_caps = {"solder_void": 900, "burn": 600, "physical_damage": 650, "oxidation": 600, "shifted_component": 450, "missing_component": 450}
    tr_s, tr_ys = _collect_solder_visa_crops(manifest, "train", rng, 340, rare_caps=rare_caps)
    tr_p, tr_yp = _collect_pcbsp_crops(manifest, "train", rng, 180)
    tr_v, tr_yv = _collect_visa_anom_crops(manifest, "train")
    tr_w, tr_yw = _collect_wiki_roi_crops(manifest, "train", rng)
    tr_crops = np.concatenate([tr_s, tr_p, tr_v, tr_w], axis=0)
    tr_y = np.concatenate([tr_ys, tr_yp, tr_yv, tr_yw], axis=0)
    del tr_s, tr_p, tr_v, tr_w
    gc.collect()

    va_s, va_ys = _collect_solder_visa_crops(manifest, "val", rng, 9999)
    va_p, va_yp = _collect_pcbsp_crops(manifest, "val", rng, 120)
    va_v, va_yv = _collect_visa_anom_crops(manifest, "val")
    va_w, va_yw = _collect_wiki_roi_crops(manifest, "val", rng)
    va_crops = np.concatenate([va_s, va_p, va_v, va_w], axis=0)
    va_y = np.concatenate([va_ys, va_yp, va_yv, va_yw], axis=0)
    del va_s, va_p, va_v, va_w
    gc.collect()
    print(f"  V6 Train crops: {len(tr_crops)} | counts={np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)
    print(f"  V6 Val   crops: {len(va_crops)} | counts={np.bincount(va_y, minlength=len(TRAINED_CLASSES)).tolist()}", flush=True)

    roi_model = build_roi_mobilenet_classifier(num_classes=len(TRAINED_CLASSES))
    roi_model.features.load_state_dict(backbone.features.state_dict())
    for p in roi_model.features[:4].parameters():
        p.requires_grad = False
    counts = np.bincount(tr_y, minlength=len(TRAINED_CLASSES)).astype(np.float32)
    cls_w = np.clip(np.sqrt(np.median(counts[counts > 0]) / np.maximum(counts, 1.0)), 0.55, 3.2)
    loss_fn = nn.CrossEntropyLoss(weight=torch.tensor(cls_w, dtype=torch.float32), label_smoothing=0.04)
    opt = torch.optim.AdamW([p for p in roi_model.parameters() if p.requires_grad], lr=5e-4, weight_decay=1e-3)
    epochs = 12
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    best_mf1, s2_state = -1.0, None
    ep_hist = []
    t_tr = time.perf_counter()
    for ep in range(1, epochs + 1):
        roi_model.train()
        perm = rng.permutation(len(tr_crops))
        losses = []
        for s in range(0, len(tr_crops), 32):
            idxs = perm[s : s + 32]
            opt.zero_grad()
            loss = loss_fn(roi_model(_to_t(tr_crops[idxs], True, rng)), torch.from_numpy(tr_y[idxs]))
            loss.backward()
            opt.step()
            losses.append(float(loss.item()))
        sched.step()
        roi_model.eval()
        vp_parts = []
        with torch.no_grad():
            for s in range(0, len(va_crops), 64):
                vp_parts.append(roi_model(_to_t(va_crops[s : s + 64], False, rng)).argmax(dim=1).numpy())
        vp = np.concatenate(vp_parts)
        mf1 = float(f1_score(va_y, vp, average="macro", zero_division=0))
        ep_hist.append({"epoch": ep, "train_loss": round(float(np.mean(losses)), 4), "val_macro_f1": round(mf1, 4)})
        if mf1 > best_mf1:
            best_mf1 = mf1
            s2_state = {k: v.clone() for k, v in roi_model.state_dict().items()}
        rss = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
        print(f"    [Stage 2 V6] ep {ep:02d}/{epochs} ({time.perf_counter()-t_tr:.1f}s, RSS={rss:.0f}MB): loss={np.mean(losses):.4f} val_mf1={mf1:.4f} (best={best_mf1:.4f})", flush=True)

    roi_model.load_state_dict(s2_state)
    roi_model.eval()
    vl_parts = []
    with torch.no_grad():
        for s in range(0, len(va_crops), 64):
            vl_parts.append(roi_model(_to_t(va_crops[s : s + 64], False, rng)))
    vl = torch.cat(vl_parts, dim=0)
    vy_t = torch.from_numpy(va_y)
    best_temp, best_nll = 1.0, float("inf")
    for temp in np.linspace(0.6, 2.5, 39):
        nll = float(F.cross_entropy(vl / float(temp), vy_t).item())
        if nll < best_nll:
            best_nll, best_temp = nll, float(temp)

    # Calibrate normal veto threshold on val normal crops (target: strong veto without losing defects)
    va_probs = torch.softmax(vl / best_temp, dim=1).numpy()
    best_veto, best_vscore = 0.60, -1e9
    for vt in np.linspace(0.45, 0.80, 15):
        vetoed = va_probs[:, 0] >= vt
        tn_r = float(np.mean(vetoed[va_y == 0])) if np.any(va_y == 0) else 0.0
        fn_r = float(np.mean(vetoed[va_y > 0])) if np.any(va_y > 0) else 0.0
        if fn_r <= 0.04:
            sc = tn_r - 2.0 * fn_r
            if sc > best_vscore:
                best_vscore = sc
                best_veto = float(vt)

    s2_meta = {
        "val_macro_f1": round(best_mf1, 4),
        "roi_temperature": round(best_temp, 3),
        "val_nll_after_temp": round(best_nll, 4),
        "val_normal_veto_threshold": round(best_veto, 3),
        "val_class_conf_threshold": 0.40,
        "train_crop_count": int(len(tr_crops)),
        "val_crop_count": int(len(va_crops)),
        "epoch_history": ep_hist,
    }
    torch.save({"roi_state_dict": s2_state, "stage2_meta": s2_meta}, s2_cache)
    del tr_crops, va_crops
    gc.collect()
    return s2_state, s2_meta


def main() -> int:
    t0 = time.perf_counter()
    settings = get_settings()
    manifest = json.loads((ROOT / "data/datasets/pcb_unified_manifest_v6.json").read_text(encoding="utf-8"))
    chal_mf = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))
    seal_mf = json.loads((ROOT / "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json").read_text(encoding="utf-8"))
    v6s_mf = json.loads((ROOT / "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json").read_text(encoding="utf-8"))
    hist_reg = json.loads((ROOT / "docs/validation/complete_history/image_history_register_v3.json").read_text(encoding="utf-8"))

    # Anti-leakage assertion before ANY training!
    forbidden = {r["sha256"] for r in chal_mf["records"]} | {r["sha256"] for r in seal_mf["records"]} | {r["sha256"] for r in v6s_mf["records"]}
    tr_v6_shas = {r["sha256"] for r in manifest.get("v6_hard_normal_records", [])} | {r["sha256"] for r in manifest.get("v6_defect_train_records", [])}
    assert len(tr_v6_shas & forbidden) == 0, "CRITICAL: Leakage detected between V6 train/val and locked/sealed challenges!"
    print(f"[Anti-Leakage OK] 0 overlap between V6 train/val ({len(tr_v6_shas)}) and locked CHAL/SEAL/V6SEAL ({len(forbidden)}).", flush=True)

    backbone, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
    s1_state, s1_meta = train_v6_stage1(manifest, backbone, ROOT / ".cache/pcb_defect_v6_stage1.pt")
    gc.collect()

    s2_state, s2_meta = _train_or_load_stage2(manifest, backbone, ROOT / ".cache/pcb_defect_v6_stage2.pt")
    gc.collect()

    # Save V6-A ablation candidate (New Stage 1 FPN + V5 Stage 2) strictly for comparison!
    v5_raw = torch.load(settings.models_dir / "pcb_defect_detector_v5.pt", map_location="cpu", weights_only=True)
    v5_meta = json.loads((settings.models_dir / "pcb_defect_detector_v5.json").read_text(encoding="utf-8"))
    v6a_path = ROOT / ".cache/ablation_v6a_newfpn_v5roi.pt"
    torch.save({"fpn_state_dict": s1_state, "roi_state_dict": v5_raw["roi_state_dict"]}, v6a_path)
    v6a_meta = {
        **v5_meta,
        "model_version": "pcb_defect_detector_v6a_ablation",
        "seg_temperature": s1_meta["seg_temperature"],
        "val_defect_prob_threshold": s1_meta["val_defect_prob_threshold"],
        "checkpoint_sha256": hashlib.sha256(v6a_path.read_bytes()).hexdigest(),
    }
    v6a_path.with_suffix(".json").write_text(json.dumps(v6a_meta, indent=2), encoding="utf-8")
    del v5_raw
    gc.collect()

    # Save V6 bundled checkpoint (V1/V2/V3/V4/V5 untouched!)
    v6_path = settings.models_dir / "pcb_defect_detector_v6.pt"
    torch.save({"fpn_state_dict": s1_state, "roi_state_dict": s2_state}, v6_path)
    v6_sha = hashlib.sha256(v6_path.read_bytes()).hexdigest()
    v6_meta = {
        "model_version": "pcb_defect_detector_v6",
        "trained_at": datetime.now(UTC).isoformat(),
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
        "checkpoint_sha256": v6_sha,
        "retrained_stage1_from_scratch": True,
        "dataset_manifest": "data/datasets/pcb_unified_manifest_v6.json",
    }
    v6_path.with_suffix(".json").write_text(json.dumps(v6_meta, indent=2), encoding="utf-8")
    print(f"[Saved V6] {v6_path.name} (sha={v6_sha[:12]}..., T_seg={s1_meta['seg_temperature']}, S1_thr={s1_meta['val_defect_prob_threshold']}, T_roi={s2_meta['roi_temperature']}, veto={s2_meta['val_normal_veto_threshold']}, S2_val_mf1={s2_meta['val_macro_f1']})", flush=True)

    # Load V3, V4, V5, V6 (plus V6-A for ablation comparison on locked tests)
    v3_det = SupervisedPCBDefectDetectorV2(settings.models_dir / "pcb_defect_detector_v3.pt")
    v4_det = SupervisedPCBDefectDetectorV2(settings.models_dir / "pcb_defect_detector_v4.pt")
    v5_det = SupervisedPCBDefectDetectorV2(settings.models_dir / "pcb_defect_detector_v5.pt")
    v6_det = SupervisedPCBDefectDetectorV2(v6_path)

    print("[Eval 1/4] Locked crop splits (V3 vs V4 vs V5 vs V6)...", flush=True)
    erng = np.random.default_rng(777)
    te_clean_x, te_clean_y = _collect_solder_visa_crops(manifest, "test", erng, 9999)
    te_pcbsp_x, te_pcbsp_y = _collect_pcbsp_crops(manifest, "test", erng, 150)
    te_visa_x, te_visa_y = _collect_visa_anom_crops(manifest, "test")
    te_quar_x, te_quar_y = _collect_solder_visa_crops(manifest, "test", erng, 9999, include_quarantined_only=True)

    v6_clean_p = _predict_probs(v6_det.roi_model, te_clean_x, v6_det.roi_temperature, erng)
    crop_comps: dict[str, dict[str, Any]] = {}
    for sp_name, (xx, yy) in (
        ("v3_clean_test", (te_clean_x, te_clean_y)),
        ("pcbsp_locked_test", (te_pcbsp_x, te_pcbsp_y)),
        ("visa_anomaly_locked_test", (te_visa_x, te_visa_y)),
        ("quarantined_synthetic_cutout_test", (te_quar_x, te_quar_y)),
    ):
        crop_comps[sp_name] = {
            "v3": _metrics_bundle(yy, _predict_probs(v3_det.roi_model, xx, v3_det.roi_temperature, erng), "V3"),
            "v4": _metrics_bundle(yy, _predict_probs(v4_det.roi_model, xx, v4_det.roi_temperature, erng), "V4"),
            "v5": _metrics_bundle(yy, _predict_probs(v5_det.roi_model, xx, v5_det.roi_temperature, erng), "V5"),
            "v6": _metrics_bundle(yy, v6_clean_p if sp_name == "v3_clean_test" else _predict_probs(v6_det.roi_model, xx, v6_det.roi_temperature, erng), "V6"),
        }
    del te_clean_x, te_pcbsp_x, te_visa_x, te_quar_x
    gc.collect()

    print("[Eval 2/4] Stage 1 Pixel Localisation (VisA PCB1-4 test, n=120: V2/V3/V4/V5 shared FPN vs V6 new FPN)...", flush=True)

    def _eval_visa_seg(det: SupervisedPCBDefectDetectorV2) -> dict[str, Any]:
        px_rows, y_img, s_img, lats = [], [], [], []
        for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
            ds = ROOT / "data/datasets" / vcat
            for lbl, sub in ((0, "normal"), (1, "anomaly")):
                for p in sorted((ds / "test" / sub).glob("*.*"))[:15]:
                    rgb = _load_rgb(p)
                    out = det.predict(rgb)
                    y_img.append(lbl)
                    s_img.append(out.image_defect_probability)
                    lats.append(out.inference_ms)
                    if lbl == 1:
                        gp = ds / "ground_truth" / "test" / f"{p.stem}.png"
                        if gp.is_file():
                            gm = (np.asarray(Image.open(gp).convert("L")) > 0).astype(np.uint8)
                            px_m = evaluate_pixel_metrics(gm, out.defect_prob_map_full, threshold=out.defect_prob_threshold)
                            px_rows.append(px_m.to_dict() if hasattr(px_m, "to_dict") else vars(px_m))
        bm = evaluate_predictions(np.array(y_img), np.array(s_img), threshold=det.defect_prob_threshold).to_dict()
        bm["mean_latency_ms"] = round(float(np.mean(lats)), 2)
        px_avg = {
            k: (round(float(np.mean([r[k] for r in px_rows if r.get(k) is not None])), 4) if any(r.get(k) is not None for r in px_rows) else None)
            for k in ("pixel_auroc", "pixel_ap", "pro_auc", "iou", "dice")
        }
        return {"full_image": bm, "pixel": px_avg, "mask_count": len(px_rows)}

    visa_seg_comp = {"v2_v3_v4_v5_shared_fpn": _eval_visa_seg(v3_det), "v6_new_fpn": _eval_visa_seg(v6_det)}

    # Stage 3 Risk-Controlled Triage vs Analytical Bayes (on V6 v3_clean_test!)
    cm = TriageCostMatrix(fn_cost=-100.0, fp_cost=-25.0, review_cost=-5.0, critical_fn_multiplier=1.5)
    te_bin = (te_clean_y > 0).astype(np.int64)
    te_crit = np.isin(te_clean_y, [1, 4, 8])
    te_pd = 1.0 - v6_clean_p[:, 0]
    te_cp = v6_clean_p[:, 1] + v6_clean_p[:, 4] + v6_clean_p[:, 8]
    bayes_a = bayes_optimal_triage_actions(te_pd, te_cp, cost_matrix=cm)
    fixed_a = np.where(te_pd >= 0.50, ACTION_AUTO_FAIL, ACTION_AUTO_PASS).astype(np.int64)
    band_a = np.where(te_pd >= 0.70, ACTION_AUTO_FAIL, np.where(te_pd <= 0.25, ACTION_AUTO_PASS, ACTION_ESCALATE_REVIEW)).astype(np.int64)
    triage_comp = {
        "fixed_0_50": evaluate_triage_policy(fixed_a, te_bin, te_crit, cm, "Fixed 0.50"),
        "band_0_25_0_70": evaluate_triage_policy(band_a, te_bin, te_crit, cm, "Band [0.25, 0.70]"),
        "bayes_cost_optimal": evaluate_triage_policy(bayes_a, te_bin, te_crit, cm, "Analytical Bayes cost-optimal"),
    }

    # Build HIST-01..07 records
    hist_recs = []
    for hr in hist_reg.get("records", []):
        hid = hr["image_id"]
        orig_rel = hr.get("assets", {}).get("original", "")
        if not orig_rel or not (ROOT / orig_rel).is_file():
            continue
        gt_cat, gt_bin, is_comp, note = HIST_GROUND_TRUTH.get(hid, ("physical_damage", 1, False, hr.get("title", "")))
        hist_recs.append({
            "hist_id": hid,
            "local_rel_path": orig_rel,
            "original_filename": hr.get("original_filename", f"{hid}.jpg"),
            "license": "Private user submission",
            "resolution": hr.get("resolution", ""),
            "sha256": hr.get("sha256", ""),
            "verified_category": gt_cat,
            "binary_is_defect": gt_bin,
            "is_composite_challenge": is_comp,
            "human_inspection_note": note,
        })

    print("[Eval 3/4] Full-image domains: HIST-01..07, CHAL-01..33, SEAL-01..20, and FRESH V6SEAL (V3, V4, V5, V6)...", flush=True)
    out_dir = ROOT / "docs/validation/v6_milestone"
    assets_dir = out_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    models = {"v3": v3_det, "v4": v4_det, "v5": v5_det, "v6": v6_det}

    hist_res = _eval_domain(hist_recs, "hist_id", models, assets_dir, "hist")
    chal_res = _eval_domain(chal_mf["records"], "challenge_id", models, assets_dir, "chal")
    seal_res = _eval_domain(seal_mf["records"], "sealed_id", models, assets_dir, "seal")
    v6seal_res = _eval_domain(v6s_mf["records"], "v6_seal_id", models, assets_dir, "v6s")

    # Quick V6-A ablation comparison on CHAL, SEAL, V6SEAL (no image re-saves)
    print("[Eval 4/4] Ablation V6-A (new FPN + V5 ROI) vs V6-B (new FPN + V6 ROI)...", flush=True)
    v6a_det = SupervisedPCBDefectDetectorV2(v6a_path)
    ablation: dict[str, Any] = {}
    for dname, recs, id_k in (
        ("chal", chal_mf["records"], "challenge_id"),
        ("seal", seal_mf["records"], "sealed_id"),
        ("v6seal", v6s_mf["records"], "v6_seal_id"),
    ):
        a_fp, a_tp, a_tn, a_fn, a_ex = 0, 0, 0, 0, 0
        for rec in recs:
            if rec.get("is_composite_challenge"):
                continue
            rgb = _load_rgb(ROOT / rec["local_rel_path"])
            mk = detect_markup_contamination(rgb)
            excl = build_markup_exclusion_mask(rgb, mk)
            po = v6a_det.predict(rgb, exclude_mask=excl)
            gt_b = int(rec["binary_is_defect"])
            if gt_b == 0:
                if po.anomaly_detected:
                    a_fp += 1
                else:
                    a_tn += 1
            elif po.anomaly_detected:
                a_tp += 1
                pk = po.regions[0].category_key if po.regions else po.primary_category_key
                if pk == rec["verified_category"]:
                    a_ex += 1
            else:
                a_fn += 1
        ablation[dname] = {"v6a_newfpn_v5roi": {"tp": a_tp, "tn": a_tn, "fp": a_fp, "fn": a_fn, "exact_hits": a_ex}}

    # Build FP/FN gallery metadata list for archive & PDF
    error_gallery = []
    for dname, lst in (("HIST", hist_res), ("CHAL", chal_res), ("SEAL", seal_res), ("V6SEAL", v6seal_res)):
        for r in lst:
            if r["v6_verdict"] in ("FALSE POSITIVE", "FALSE NEGATIVE", "MISCLASSIFIED"):
                error_gallery.append({"domain": dname, "id": r["id"], "gt": r["verified_category"], "v6_pred": r["v6"]["primary_category_key"], "v6_prob": r["v6"]["image_defect_probability"], "verdict": r["v6_verdict"], "assets": r["assets"]})

    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "total_time_s": round(time.perf_counter() - t0, 2),
        "rss_memory_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "v6_checkpoint_meta": v6_meta,
        "v6a_ablation_meta": v6a_meta,
        "ablation_summary": ablation,
        "crop_comparisons": crop_comps,
        "visa_stage1_seg_comparison": visa_seg_comp,
        "stage3_triage_comparison": triage_comp,
        "hist_summary": {k: _sum_domain(hist_res, k) for k in ("v3", "v4", "v5", "v6")},
        "chal_summary": {k: _sum_domain(chal_res, k) for k in ("v3", "v4", "v5", "v6")},
        "seal_summary": {k: _sum_domain(seal_res, k) for k in ("v3", "v4", "v5", "v6")},
        "v6seal_summary": {k: _sum_domain(v6seal_res, k) for k in ("v3", "v4", "v5", "v6")},
        "hist_records": hist_res,
        "chal_records": chal_res,
        "seal_records": seal_res,
        "v6seal_records": v6seal_res,
        "error_gallery": error_gallery,
    }
    out_j = out_dir / "v6_complete_evaluation_results.json"
    out_j.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("\n=== V6 STAGE 1 PIXEL LOCALISATION (VisA PCB1-4 test, n=120) ===")
    for k, v in visa_seg_comp.items():
        print(f"  {k:24s}: img_AUROC={v['full_image']['auroc']} FPR={v['full_image']['fpr']:.3f} R={v['full_image']['recall']:.3f} | pixel={v['pixel']}")
    print("\n=== LOCKED CROP SPLITS (V3 vs V4 vs V5 vs V6) ===")
    for sp, d in crop_comps.items():
        print(f"  {sp:35s}: V3={d['v3']['accuracy']:.4f}({d['v3']['macro_f1']:.3f}) | V4={d['v4']['accuracy']:.4f}({d['v4']['macro_f1']:.3f}) | V5={d['v5']['accuracy']:.4f}({d['v5']['macro_f1']:.3f}) | V6={d['v6']['accuracy']:.4f}({d['v6']['macro_f1']:.3f})")
    for label, s_key in (("HIST-01..07", "hist_summary"), ("CHAL-01..33", "chal_summary"), ("SEAL-01..20", "seal_summary"), ("FRESH V6SEAL", "v6seal_summary")):
        print(f"\n=== {label} ===")
        for k, v in report[s_key].items():
            bm = v["binary_metrics"]
            print(f"  {k.upper()}: AUROC={bm['auroc']} FPR={bm['fpr']:.3f} ({v['normal_pass']}/{v['normal_total']} norm) | R={bm['recall']:.3f} (TP={bm['tp']}, FN={bm['fn']}, FP={bm['fp']}) | exact={v['defect_exact_hits']}/{v['defect_total']} | ms={bm['mean_latency_ms']}")
    print(f"\nSaved: {out_j} (total={report['total_time_s']}s, RSS={report['rss_memory_mb']} MB)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
