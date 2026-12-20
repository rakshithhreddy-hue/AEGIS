"""EXPERIMENTAL — Evaluate structural.py and novelty.py on real VisA PCB1 subset.

Results are explicitly marked EXPERIMENTAL and do not imply logical semantic reasoning
or universal open-world anomaly detection.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

from aegis.core.config import get_settings
from aegis.core.paths import ensure_within_root
from aegis.engines.features import get_feature_extractor
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.novelty import LightweightNoveltyDetector
from aegis.engines.preprocessing import preprocess_image
from aegis.engines.structural import StructuralLayoutChecker


def main() -> int:
    settings = get_settings()
    ds = ensure_within_root(settings.data_dir / "datasets" / "visa_pcb1", root=settings.root)
    train_norm = sorted((ds / "train" / "normal").glob("*"))[:20]
    test_norm = sorted((ds / "test" / "normal").glob("*"))[:20]
    test_anom = sorted((ds / "test" / "anomaly").glob("*"))[:20]

    def _load(p: Path) -> np.ndarray:
        _, rgb = decode_and_validate_image(p.read_bytes(), p.name, settings)
        lb, _ = preprocess_image(rgb, target_size=256)
        return lb

    train_imgs = [_load(p) for p in train_norm]
    test_n_imgs = [_load(p) for p in test_norm]
    test_a_imgs = [_load(p) for p in test_anom]

    # 1. Structural layout checker (EXPERIMENTAL)
    struct = StructuralLayoutChecker(max_centroid_shift=0.08, max_area_delta_ratio=0.25)
    struct_fit = struct.fit(train_imgs)
    sn_flags = sum(1 for im in test_n_imgs if struct.check(im).status != "normal")
    sa_flags = sum(1 for im in test_a_imgs if struct.check(im).status != "normal")

    # 2. Lightweight novelty detector over texture features (EXPERIMENTAL)
    ext = get_feature_extractor("multiscale_texture_v1", grid_size=16)
    nov = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    nov_fit = nov.fit([ext.extract(im) for im in train_imgs])
    nn_scores = [nov.score(ext.extract(im)) for im in test_n_imgs]
    na_scores = [nov.score(ext.extract(im)) for im in test_a_imgs]

    report = {
        "dataset": "visa_pcb1",
        "experimental": True,
        "disclaimer": (
            "EXPERIMENTAL results on VisA PCB1 (CC BY 4.0). Not semantic logical reasoning "
            "or universal open-world detection."
        ),
        "structural_layout_checker": {
            "fit": struct_fit,
            "test_normal_count": len(test_n_imgs),
            "test_normal_flagged_rate": round(sn_flags / max(len(test_n_imgs), 1), 4),
            "test_anomaly_count": len(test_a_imgs),
            "test_anomaly_flagged_rate": round(sa_flags / max(len(test_a_imgs), 1), 4),
        },
        "lightweight_novelty_texture": {
            "fit": nov_fit,
            "test_normal_count": len(test_n_imgs),
            "test_normal_novel_rate": round(
                sum(1 for s in nn_scores if s.is_novel) / max(len(nn_scores), 1), 4
            ),
            "test_normal_mean_ratio": round(
                float(np.mean([s.novelty_ratio for s in nn_scores])), 4
            ),
            "test_anomaly_count": len(test_a_imgs),
            "test_anomaly_novel_rate": round(
                sum(1 for s in na_scores if s.is_novel) / max(len(na_scores), 1), 4
            ),
            "test_anomaly_mean_ratio": round(
                float(np.mean([s.novelty_ratio for s in na_scores])), 4
            ),
        },
    }
    out = ensure_within_root(
        settings.reports_dir / "visa_pcb1_experimental.json", root=settings.root
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    # Ensure OpenCV stays cleanly referenced for consistency
    _ = cv2.__version__
    return 0


if __name__ == "__main__":
    sys.exit(main())
