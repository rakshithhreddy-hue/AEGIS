"""Industrial Inspection Reliability Overhaul — Dataset Manifest & Before/After Evaluation."""

from __future__ import annotations

import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aegis.core.config import get_settings
from aegis.db.models import ReferenceModelRecord
from aegis.db.session import get_session_factory, init_db
from aegis.engines.anomaly import BaseAnomalyDetector
from aegis.engines.evaluation import (
    evaluate_predictions,
    evaluate_pixel_metrics,
    select_validation_threshold,
)
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image, ingest_image
from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image
from aegis.engines.reliability import (
    assess_domain_shift,
    build_inspection_justification,
    build_markup_exclusion_mask,
    compute_burn_saliency_mask,
    detect_markup_contamination,
)
from aegis.engines.spatial import generate_spatial_evidence, render_marked_inspection_image
from aegis.services.models import activate_model, train_reference_model

OUT_DIR = ROOT / "docs" / "validation" / "industrial_overhaul"
OUT_DIR.mkdir(parents=True, exist_ok=True)
(OUT_DIR / "five_image_after").mkdir(parents=True, exist_ok=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8)


def _list_imgs(folder: Path) -> list[Path]:
    exts = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
    if not folder.exists():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts)


def build_verified_dataset_manifest() -> dict[str, Any]:
    ds_root = ROOT / "data" / "datasets"
    entries = []
    for ds_name, license_str, gt_type in [
        ("visa_pcb1", "CC BY 4.0 (VisA 2022)", "verified_image_and_pixel_mask"),
        ("visa_pcb2", "CC BY 4.0 (VisA 2022)", "verified_image_and_pixel_mask"),
        ("visa_candle", "CC BY 4.0 (VisA 2022, OOD non-PCB control)", "verified_image_and_pixel_mask"),
    ]:
        base = ds_root / ds_name
        splits: dict[str, Any] = {}
        for sp in ("train", "val", "test"):
            norm = _list_imgs(base / sp / "normal")
            anom = _list_imgs(base / sp / "anomaly")
            gt = _list_imgs(base / "ground_truth" / sp)
            splits[sp] = {
                "normal_count": len(norm),
                "anomaly_count": len(anom),
                "pixel_mask_count": len(gt),
            }
        entries.append(
            {
                "dataset_id": ds_name,
                "source": "VisA_20220922.tar",
                "license": license_str,
                "ground_truth_status": gt_type,
                "splits": splits,
            }
        )

    five_dir = ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals"
    five_entries = []
    for p in _list_imgs(five_dir):
        with Image.open(p) as im:
            w, h = im.size
        five_entries.append(
            {
                "filename": p.name,
                "sha256": _sha256(p),
                "dimensions": f"{w}x{h}",
                "ground_truth_status": "UNKNOWN (visual assessment only; no physical/IPC/X-ray record)",
            }
        )

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "datasets": entries,
        "external_five_images": five_entries,
    }
    (OUT_DIR / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def run_dataset_benchmark(
    ds_name: str,
    extractor_name: str,
    image_size: int,
    grid_size: int,
) -> dict[str, Any]:
    ds_dir = ROOT / "data" / "datasets" / ds_name
    train_files = [(p.name, p.read_bytes()) for p in _list_imgs(ds_dir / "train" / "normal")]
    init_db()
    settings = get_settings()
    db = get_session_factory()()
    model_rec = None
    try:
        model_rec = train_reference_model(
            db,
            settings,
            name=f"eval_{ds_name}_{extractor_name}_{image_size}",
            description=f"Overhaul eval on {ds_name}",
            algorithm="patchcore_lite",
            feature_extractor_name=extractor_name,
            image_size=image_size,
            grid_size=grid_size,
            files=train_files,
            detector_config={"max_memory_patches": 4096 if image_size >= 512 else 2048},
        )
        detector = BaseAnomalyDetector.load(settings.data_dir / model_rec.artifact_path)
        extractor = get_feature_extractor(extractor_name, grid_size=grid_size)

        def _score_split(split: str, thr: float | None = None) -> dict[str, Any]:
            labels: list[int] = []
            scores: list[float] = []
            latencies: list[float] = []
            gt_masks: list[np.ndarray] = []
            pred_maps: list[np.ndarray] = []
            bin_masks: list[np.ndarray] = []
            verdicts: list[str] = []
            ood_flags: list[bool] = []
            sanity_flags: list[bool] = []
            area_errs: list[float] = []

            for label, sub in [(0, "normal"), (1, "anomaly")]:
                for p in _list_imgs(ds_dir / split / sub):
                    t0 = time.perf_counter()
                    rgb = _load_rgb(p)
                    lb, tf = preprocess_image(rgb, target_size=image_size)
                    feat = extractor.extract(lb)
                    use_t = thr if thr is not None else float(model_rec.threshold)
                    pred = detector.predict(feat, threshold_override=use_t)
                    full_map = inverse_map_score_map(pred.patch_score_map, tf)
                    lat = (time.perf_counter() - t0) * 1000.0

                    labels.append(label)
                    scores.append(float(pred.image_score))
                    latencies.append(lat)

                    if thr is not None:
                        sp = generate_spatial_evidence(rgb, full_map, use_t)
                        ood = assess_domain_shift(pred.patch_score_map, tf, use_t, sp)
                        mk = detect_markup_contamination(rgb)
                        borderline = (0.85 * use_t) <= pred.image_score <= (1.15 * use_t)
                        just = build_inspection_justification(
                            original_rgb=rgb,
                            regions=sp.regions,
                            anomaly_detected=pred.anomaly_detected,
                            image_score=pred.image_score,
                            threshold=use_t,
                            score_is_calibrated=True,
                            quality_passed=True,
                            quality_warnings=[],
                            ood=ood,
                            markup=mk,
                            spatial=sp,
                            borderline=borderline,
                        )
                        verdicts.append(just["verdict"])
                        ood_flags.append(ood.ood_detected)
                        sanity_flags.append(sp.mask_sanity_warning)

                        if label == 1:
                            gt_path = ds_dir / "ground_truth" / split / f"{p.stem}.png"
                            if not gt_path.exists():
                                gt_path = ds_dir / "ground_truth" / split / p.name
                            if gt_path.exists():
                                gm = np.array(Image.open(gt_path).convert("L")) > 0
                                gt_masks.append(gm.astype(np.uint8))
                                pred_maps.append(full_map)
                                pm = (sp.mask_gray > 0).astype(np.uint8)
                                bin_masks.append(pm)
                                area_errs.append(abs(float(np.mean(pm)) - float(np.mean(gm))) * 100.0)

            res: dict[str, Any] = {"labels": labels, "scores": scores, "latencies": latencies}
            if thr is not None:
                m = evaluate_predictions(labels, scores, thr, latencies)
                px_list = []
                for gm, sm in zip(gt_masks, pred_maps):
                    pm_res = evaluate_pixel_metrics(gm, sm, threshold=thr)
                    px_list.append(pm_res.to_dict())
                px = {}
                if px_list:
                    for key in ("pixel_auroc", "pixel_ap", "pro_auc", "pixel_iou", "pixel_dice", "pixel_precision", "pixel_recall", "pixel_f1"):
                        vals = [d[key] for d in px_list if d.get(key) is not None]
                        px[f"mean_{key}"] = round(float(np.mean(vals)), 4) if vals else None
                    px["evaluated_anomaly_images"] = len(px_list)
                ious = []
                dices = []
                for gm, pm in zip(gt_masks, bin_masks):
                    inter = float(np.sum((gm > 0) & (pm > 0)))
                    union = float(np.sum((gm > 0) | (pm > 0)))
                    ious.append(inter / union if union > 0 else 0.0)
                    denom = float(np.sum(gm > 0) + np.sum(pm > 0))
                    dices.append((2.0 * inter / denom) if denom > 0 else 0.0)
                res["metrics"] = m.to_dict()
                res["pixel_metrics"] = px
                res["mask_iou_mean"] = round(float(np.mean(ious)), 4) if ious else None
                res["mask_dice_mean"] = round(float(np.mean(dices)), 4) if dices else None
                res["mean_area_error_pct_pts"] = round(float(np.mean(area_errs)), 4) if area_errs else None
                res["verdict_counts"] = {v: verdicts.count(v) for v in set(verdicts)}
                res["ood_flagged_count"] = sum(ood_flags)
                res["mask_sanity_flagged_count"] = sum(sanity_flags)
            return res

        val_raw = _score_split("val", thr=None)
        cal = select_validation_threshold(val_raw["labels"], val_raw["scores"], method="youden")
        val_thr = float(cal["threshold"])
        test_eval = _score_split("test", thr=val_thr)

        # OOD negative control: visa_candle (first 20 test images)
        candle_dir = ROOT / "data" / "datasets" / "visa_candle" / "test"
        ood_total = 0
        ood_caught = 0
        for sub in ("normal", "anomaly"):
            for p in _list_imgs(candle_dir / sub)[:10]:
                rgb = _load_rgb(p)
                lb, tf = preprocess_image(rgb, target_size=image_size)
                feat = extractor.extract(lb)
                pred = detector.predict(feat, threshold_override=val_thr)
                full_map = inverse_map_score_map(pred.patch_score_map, tf)
                sp = generate_spatial_evidence(rgb, full_map, val_thr)
                ood = assess_domain_shift(pred.patch_score_map, tf, val_thr, sp)
                ood_total += 1
                if ood.ood_detected:
                    ood_caught += 1

        # Markup contamination stress test (10 normal test images with synthetic yellow arrow)
        markup_total = 0
        markup_caught = 0
        for p in _list_imgs(ds_dir / "test" / "normal")[:10]:
            rgb = _load_rgb(p)
            h, w = rgb.shape[:2]
            marked = rgb.copy()
            cv2.arrowedLine(marked, (w - 40, h // 2), (w // 2, h // 2), (255, 235, 0), 10, tipLength=0.3)
            mk = detect_markup_contamination(marked)
            markup_total += 1
            if mk.markup_detected:
                markup_caught += 1

        return {
            "dataset": ds_name,
            "extractor": extractor_name,
            "image_size": image_size,
            "grid_size": grid_size,
            "train_normal_count": len(train_files),
            "val_calibration": cal,
            "test_image_metrics": test_eval["metrics"],
            "test_pixel_metrics": test_eval["pixel_metrics"],
            "test_mask_iou_mean": test_eval["mask_iou_mean"],
            "test_mask_dice_mean": test_eval["mask_dice_mean"],
            "test_mean_area_error_pct_pts": test_eval["mean_area_error_pct_pts"],
            "test_verdict_counts": test_eval["verdict_counts"],
            "test_ood_flagged_count": test_eval["ood_flagged_count"],
            "test_mask_sanity_flagged_count": test_eval["mask_sanity_flagged_count"],
            "ood_control_visa_candle": {"tested": ood_total, "caught_as_ood": ood_caught},
            "markup_stress_test": {"tested": markup_total, "caught_as_markup": markup_caught},
        }
    finally:
        if model_rec is not None:
            art = settings.data_dir / model_rec.artifact_path if model_rec.artifact_path else None
            db.delete(model_rec)
            db.commit()
            if art is not None and art.exists():
                art.unlink()
        db.close()


def run_five_image_before_vs_after() -> list[dict[str, Any]]:
    clean_db = ROOT / ".cache" / "phase54_cleanroom" / "checkout" / "data" / "db" / "aegis.db"
    engine = create_engine(f"sqlite:///{clean_db}")
    Session = sessionmaker(bind=engine)
    db = Session()
    model_rec = db.query(ReferenceModelRecord).filter(ReferenceModelRecord.name == "p55_pcb2_texture_ref").first()
    art_path = ROOT / ".cache" / "phase54_cleanroom" / "checkout" / "data" / model_rec.artifact_path
    detector = BaseAnomalyDetector.load(art_path)
    cfg = json.loads(model_rec.config_json or "{}")
    grid_size = int(cfg.get("grid_size", detector.grid_size))
    extractor = get_feature_extractor(model_rec.feature_extractor, grid_size=grid_size)
    thr = float(model_rec.threshold)
    settings = get_settings()

    orig_dir = ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals"
    before_dir = ROOT / "docs" / "validation" / "five_image_independent_validation" / "aegis_results"
    after_dir = OUT_DIR / "five_image_after"

    comparisons = []
    for idx, p in enumerate(sorted(orig_dir.glob("img*.jpg")), start=1):
        before_json = json.loads((before_dir / f"img{idx}_aegis.json").read_text(encoding="utf-8"))["result"]
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        ing = ingest_image(raw, p.name, settings)
        lb, tf = preprocess_image(ing.rgb_array, target_size=model_rec.image_size)
        feat = extractor.extract(lb)
        pred = detector.predict(feat, threshold_override=thr)
        full_map = inverse_map_score_map(pred.patch_score_map, tf)
        mk = detect_markup_contamination(ing.rgb_array)
        mk_excl = build_markup_exclusion_mask(ing.rgb_array, mk)
        burn_sal = compute_burn_saliency_mask(ing.rgb_array)
        sp = generate_spatial_evidence(
            ing.rgb_array,
            full_map,
            thr,
            exclude_mask=mk_excl,
            physical_burn_mask=burn_sal,
        )
        ood = assess_domain_shift(pred.patch_score_map, tf, thr, sp)
        borderline = (0.85 * thr) <= pred.image_score <= (1.15 * thr)
        just = build_inspection_justification(
            original_rgb=ing.rgb_array,
            regions=sp.regions,
            anomaly_detected=pred.anomaly_detected,
            image_score=pred.image_score,
            threshold=thr,
            score_is_calibrated=False,
            quality_passed=True,
            quality_warnings=[],
            ood=ood,
            markup=mk,
            spatial=sp,
            borderline=borderline,
        )
        marked_rgb = render_marked_inspection_image(
            original_rgb=ing.rgb_array,
            labels=sp.region_masks_labels,
            regions=sp.regions,
            region_label_ids=sp.region_label_ids,
            region_assessments=just["region_assessments"],
            excluded_markup_regions=mk.markup_regions,
        )

        # Save after visuals
        Image.fromarray(marked_rgb).save(after_dir / f"img{idx}_marked.png")
        Image.fromarray(sp.heatmap_rgb).save(after_dir / f"img{idx}_heatmap.png")
        Image.fromarray(sp.mask_gray).save(after_dir / f"img{idx}_mask.png")
        Image.fromarray(sp.overlay_rgb).save(after_dir / f"img{idx}_overlay.png")

        row = {
            "image_index": idx,
            "filename": p.name,
            "sha256": sha,
            "dimensions": f"{ing.width}x{ing.height}",
            "before": {
                "reliability_state": before_json["reliability_state"],
                "anomaly_score": before_json["anomaly_score"],
                "threshold": before_json["threshold_used"],
                "regions": before_json["region_count"],
                "affected_area_pct": round(before_json["anomalous_area_ratio"] * 100.0, 2),
            },
            "after": {
                "verdict": just["verdict"],
                "anomaly_score": round(pred.image_score, 4),
                "threshold": round(thr, 4),
                "regions": len(sp.regions),
                "affected_area_pct": round(sp.affected_area_pct, 2),
                "area_reliable": sp.area_reliable,
                "mask_sanity_warning": sp.mask_sanity_warning,
                "ood_detected": ood.ood_detected,
                "markup_detected": mk.markup_detected,
                "overall_defect_category": just["overall_defect_category"],
                "justification": just,
            },
        }
        (after_dir / f"img{idx}_after.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
        comparisons.append(row)
    db.close()
    return comparisons


def main() -> int:
    print("[1/4] Building verified dataset manifest...", flush=True)
    manifest = build_verified_dataset_manifest()
    print("  Saved dataset_manifest.json", flush=True)

    print("[2/4] Evaluating VisA PCB1 (mobilenet_v3_small_v1, 512px, grid=32)...", flush=True)
    pcb1_res = run_dataset_benchmark("visa_pcb1", "mobilenet_v3_small_v1", 512, 32)
    print(f"  PCB1 test metrics: {pcb1_res['test_image_metrics']}", flush=True)

    print("[3/4] Evaluating VisA PCB2 (multiscale_texture_v1, 256px, grid=16)...", flush=True)
    pcb2_res = run_dataset_benchmark("visa_pcb2", "multiscale_texture_v1", 256, 16)
    print(f"  PCB2 test metrics: {pcb2_res['test_image_metrics']}", flush=True)

    print("[4/4] Running Five-Image Before vs After comparison...", flush=True)
    five_res = run_five_image_before_vs_after()
    for r in five_res:
        print(
            f"  Img{r['image_index']}: BEFORE={r['before']['reliability_state']} ({r['before']['affected_area_pct']}%) "
            f"-> AFTER={r['after']['verdict']} ({r['after']['affected_area_pct']}%, ood={r['after']['ood_detected']}, markup={r['after']['markup_detected']})",
            flush=True,
        )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pcb1_benchmark": pcb1_res,
        "pcb2_benchmark": pcb2_res,
        "five_image_comparison": five_res,
    }
    (OUT_DIR / "overhaul_evaluation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("Done! Saved overhaul_evaluation_summary.json", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
