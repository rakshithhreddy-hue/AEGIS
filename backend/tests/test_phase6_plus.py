"""Tests for Phase 6+: structural evidence annotation, lightweight novelty/disagreement, security, and clean-room init."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from aegis.core import config as config_mod
from aegis.core.paths import ensure_within_root, sanitize_filename
from aegis.db import session as session_mod
from aegis.engines.novelty import LightweightNoveltyDetector, assess_model_disagreement
from aegis.engines.structural import (
    StructuralLayoutChecker,
    annotate_structural_evidence,
    extract_components,
)


def _make_layout(rects: list[tuple[int, int, int, int]]) -> np.ndarray:
    img = np.full((200, 200, 3), 240, dtype=np.uint8)
    for x, y, w, h in rects:
        cv2.rectangle(img, (x, y), (x + w, y + h), (40, 40, 40), -1)
    return img


def test_structural_annotation_and_empty_foreground():
    base_rects = [(20, 30, 30, 30), (130, 30, 30, 30)]
    checker = StructuralLayoutChecker()
    checker.fit([_make_layout(base_rects)])

    blank = np.full((200, 200, 3), 240, dtype=np.uint8)
    empty_res = checker.check(blank)
    assert empty_res.status == "structural_anomaly"
    assert any("empty_foreground" in v for v in empty_res.violations)

    q = _make_layout(base_rects)
    comps = extract_components(q)
    ok_res = checker.check(q)
    annotated = annotate_structural_evidence(q, comps, ok_res)
    assert annotated.shape == q.shape
    assert annotated.dtype == np.uint8
    assert not np.array_equal(annotated, q)  # bounding boxes actually drawn


def test_lightweight_novelty_and_disagreement():
    rng = np.random.default_rng(7)
    normals = [rng.normal(0.0, 0.2, (8, 8, 16)).astype(np.float32) for _ in range(5)]
    shifted = rng.normal(3.0, 0.2, (8, 8, 16)).astype(np.float32)

    det = LightweightNoveltyDetector(novelty_ratio_threshold=2.0)
    with pytest.raises(RuntimeError):
        det.score(normals[0])

    fit_info = det.fit(normals)
    assert fit_info["experimental"] is True
    assert fit_info["embedding_dim"] == 32

    in_dist = det.score(rng.normal(0.0, 0.2, (8, 8, 16)).astype(np.float32))
    ood = det.score(shifted)
    assert ood.experimental is True
    assert ood.is_novel is True
    assert ood.novelty_ratio > in_dist.novelty_ratio

    with pytest.raises(ValueError):
        assess_model_disagreement([])
    assert assess_model_disagreement([True, True])["disagreement"] is False
    conflict = assess_model_disagreement([True, False])
    assert conflict["disagreement"] is True
    assert conflict["recommended_action"] == "human_review"


def test_clean_room_isolated_db_init_and_security(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    drill_root = tmp_path / "install_drill"
    drill_root.mkdir()
    monkeypatch.setenv("AEGIS_ROOT", str(drill_root))
    config_mod._settings = None
    session_mod.reset_db_state()

    settings = config_mod.get_settings()
    session_mod.init_db()
    assert (settings.db_dir / "aegis.db").exists()
    assert ensure_within_root(settings.db_dir / "aegis.db", root=drill_root).exists()

    with pytest.raises(ValueError):
        ensure_within_root(drill_root / ".." / "escape.txt", root=drill_root)
    assert ".." not in sanitize_filename("../../evil<script>.png")
    assert "/" not in sanitize_filename("a/b/c.jpg")

    session_mod.reset_db_state()
    config_mod._settings = None
