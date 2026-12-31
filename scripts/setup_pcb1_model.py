"""Extract VisA PCB1, train the Phase 80 winning model, calibrate on val, and activate it.

Strict data governance:
- Fits strictly on `train/normal` (`n=40`).
- Selects threshold strictly on `val` (`n=20 normal + 20 anomaly`) using `youden`.
- Leaves `test` split untouched.
- Stores real dataset provenance & qualification status in `config_json`.
- Activates the model as the single preselected default in SQLite.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from aegis.core.config import get_settings
from aegis.core.paths import ensure_within_root
from aegis.db.models import DatasetRecord, ReferenceModelRecord
from aegis.db.session import get_session_factory, init_db
from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.preprocessing import preprocess_image
from aegis.services.models import activate_model, model_cache, train_reference_model
from prepare_visa_pcb1 import build_visa_pcb1_subset, safe_extract_visa_category


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_split_images(folder: Path) -> list[tuple[str, bytes]]:
    exts = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in exts)
    return [(p.name, p.read_bytes()) for p in files]


def main() -> int:
    settings = get_settings()
    archive_path = ensure_within_root(
        settings.data_dir / "datasets" / "VisA_20220922.tar", root=settings.root
    )
    if not archive_path.is_file():
        print(f"ERROR: Missing dataset archive: {archive_path}", file=sys.stderr)
        return 1

    raw_dir = ensure_within_root(
        settings.data_dir / "datasets" / "visa_pcb1_raw", root=settings.root
    )
    out_dir = ensure_within_root(
        settings.data_dir / "datasets" / "visa_pcb1", root=settings.root
    )

    print("[1/5] Extracting PCB1 from VisA_20220922.tar...", flush=True)
    ext_info = safe_extract_visa_category(archive_path, raw_dir, settings.root, category="pcb1")
    print(f"  Extracted {ext_info['extracted_files']} new files (skipped {ext_info['skipped_existing_files']}).", flush=True)

    print("[2/5] Preparing disjoint train/val/test PCB1 subset...", flush=True)
    sha = _sha256_file(archive_path)
    prov = build_visa_pcb1_subset(
        raw_dir, out_dir, settings.root, archive_path=archive_path, archive_sha256=sha
    )
    print(f"  Subset counts: {prov['subset_counts']} (leakage={prov['leakage_hash_count']})", flush=True)
    if prov["leakage_hash_count"] > 0:
        print("ERROR: Cross-split leakage detected!", file=sys.stderr)
        return 1

    init_db()
    db = get_session_factory()()
    try:
        manifest_path = out_dir / "manifest_aegis.json"
        manifest_sha = _sha256_file(manifest_path)

        ds = db.query(DatasetRecord).filter(DatasetRecord.name == "visa_pcb1").first()
        if ds is None:
            ds = DatasetRecord(
                name="visa_pcb1",
                version="VisA_20220922",
                license_name="CC BY 4.0",
                root_rel_path=out_dir.relative_to(settings.data_dir).as_posix(),
                manifest_rel_path=manifest_path.relative_to(settings.data_dir).as_posix(),
                total_items=sum(
                    prov["subset_counts"][k]
                    for k in ("train_normal", "val_normal", "val_anomaly", "test_normal", "test_anomaly")
                ),
                duplicate_count=prov["duplicate_count"],
                leakage_hash_count=prov["leakage_hash_count"],
            )
            db.add(ds)
            db.commit()
            db.refresh(ds)

        print("[3/5] Training Phase 80 winning PCB1 model (mobilenet_v3_small_v1 + patchcore_lite, 512px, grid=32)...", flush=True)
        train_files = _load_split_images(out_dir / "train" / "normal")
        if len(train_files) < 10:
            print(f"ERROR: Too few train/normal images: {len(train_files)}", file=sys.stderr)
            return 1

        # Remove any prior failed/draft copies with the same name so re-runs stay clean.
        existing_models = (
            db.query(ReferenceModelRecord)
            .filter(ReferenceModelRecord.name == "AEGIS PCB1 Production Baseline")
            .all()
        )
        for old in existing_models:
            if old.status != "ready":
                db.delete(old)
        db.commit()

        ready_existing = (
            db.query(ReferenceModelRecord)
            .filter(
                ReferenceModelRecord.name == "AEGIS PCB1 Production Baseline",
                ReferenceModelRecord.status == "ready",
            )
            .first()
        )
        if ready_existing is not None:
            rec = ready_existing
            print(f"  Reusing existing ready model {rec.id}.", flush=True)
        else:
            rec = train_reference_model(
                db=db,
                settings=settings,
                name="AEGIS PCB1 Production Baseline",
                description="Phase 80 RGB validated PatchCore-Lite (MobileNetV3-Small) baseline for PCB1.",
                algorithm="patchcore_lite",
                feature_extractor_name="mobilenet_v3_small_v1",
                image_size=512,
                files=train_files,
                grid_size=32,
                detector_config={"max_memory_patches": 4096},
            )
            print(f"  Model trained: id={rec.id}, refs={rec.reference_count}, sha256={rec.artifact_sha256[:12]}...", flush=True)

        print("[4/5] Calibrating decision threshold strictly on validation split (n=40)...", flush=True)
        detector = model_cache.get(rec, settings)
        extractor = get_feature_extractor("mobilenet_v3_small_v1", grid_size=32)
        val_normal = _load_split_images(out_dir / "val" / "normal")
        val_anomaly = _load_split_images(out_dir / "val" / "anomaly")

        y_true: list[int] = []
        y_scores: list[float] = []
        for label_val, group in ((0, val_normal), (1, val_anomaly)):
            for fname, raw in group:
                _, rgb = decode_and_validate_image(raw, fname, settings)
                lb, _ = preprocess_image(rgb, target_size=512)
                feats = extractor.extract(lb)
                pred = detector.predict(feats)
                y_true.append(label_val)
                y_scores.append(float(pred.image_score))

        thr_res = select_validation_threshold(y_true, y_scores, method="youden")
        val_thr = float(thr_res["threshold"])
        val_metrics = evaluate_predictions(y_true, y_scores, threshold=val_thr)

        rec.threshold = val_thr
        cfg = json.loads(rec.config_json or "{}")
        cfg.update(
            {
                "category": "visa_pcb1",
                "product_category": "visa_pcb1",
                "dataset_id": "visa_pcb1",
                "dataset_fingerprint": manifest_sha,
                "qualification_status": "VALIDATION_QUALIFIED",
                "calibration_method": "youden",
                "calibration_split": "val",
                "pixel_smooth_sigma": 8.0,
                "score_is_calibrated": False,
                "max_memory_patches": 4096,
            }
        )
        rec.config_json = json.dumps(cfg)
        metrics = json.loads(rec.metrics_json or "{}")
        metrics["val_evaluation"] = val_metrics.to_dict()
        rec.metrics_json = json.dumps(metrics)
        db.commit()
        db.refresh(rec)

        print(
            f"  VAL metrics: thr={val_thr:.4f}, AUROC={val_metrics.auroc:.4f}, "
            f"AP={val_metrics.average_precision:.4f}, P={val_metrics.precision:.4f}, "
            f"R={val_metrics.recall:.4f}, F1={val_metrics.f1:.4f}, FPR={val_metrics.fpr:.4f}",
            flush=True,
        )

        print("[5/5] Activating model as preselected default...", flush=True)
        activate_model(
            db,
            rec.id,
            target_category="visa_pcb1",
            target_dataset_fingerprint=manifest_sha,
        )
        print(f"DONE! Active model: {rec.name} (id={rec.id})", flush=True)
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
