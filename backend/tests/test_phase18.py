"""Regression tests for Phase 18: compatibility-scoped novelty warning integration."""

from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from aegis.core import config as config_mod
from aegis.db.models import Base, InspectionRecord, ReferenceModelRecord
from aegis.db.session import _apply_safe_column_migrations
from aegis.engines.anomaly import create_detector
from aegis.engines.features import get_feature_extractor
from aegis.engines.novelty import (
    LightweightNoveltyDetector,
    NoveltyCalibrationRecord,
    check_novelty_calibration_compatibility,
    evaluate_novelty_warning,
)
from aegis.engines.preprocessing import preprocess_image
from aegis.services.inspection import run_inspection


def _make_png(seed: int, defect: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.clip(rng.normal(130, 18, (128, 128, 3)), 0, 255).astype(np.uint8)
    if defect:
        img[40:80, 40:80] = (240, 20, 20)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, format="PNG")
    return buf.getvalue()


def _make_cal(**overrides) -> NoveltyCalibrationRecord:
    base = {
        "calibration_id": "cal_pcb1_v1",
        "primary_model_id": "m_123",
        "feature_extractor": "multiscale_texture_v1",
        "detector_algorithm": "patchcore_lite",
        "product_category": "pcb1",
        "preprocessing_version": "letterbox_v1",
        "image_size": 128,
        "grid_size": 8,
        "reference_dataset": "visa_pcb1",
        "validation_split": "val",
        "threshold_method": "youden_j",
        "threshold": 1.5,
        "baseline_nn_distance": 0.4,
        "validation_metrics": {"val_auroc": 1.0},
        "calibrated_at": "2026-12-21T00:00:00Z",
        "experimental": True,
    }
    base.update(overrides)
    return NoveltyCalibrationRecord(**base).with_fingerprint()


def test_compatibility_checks_reject_mismatch_and_test_split():
    cal = _make_cal()
    ok, reason = check_novelty_calibration_compatibility(
        cal,
        model_id="m_123",
        feature_extractor="multiscale_texture_v1",
        detector_algorithm="patchcore_lite",
        image_size=128,
        grid_size=8,
        preprocessing_version="letterbox_v1",
        product_category="pcb1",
    )
    assert ok is True and reason == "compatible"

    assert check_novelty_calibration_compatibility(
        None,
        model_id="m_123",
        feature_extractor="multiscale_texture_v1",
        detector_algorithm="patchcore_lite",
        image_size=128,
        grid_size=8,
        preprocessing_version="letterbox_v1",
        product_category="pcb1",
    ) == (False, "missing_calibration")

    for kwargs, expected_substr in [
        ({"model_id": "other"}, "incompatible_model_id"),
        ({"feature_extractor": "mobilenet_v3_small_v1"}, "incompatible_feature_extractor"),
        ({"preprocessing_version": "resize_v2"}, "incompatible_preprocessing_version"),
        ({"product_category": "pcb2"}, "incompatible_product_category"),
        ({"product_category": ""}, "missing_product_category"),
        ({"image_size": 256}, "incompatible_image_size"),
        ({"grid_size": 16}, "incompatible_grid_size"),
    ]:
        params = {
            "model_id": "m_123",
            "feature_extractor": "multiscale_texture_v1",
            "detector_algorithm": "patchcore_lite",
            "image_size": 128,
            "grid_size": 8,
            "preprocessing_version": "letterbox_v1",
            "product_category": "pcb1",
        }
        params.update(kwargs)
        ok_m, reason_m = check_novelty_calibration_compatibility(cal, **params)
        assert not ok_m and expected_substr in reason_m

    cal_test = _make_cal(validation_split="test")
    ok_t, reason_t = check_novelty_calibration_compatibility(
        cal_test,
        model_id="m_123",
        feature_extractor="multiscale_texture_v1",
        detector_algorithm="patchcore_lite",
        image_size=128,
        grid_size=8,
        preprocessing_version="letterbox_v1",
        product_category="pcb1",
    )
    assert not ok_t and "invalid_validation_split" in reason_t


