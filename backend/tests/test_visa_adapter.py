"""Unit tests for the VisA PCB1 dataset adapter (missing masks, dim mismatch, safe extraction)."""

from __future__ import annotations

import csv
import io
import tarfile
from pathlib import Path

import cv2
import numpy as np
import pytest

from aegis.core import config as config_mod


def _write_png(path: Path, shape: tuple[int, int] = (64, 64), val: int = 120) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.full((shape[0], shape[1], 3), val, dtype=np.uint8)
    cv2.imwrite(str(path), arr)


def _write_mask(path: Path, shape: tuple[int, int] = (64, 64)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    m = np.zeros(shape, dtype=np.uint8)
    m[10:20, 10:20] = 1
    cv2.imwrite(str(path), m)


def test_visa_adapter_detects_missing_and_mismatched_masks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    scripts_dir = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts_dir))
    import prepare_visa_pcb1 as pv

    monkeypatch.setenv("AEGIS_ROOT", str(tmp_path))
    config_mod._settings = None

    raw = tmp_path / "raw"
    out = tmp_path / "out"
    _write_png(raw / "pcb1/Data/Images/Normal/n0.png", val=100)
    _write_png(raw / "pcb1/Data/Images/Normal/n1.png", val=110)
    _write_png(raw / "pcb1/Data/Images/Normal/n2.png", val=120)
    _write_png(raw / "pcb1/Data/Images/Anomaly/a_ok.png", val=130)
    _write_mask(raw / "pcb1/Data/Masks/Anomaly/a_ok.png", shape=(64, 64))
    _write_png(raw / "pcb1/Data/Images/Anomaly/a_missing.png", val=140)
    _write_png(raw / "pcb1/Data/Images/Anomaly/a_mismatch.png", val=150)
    _write_mask(raw / "pcb1/Data/Masks/Anomaly/a_mismatch.png", shape=(32, 32))

    split_csv = raw / "split_csv" / "1cls.csv"
    split_csv.parent.mkdir(parents=True, exist_ok=True)
    with split_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["object", "split", "label", "image", "mask"])
        w.writerow(["pcb1", "train", "normal", "pcb1/Data/Images/Normal/n0.png", ""])
        w.writerow(["pcb1", "test", "normal", "pcb1/Data/Images/Normal/n1.png", ""])
        w.writerow(["pcb1", "test", "normal", "pcb1/Data/Images/Normal/n2.png", ""])
        w.writerow(["pcb1", "test", "anomaly", "pcb1/Data/Images/Anomaly/a_ok.png", "pcb1/Data/Masks/Anomaly/a_ok.png"])
        w.writerow(["pcb1", "test", "anomaly", "pcb1/Data/Images/Anomaly/a_missing.png", "pcb1/Data/Masks/Anomaly/missing.png"])
        w.writerow(["pcb1", "test", "anomaly", "pcb1/Data/Images/Anomaly/a_mismatch.png", "pcb1/Data/Masks/Anomaly/a_mismatch.png"])

    prov = pv.build_visa_pcb1_subset(
        raw_dir=raw,
        out_dir=out,
        aegis_root=tmp_path,
        max_train_normal=5,
        val_normal_count=1,
        val_anomaly_count=2,
        test_normal_count=1,
        test_anomaly_count=1,
    )
    assert prov["license"] == "CC BY 4.0"
    assert prov["subset_counts"]["masks"] == 1
    assert len(prov["missing_masks"]) == 1
    assert len(prov["dimension_mismatches"]) == 1
    assert prov["leakage_hash_count"] == 0
    config_mod._settings = None


def test_safe_extract_rejects_path_traversal(tmp_path: Path):
    import sys

    scripts_dir = Path(__file__).resolve().parents[2] / "scripts"
    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    import prepare_visa_pcb1 as pv

    bad_tar = tmp_path / "bad.tar"
    with tarfile.open(bad_tar, "w") as tf:
        info = tarfile.TarInfo(name="pcb1/../../escape.txt")
        data = b"nope"
        info.size = len(data)
        tf.addfile(info, io.BytesIO(data))

    with pytest.raises(ValueError, match="Unsafe tar entry"):
        pv.safe_extract_pcb1(bad_tar, tmp_path / "raw", tmp_path)
