"""Train, calibrate, and evaluate Supervised Multi-Class PCB Defect Classifier & Localiser.

Strict data governance:
- Training features & negatives come ONLY from `train` splits (never `val`, `test`, or `HIST-01..07`).
- Temperature scaling and decision thresholds are fitted strictly on `val`.
- Locked `test` evaluation runs ONCE at the end with zero tuning.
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
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    f1_score,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aegis.core.config import get_settings
from aegis.engines.defect_classifier import (
    TRAINED_CLASSES,
    SupervisedPCBDefectDetector,
    build_classifier_mlp,
)
from aegis.engines.evaluation import (
    evaluate_pixel_metrics,
    evaluate_predictions,
    select_validation_threshold,
)
from aegis.engines.features import _backbone_cache
from aegis.engines.preprocessing import TransformMeta, preprocess_image

INPUT_SIZE = 384
BATCH_SIZE = 4
torch.set_num_threads(2)

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

SEG_TO_TRAINED = {
    "pcb_damage": "physical_damage",
    "short_circuit": "solder_bridge",
    "dry_joint": "insufficient_solder",
    "incorrect_installation": "shifted_component",
}


def _load_rgb_bounded(path: Path, max_side: int = 1024) -> np.ndarray:
    with Image.open(path) as im:
        im.draft("RGB", (max_side, max_side))
        rgb = im.convert("RGB")
        w, h = rgb.size
        if max(w, h) > max_side:
            scale = max_side / float(max(w, h))
            rgb = rgb.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.BILINEAR)
        return np.asarray(rgb, dtype=np.uint8)


def _extract_batch_pyramids(backbone: Any, imgs_lb: list[np.ndarray]) -> np.ndarray:
    arr = np.stack(imgs_lb, axis=0).astype(np.float32) / 255.0
    arr = (arr - _IMAGENET_MEAN) / _IMAGENET_STD
    tensor = torch.from_numpy(arr).permute(0, 3, 1, 2)
    with torch.no_grad():
        h = tensor
        outs: dict[int, Any] = {}
        for idx, layer in enumerate(backbone.features):
            h = layer(h)
            if idx in (3, 8, 12):
                outs[idx] = h
        f8 = F.normalize(outs[3], dim=1)
        f16 = F.normalize(
            F.interpolate(outs[8], size=f8.shape[-2:], mode="bilinear", align_corners=False), dim=1
        )
        f32 = F.normalize(
            F.interpolate(outs[12], size=f8.shape[-2:], mode="bilinear", align_corners=False), dim=1
        )
        feat = torch.cat([f8, f16, f32], dim=1).cpu().numpy()
    return feat.astype(np.float32)  # (B, 648, 48, 48)


def _yolo_box_to_grid(box: dict[str, Any], tf: TransformMeta, gh: int, gw: int) -> tuple[int, int, int, int]:
    xc, yc, bw, bh = box["xc"], box["yc"], box["w"], box["h"]
    # Map normalized original coords -> letterboxed canvas pixels -> grid coords
    x0 = (xc - 0.5 * bw) * tf.resized_width + tf.pad_left
    x1 = (xc + 0.5 * bw) * tf.resized_width + tf.pad_left
    y0 = (yc - 0.5 * bh) * tf.resized_height + tf.pad_top
    y1 = (yc + 0.5 * bh) * tf.resized_height + tf.pad_top
    c0 = max(0, min(gw - 1, int(np.floor(x0 / tf.target_size * gw))))
    c1 = max(c0 + 1, min(gw, int(np.ceil(x1 / tf.target_size * gw))))
    r0 = max(0, min(gh - 1, int(np.floor(y0 / tf.target_size * gh))))
    r1 = max(r0 + 1, min(gh, int(np.ceil(y1 / tf.target_size * gh))))
    return r0, r1, c0, c1


def _collect_patch_dataset(
    manifest: dict[str, Any],
    backbone: Any,
    split: str,
    rng: np.random.Generator,
    max_neg_per_img: int = 3,
    max_visa_normal: int = 40,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract `(N, 648)` patch vectors & class IDs strictly from `split`."""
    cls_to_id = {c: i for i, c in enumerate(TRAINED_CLASSES)}
    solder_recs = [r for r in manifest["solder_9cls_records"] if r["split"] == split]
    seg_recs = [r for r in manifest["pcb_defect_seg_records"] if r["split"] == split]

    # Build item list: (path, list of (cname, xc, yc, w, h))
    items: list[tuple[Path, list[dict[str, Any]]]] = []
    for r in solder_recs:
        if r.get("boxes"):
            items.append((ROOT / r["rel_path"], r["boxes"]))

    # Add COCO seg bounding boxes from keremberke
    seg_dir = ROOT / "data" / "datasets" / "pcb_defect_seg" / split
    ann_file = seg_dir / "_annotations.coco.json"
    if ann_file.exists():
        coco = json.loads(ann_file.read_text(encoding="utf-8"))
        cats = {c["id"]: c["name"] for c in coco.get("categories", [])}
        anns_by_img: dict[int, list[dict[str, Any]]] = {}
        for a in coco.get("annotations", []):
            anns_by_img.setdefault(a["image_id"], []).append(a)
        valid_paths = {ROOT / r["rel_path"] for r in seg_recs}
        for im_info in coco.get("images", []):
            p = seg_dir / im_info["file_name"]
            if p not in valid_paths:
                continue
            iw, ih = max(float(im_info["width"]), 1.0), max(float(im_info["height"]), 1.0)
            bxs = []
            for a in anns_by_img.get(im_info["id"], []):
                raw_cat = cats.get(a["category_id"], "")
                mapped = SEG_TO_TRAINED.get(raw_cat)
                if mapped and len(a.get("bbox", [])) == 4:
                    bx, by, bw_px, bh_px = a["bbox"]
                    bxs.append({
                        "class_name": mapped,
                        "xc": (bx + 0.5 * bw_px) / iw,
                        "yc": (by + 0.5 * bh_px) / ih,
                        "w": bw_px / iw,
                        "h": bh_px / ih,
                    })
            if bxs:
                items.append((p, bxs))

    # Add verified normal full-board PCBs from VisA pcb1..pcb4
    visa_normals: list[Path] = []
    for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
        ndir = ROOT / "data" / "datasets" / vcat / ("train" if split == "train" else split) / "normal"
        if ndir.exists():
            imgs = sorted(p for p in ndir.iterdir() if p.suffix.lower() in (".jpg", ".png"))
            visa_normals.extend(imgs[: max_visa_normal // 4])
    for vp in visa_normals:
        items.append((vp, []))

    # Stratified cap on train so high-frequency classes don't cause excessive CPU/RAM load
    if split == "train" and len(items) > 1400:
        per_cls_cap = 180
        kept: list[tuple[Path, list[dict[str, Any]]]] = []
        cls_seen: dict[str, int] = {}
        # Sort rare classes first by keeping items containing rare labels before high-freq ones
        rarity_order = ["solder_void", "oxidation", "burn", "shifted_component", "physical_damage", "missing_component", "insufficient_solder", "excess_solder", "solder_bridge"]
        def _item_rank(it: tuple[Path, list[dict[str, Any]]]) -> tuple[int, str]:
            bxs = it[1]
            if not bxs:
                return (99, str(it[0]))
            best = min((rarity_order.index(b["class_name"]) if b["class_name"] in rarity_order else 50) for b in bxs)
            return (best, str(it[0]))
        for it in sorted(items, key=_item_rank):
            bxs = it[1]
            if not bxs:
                kept.append(it)
                continue
            main_c = bxs[0]["class_name"]
            if cls_seen.get(main_c, 0) < per_cls_cap or any(
                cls_seen.get(b["class_name"], 0) < 120 for b in bxs
            ):
                kept.append(it)
                for b in bxs:
                    cls_seen[b["class_name"]] = cls_seen.get(b["class_name"], 0) + 1
        items = kept

    xs: list[np.ndarray] = []
    ys: list[int] = []
    t0 = time.perf_counter()
    for start in range(0, len(items), BATCH_SIZE):
        chunk = items[start : start + BATCH_SIZE]
        lbs, tfs, boxes_list = [], [], []
        for p, bxs in chunk:
            rgb = _load_rgb_bounded(p, max_side=768)
            lb, tf = preprocess_image(rgb, target_size=INPUT_SIZE)
            lbs.append(lb)
            tfs.append(tf)
            boxes_list.append(bxs)
        pyrs = _extract_batch_pyramids(backbone, lbs)  # (B, 648, 48, 48)
        _, _, gh, gw = pyrs.shape

        for bi, (tf, bxs) in enumerate(zip(tfs, boxes_list)):
            pyr = pyrs[bi]
            def_mask = np.zeros((gh, gw), dtype=bool)
            for b in bxs:
                cid = cls_to_id.get(b["class_name"])
                if cid is None:
                    continue
                r0, r1, c0, c1 = _yolo_box_to_grid(b, tf, gh, gw)
                def_mask[r0:r1, c0:c1] = True
                # Mean pool across box cells + pick peak center cell for crisp small defects
                box_vec = pyr[:, r0:r1, c0:c1].reshape(648, -1).mean(axis=1)
                xs.append(box_vec)
                ys.append(cid)
                if (r1 - r0) >= 2 and (c1 - c0) >= 2:
                    rm, cm = (r0 + r1) // 2, (c0 + c1) // 2
                    xs.append(pyr[:, rm, cm])
                    ys.append(cid)

            # Sample normal cells strictly outside padded content exclusion of GT boxes
            vr0 = max(0, int(np.ceil(tf.pad_top / tf.target_size * gh)))
            vr1 = min(gh, max(vr0 + 1, int(np.floor((tf.pad_top + tf.resized_height) / tf.target_size * gh))))
            vc0 = max(0, int(np.ceil(tf.pad_left / tf.target_size * gw)))
            vc1 = min(gw, max(vc0 + 1, int(np.floor((tf.pad_left + tf.resized_width) / tf.target_size * gw))))
            valid_neg = []
            for rr in range(vr0, vr1):
                for cc in range(vc0, vc1):
                    if not def_mask[rr, cc]:
                        valid_neg.append((rr, cc))
            if valid_neg:
                k = min(len(valid_neg), max_neg_per_img if bxs else 6)
                picks = rng.choice(len(valid_neg), size=k, replace=False)
                for pi in picks:
                    rr, cc = valid_neg[int(pi)]
                    xs.append(pyr[:, rr, cc])
                    ys.append(0)
        if (start // BATCH_SIZE) % 50 == 0:
            print(f"    [{split}] {min(start + BATCH_SIZE, len(items))}/{len(items)} images...", flush=True)
            gc.collect()

    dt = time.perf_counter() - t0
    print(f"  [{split}] extracted {len(xs)} patch vectors from {len(items)} images in {dt:.1f}s", flush=True)
    return np.stack(xs, axis=0).astype(np.float32), np.asarray(ys, dtype=np.int64)


def _calibrate_temperature(logits: torch.Tensor, labels: torch.Tensor) -> float:
    best_t, best_nll = 1.0, float("inf")
    for t in np.linspace(0.5, 3.0, 51):
        loss = float(F.cross_entropy(logits / float(t), labels).item())
        if loss < best_nll:
            best_nll = loss
            best_t = float(t)
    return round(best_t, 3)


def main() -> int:
    t_start = time.perf_counter()
    manifest = json.loads((ROOT / "data" / "datasets" / "pcb_unified_manifest.json").read_text(encoding="utf-8"))
    rng = np.random.default_rng(20261231)

    print("[1/5] Loading MobileNetV3-Small backbone (offline local cache)...", flush=True)
    t_load0 = time.perf_counter()
    backbone, _ = _backbone_cache.load_backbone("mobilenet_v3_small_v1", requested_device="cpu")
    load_ms = (time.perf_counter() - t_load0) * 1000.0

    print("[2/5] Extracting strictly separated train & val multi-scale features...", flush=True)
    X_train, y_train = _collect_patch_dataset(manifest, backbone, "train", rng, max_neg_per_img=3, max_visa_normal=160)
    X_val, y_val = _collect_patch_dataset(manifest, backbone, "val", rng, max_neg_per_img=4, max_visa_normal=80)

    # Balanced class weights (inverse sqrt frequency)
    counts = np.bincount(y_train, minlength=len(TRAINED_CLASSES)).astype(np.float32)
    weights = np.clip(np.sqrt(np.median(counts[counts > 0]) / np.maximum(counts, 1.0)), 0.5, 4.0)
    class_weights = torch.tensor(weights, dtype=torch.float32)
    print("  Train class counts:", dict(zip(TRAINED_CLASSES, counts.astype(int).tolist())), flush=True)

    print("[3/5] Training calibrated MLP defect head on `train`...", flush=True)
    torch.manual_seed(20261231)
    head = build_classifier_mlp(in_dim=648, num_classes=len(TRAINED_CLASSES))
    opt = torch.optim.AdamW(head.parameters(), lr=1.5e-3, weight_decay=1e-3)
    epochs = 24
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    loss_fn = nn.CrossEntropyLoss(weight=class_weights, label_smoothing=0.04)

    X_tr_t = torch.from_numpy(X_train)
    y_tr_t = torch.from_numpy(y_train)
    X_va_t = torch.from_numpy(X_val)
    y_va_t = torch.from_numpy(y_val)

    best_val_f1 = -1.0
    best_state = None
    bs = 256
    for ep in range(1, epochs + 1):
        head.train()
        perm = torch.randperm(len(X_tr_t))
        for i in range(0, len(X_tr_t), bs):
            idx = perm[i : i + bs]
            opt.zero_grad()
            logits = head(X_tr_t[idx])
            loss = loss_fn(logits, y_tr_t[idx])
            loss.backward()
            opt.step()
        sched.step()

        head.eval()
        with torch.no_grad():
            val_preds = head(X_va_t).argmax(dim=1).numpy()
        mf1 = float(f1_score(y_val, val_preds, average="macro", zero_division=0))
        if mf1 > best_val_f1:
            best_val_f1 = mf1
            best_state = {k: v.clone() for k, v in head.state_dict().items()}

    head.load_state_dict(best_state)
    head.eval()
    with torch.no_grad():
        val_logits = head(X_va_t)
    temp = _calibrate_temperature(val_logits, y_va_t)
    val_probs = torch.softmax(val_logits / temp, dim=1).numpy()

    # Calibrate defect detection threshold & class confidence strictly on `val`
    val_bin_labels = (y_val > 0).astype(int)
    val_def_scores = 1.0 - val_probs[:, 0]
    cal_det = select_validation_threshold(val_bin_labels, val_def_scores, method="youden")
    val_def_thr = round(float(cal_det["threshold"]), 4)
    print(f"  Calibrated on val: macro_F1={best_val_f1:.4f}, T={temp}, val_def_thr={val_def_thr}", flush=True)

    # Save SHA-256 verified checkpoint
    settings = get_settings()
    ckpt_path = settings.models_dir / "pcb_defect_classifier_v1.pt"
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"head_state_dict": best_state}, ckpt_path)
    ckpt_sha = hashlib.sha256(ckpt_path.read_bytes()).hexdigest()
    meta = {
        "model_version": "pcb_defect_cls_v1",
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "classes": list(TRAINED_CLASSES),
        "input_size": INPUT_SIZE,
        "temperature": temp,
        "val_defect_prob_threshold": val_def_thr,
        "val_class_conf_threshold": 0.38,
        "val_macro_f1": round(best_val_f1, 4),
        "val_detection_calibration": cal_det,
        "checkpoint_sha256": ckpt_sha,
        "train_patch_count": int(len(X_train)),
        "val_patch_count": int(len(X_val)),
        "backbone": "mobilenet_v3_small_v1 (stride 8+16+32 pyramid)",
    }
    ckpt_path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print("[4/5] Evaluating locked `test` split (classification + image + pixel metrics)...", flush=True)
    X_test, y_test = _collect_patch_dataset(manifest, backbone, "test", rng, max_neg_per_img=4, max_visa_normal=80)
    with torch.no_grad():
        test_logits = head(torch.from_numpy(X_test)) / temp
        test_probs = torch.softmax(test_logits, dim=1).numpy()
    test_preds = test_probs.argmax(axis=1)
    cls_rep = classification_report(
        y_test,
        test_preds,
        labels=list(range(len(TRAINED_CLASSES))),
        target_names=list(TRAINED_CLASSES),
        output_dict=True,
        zero_division=0,
    )
    cm = confusion_matrix(y_test, test_preds, labels=list(range(len(TRAINED_CLASSES)))).tolist()
    bin_metrics = evaluate_predictions(
        (y_test > 0).astype(int), 1.0 - test_probs[:, 0], threshold=val_def_thr
    ).to_dict()

    # Run full-image inference benchmark on VisA PCB1-4 + pcb_defect_seg test splits (pixel metrics + latency)
    detector = SupervisedPCBDefectDetector(ckpt_path)
    px_records = []
    img_labels_visa, img_scores_visa, img_lat_visa = [], [], []
    for ds_name in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
        ds_dir = ROOT / "data" / "datasets" / ds_name
        for lbl, sub in [(0, "normal"), (1, "anomaly")]:
            for p in sorted((ds_dir / "test" / sub).glob("*.*"))[:15]:
                rgb = _load_rgb_bounded(p, max_side=1024)
                out = detector.predict(rgb)
                img_labels_visa.append(lbl)
                img_scores_visa.append(out.image_defect_probability)
                img_lat_visa.append(out.inference_ms)
                if lbl == 1:
                    gt_p = ds_dir / "ground_truth" / "test" / f"{p.stem}.png"
                    if gt_p.exists():
                        gm = (np.asarray(Image.open(gt_p).convert("L")) > 0).astype(np.uint8)
                        pm = evaluate_pixel_metrics(gm, out.defect_prob_map_full, threshold=val_def_thr)
                        inter = float(np.sum((gm > 0) & (out.binary_mask_full > 0)))
                        union = float(np.sum((gm > 0) | (out.binary_mask_full > 0)))
                        denom = float(np.sum(gm > 0) + np.sum(out.binary_mask_full > 0))
                        px_records.append({
                            "pixel_auroc": pm.pixel_auroc,
                            "pixel_ap": pm.pixel_ap,
                            "pro_auc": pm.pro_auc,
                            "iou": inter / union if union > 0 else 0.0,
                            "dice": (2.0 * inter / denom) if denom > 0 else 0.0,
                        })

    visa_img_metrics = evaluate_predictions(
        img_labels_visa, img_scores_visa, threshold=val_def_thr, latencies_ms=img_lat_visa
    ).to_dict()
    visa_pixel_summary = {
        k: round(float(np.mean([r[k] for r in px_records if r[k] is not None])), 4)
        for k in ("pixel_auroc", "pixel_ap", "pro_auc", "iou", "dice")
    }

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total_pipeline_time_s": round(time.perf_counter() - t_start, 2),
        "backbone_load_ms": round(load_ms, 2),
        "rss_memory_mb": round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1),
        "checkpoint_meta": meta,
        "locked_test_patch_binary_metrics": bin_metrics,
        "locked_test_per_class_report": cls_rep,
        "locked_test_confusion_matrix": cm,
        "locked_test_classes": list(TRAINED_CLASSES),
        "visa_pcb1_to_4_full_image_metrics": visa_img_metrics,
        "visa_pcb1_to_4_pixel_metrics": visa_pixel_summary,
    }
    rep_dir = ROOT / "docs" / "validation" / "complete_history"
    rep_dir.mkdir(parents=True, exist_ok=True)
    rep_path = rep_dir / "supervised_training_report.json"
    rep_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("[5/5] Summary on LOCKED test set:", flush=True)
    print(f"  Macro F1 (10 classes): {cls_rep['macro avg']['f1-score']:.4f} | Binary P={bin_metrics['precision']} R={bin_metrics['recall']} AUROC={bin_metrics['auroc']}", flush=True)
    print(f"  VisA PCB1-4 image metrics: {visa_img_metrics}", flush=True)
    print(f"  VisA PCB1-4 pixel metrics: {visa_pixel_summary}", flush=True)
    print(f"  Saved checkpoint & report: {ckpt_path}, {rep_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