def test_evaluate_novelty_warning_decision_matrix_and_edges():
    cal = _make_cal(threshold=1.5)

    # 1. NORMAL + normal
    r1 = evaluate_novelty_warning(primary_anomalous=False, novelty_ratio=1.4999, calibration=cal)
    assert r1["novelty_status"] == "normal_range"
    assert r1["primary_novelty_disagreement"] is False
    assert r1["human_review_recommended"] is False

    # 2. NORMAL + warning (exact threshold boundary >=)
    r2 = evaluate_novelty_warning(primary_anomalous=False, novelty_ratio=1.5, calibration=cal)
    assert r2["novelty_status"] == "warning"
    assert r2["primary_novelty_disagreement"] is True
    assert r2["human_review_recommended"] is True

    # 3. ANOMALOUS + warning
    r3 = evaluate_novelty_warning(primary_anomalous=True, novelty_ratio=2.1, calibration=cal)
    assert r3["novelty_status"] == "warning"
    assert r3["primary_novelty_disagreement"] is False
    assert r3["human_review_recommended"] is True

    # 4. ANOMALOUS + normal
    r4 = evaluate_novelty_warning(primary_anomalous=True, novelty_ratio=0.9, calibration=cal)
    assert r4["novelty_status"] == "normal_range"
    assert r4["primary_novelty_disagreement"] is True
    assert r4["human_review_recommended"] is True

    # Non-finite score rejected
    with pytest.raises(ValueError, match="non-finite"):
        evaluate_novelty_warning(primary_anomalous=False, novelty_ratio=float("nan"), calibration=cal)


def test_inspection_service_preserves_primary_and_handles_failure(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    config_mod._settings = None
    settings = config_mod.get_settings()
    for d in (
        settings.db_dir,
        settings.uploads_dir,
        settings.derived_dir,
        settings.models_dir,
        settings.reports_dir,
    ):
        d.mkdir(parents=True, exist_ok=True)

    engine = create_engine(settings.db_url, future=True)
    Base.metadata.create_all(bind=engine)
    _apply_safe_column_migrations(engine)
    Session = sessionmaker(bind=engine, future=True)

    ext = get_feature_extractor("multiscale_texture_v1", grid_size=8)
    refs = []
    for seed in (1, 2, 3):
        arr = np.clip(np.random.default_rng(seed).normal(130, 18, (128, 128, 3)), 0, 255).astype(np.uint8)
        lb, _ = preprocess_image(arr, target_size=128)
        refs.append(ext.extract(lb))

    det = create_detector("patchcore_lite", {"max_memory_patches": 256})
    det.fit(refs)
    art_path = settings.models_dir / "m_123.pkl"
    det.save(art_path)
    import hashlib

    sha = hashlib.sha256(art_path.read_bytes()).hexdigest()

    nov = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    nov.fit(refs)

    with Session() as db:
        model_rec = ReferenceModelRecord(
            id="m_123",
            name="Test Model",
            algorithm="patchcore_lite",
            feature_extractor="multiscale_texture_v1",
            image_size=128,
            status="ready",
            artifact_path=art_path.relative_to(settings.data_dir).as_posix(),
            artifact_sha256=sha,
            reference_count=3,
            threshold=det.threshold,
            config_json=json.dumps({"grid_size": 8, "product_category": "pcb1"}),
        )
        db.add(model_rec)
        db.commit()

        # Case A: Missing calibration -> unavailable, primary works
        rec_unavail = run_inspection(db, settings, _make_png(10), "normal.png", model_id="m_123")
        assert rec_unavail.novelty_status == "unavailable"
        assert rec_unavail.status == "completed"

        # Case B: Compatible calibration with low threshold -> warning, primary decision preserved
        cal = _make_cal(threshold=0.01)
        rec_warn = run_inspection(
            db,
            settings,
            _make_png(10),
            "normal2.png",
            model_id="m_123",
            product_category="pcb1",
            novelty_detector=nov,
            novelty_calibration=cal,
        )
        assert rec_warn.anomaly_detected == rec_unavail.anomaly_detected
        assert rec_warn.novelty_status == "warning"
        assert rec_warn.novelty_calibration_id == "cal_pcb1_v1"
        assert rec_warn.human_review_recommended is True
        assert rec_warn.review_required is True
        assert rec_warn.report_rel_path
        report_data = json.loads((settings.data_dir / rec_warn.report_rel_path).read_text(encoding="utf-8"))
        assert report_data["novelty_status"] == "warning"
        assert report_data["novelty_calibration_scope"]["product_category"] == "pcb1"

        # Case C: Failing novelty detector -> novelty_status="error", primary succeeds
        class _BrokenNovelty:
            def score(self, _tensor):
                raise RuntimeError("boom")

        rec_err = run_inspection(
            db,
            settings,
            _make_png(10),
            "normal3.png",
            model_id="m_123",
            product_category="pcb1",
            novelty_detector=_BrokenNovelty(),  # type: ignore[arg-type]
            novelty_calibration=cal,
        )
        assert rec_err.status == "completed"
        assert rec_err.novelty_status == "error"
        assert "boom" in rec_err.novelty_warning_reason
        assert db.query(InspectionRecord).count() == 3

    engine.dispose()
    config_mod._settings = None
