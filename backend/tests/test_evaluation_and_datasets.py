"""Unit tests for evaluation metrics, threshold calibration, and dataset manifests."""

from __future__ import annotations

from pathlib import Path

import pytest

from aegis.engines.datasets import build_dataset_manifest, save_manifest
from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold


def test_evaluation_and_calibration():
    labels = [0, 0, 0, 0, 1, 1, 1, 1]
    scores = [0.2, 0.35, 0.4, 0.5, 1.2, 1.5, 1.8, 2.1]

    cal = select_validation_threshold(labels, scores, method="youden")
    assert cal["calibrated_on_validation"] is True
    assert 0.5 < cal["threshold"] <= 1.2

    cal_f1 = select_validation_threshold(labels, scores, method="f1")
    assert cal_f1["val_f1"] == 1.0

    metrics = evaluate_predictions(labels, scores, threshold=cal["threshold"], latencies_ms=[10.0, 20.0])
    assert metrics.auroc == 1.0
    assert metrics.average_precision == 1.0
    assert metrics.f1 == 1.0
    assert metrics.fpr == 0.0
    assert metrics.fnr == 0.0
    assert metrics.mean_latency_ms == 15.0

    with pytest.raises(ValueError):
        select_validation_threshold([0, 0, 0], [0.1, 0.2, 0.3])


def test_dataset_manifest_and_leakage(tmp_path: Path):
    ds = tmp_path / "sample_ds"
    (ds / "train" / "normal").mkdir(parents=True)
    (ds / "test" / "anomaly").mkdir(parents=True)

    (ds / "train" / "normal" / "a.png").write_bytes(b"img-normal-1")
    (ds / "test" / "anomaly" / "b.png").write_bytes(b"img-anomaly-1")
    # Intentional leakage duplicate across train & test
    (ds / "test" / "anomaly" / "leaked.png").write_bytes(b"img-normal-1")

    manifest = build_dataset_manifest(ds, name="sample_ds", license_name="CC BY 4.0", aegis_root=tmp_path)
    assert len(manifest.items) == 3
    assert len(manifest.duplicates) == 1
    assert len(manifest.split_leakage) == 1

    saved = save_manifest(manifest, tmp_path / "manifest.json", aegis_root=tmp_path)
    assert saved.exists()
