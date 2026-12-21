"""Single frozen held-out test check for LightweightNoveltyDetector (AEGIS-REQ-15).

Fits strictly on `train/normal`, calibrates threshold strictly on `val` (Youden J),
and evaluates ONCE on untouched held-out `test` (`n=60`) of VisA PCB1.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from aegis.core.config import get_settings
from aegis.core.paths import ensure_within_root
from aegis.engines.datasets import build_dataset_manifest
from aegis.engines.evaluation import evaluate_predictions, select_validation_threshold
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.novelty import LightweightNoveltyDetector
from aegis.engines.preprocessing import preprocess_image


def main() -> int:
    settings = get_settings()
    ds_dir = (settings.root / "data" / "datasets" / "visa_pcb1").resolve()
    manifest = build_dataset_manifest(
        ds_dir, name="visa_pcb1", version="cli", license_name="CC-BY-4.0", aegis_root=settings.root
    )
    train_items = [it for it in manifest.items if it.split == "train" and it.label == "normal"]
    val_items = [it for it in manifest.items if it.split == "val"]
    test_items = [it for it in manifest.items if it.split == "test"]

    ext = get_feature_extractor("mobilenet_v3_small_v1", grid_size=16)
    train_feats = []
    for it in train_items:
        raw = (ds_dir / it.rel_path).read_bytes()
        _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
        lb, _ = preprocess_image(rgb, target_size=512)
        train_feats.append(ext.extract(lb))
    novelty = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    fit_info = novelty.fit(train_feats)
    del train_feats

    def _score_items(items):
        labels, ratios, lats = [], [], []
        for it in items:
            raw = (ds_dir / it.rel_path).read_bytes()
            _, rgb = decode_and_validate_image(raw, Path(it.rel_path).name, settings)
            t0 = time.perf_counter()
            lb, _ = preprocess_image(rgb, target_size=512)
            nr = novelty.score(ext.extract(lb))
            lats.append((time.perf_counter() - t0) * 1000.0)
            labels.append(1 if it.label == "anomaly" else 0)
            ratios.append(float(nr.novelty_ratio))
        return labels, ratios, lats

    v_labels, v_ratios, v_lats = _score_items(val_items)
    cal = select_validation_threshold(v_labels, v_ratios, method="youden")
    thr = float(cal["threshold"])
    v_ev = evaluate_predictions(v_labels, v_ratios, threshold=thr, latencies_ms=v_lats)

    t_labels, t_ratios, t_lats = _score_items(test_items)
    t_ev = evaluate_predictions(t_labels, t_ratios, threshold=thr, latencies_ms=t_lats)
    t_def = evaluate_predictions(t_labels, t_ratios, threshold=2.0, latencies_ms=t_lats)

    out = {
        "dataset": "visa_pcb1",
        "engine": "LightweightNoveltyDetector",
        "extractor": "mobilenet_v3_small_v1 (512px, g16, 128-dim global mean+std)",
        "fit": fit_info,
        "val_calibration": cal,
        "val_youden": v_ev.to_dict(),
        "test_default_2_0": t_def.to_dict(),
        "test_val_calibrated": t_ev.to_dict(),
        "score_is_calibrated": False,
    }
    safe_out = ensure_within_root(Path("data/reports/phase17_novelty_final_test.json"), root=settings.root)
    safe_out.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
