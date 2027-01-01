"""Regression guards for AEGIS V6 dataset integrity, anti-leakage, and Stage 1 FPN architecture."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
import torch
import torch.nn.functional as F

from aegis.engines.defect_classifier import build_fpn_segmentation_head
from aegis.engines.reliability import detect_composite_collage

ROOT = Path(__file__).resolve().parents[2]


def test_v6_manifest_zero_leakage_against_locked_and_sealed_challenges() -> None:
    m6_p = ROOT / "data/datasets/pcb_unified_manifest_v6.json"
    chal_p = ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json"
    seal_p = ROOT / "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json"
    v6s_p = ROOT / "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json"
    if not (m6_p.is_file() and chal_p.is_file() and seal_p.is_file() and v6s_p.is_file()):
        pytest.skip("V6 manifests not present in this checkout")

    m6 = json.loads(m6_p.read_text(encoding="utf-8"))
    chal_shas = {r["sha256"] for r in json.loads(chal_p.read_text(encoding="utf-8"))["records"]}
    seal_shas = {r["sha256"] for r in json.loads(seal_p.read_text(encoding="utf-8"))["records"]}
    v6s_shas = {r["sha256"] for r in json.loads(v6s_p.read_text(encoding="utf-8"))["records"]}

    tr_val_shas = {r["sha256"] for r in m6.get("v6_hard_normal_records", [])} | {
        r["sha256"] for r in m6.get("v6_defect_train_records", [])
    }

    assert len(tr_val_shas & chal_shas) == 0
    assert len(tr_val_shas & seal_shas) == 0
    assert len(tr_val_shas & v6s_shas) == 0
    assert len(v6s_shas & chal_shas) == 0
    assert len(v6s_shas & seal_shas) == 0

    # Board-group separation between train/val and V6SEAL
    tr_groups = {r["board_group_id"] for r in m6.get("v6_hard_normal_records", []) if r.get("board_group_id")}
    v6s_groups = {
        r["board_group_id"]
        for r in json.loads(v6s_p.read_text(encoding="utf-8"))["records"]
        if r.get("board_group_id")
    }
    assert len(tr_groups & v6s_groups) == 0


def test_v6_fpn_hard_negative_peak_loss_finite_and_differentiable() -> None:
    head = build_fpn_segmentation_head()
    f4 = torch.randn(4, 16, 128, 128)
    f8 = torch.randn(4, 24, 64, 64)
    f16 = torch.randn(4, 48, 32, 32)
    f32 = torch.randn(4, 576, 16, 16)
    logits = head(f4, f8, f16, f32)
    assert logits.shape == (4, 1, 128, 128)

    targets = torch.zeros(4, 1, 128, 128)
    targets[0, 0, 20:32, 20:32] = 1.0
    is_hn = torch.tensor([0.0, 1.0, 1.0, 1.0])
    probs = torch.sigmoid(logits)
    bce = F.binary_cross_entropy_with_logits(logits, targets)
    neg_p = probs[is_hn > 0.5].flatten(1)
    topk = torch.topk(neg_p, k=64, dim=1).values
    loss = bce + (topk**2).mean() * 2.5
    loss.backward()
    assert torch.isfinite(loss)
    assert all(p.grad is None or torch.isfinite(p.grad).all() for p in head.parameters())


def test_previous_model_checkpoints_sha256_intact() -> None:
    models_dir = ROOT / "data/models"
    if not models_dir.is_dir():
        pytest.skip("data/models not present")
    for name in (
        "pcb_defect_detector_v2.pt",
        "pcb_defect_detector_v3.pt",
        "pcb_defect_detector_v4.pt",
        "pcb_defect_detector_v5.pt",
    ):
        pt = models_dir / name
        meta_p = pt.with_suffix(".json")
        if not (pt.is_file() and meta_p.is_file()):
            continue
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        expected = meta.get("checkpoint_sha256")
        if expected:
            actual = hashlib.sha256(pt.read_bytes()).hexdigest()
            assert actual == expected, f"Checksum mismatch on {name}"


def test_v6_sealed_single_boards_have_zero_collage_fps() -> None:
    from PIL import Image

    v6s_p = ROOT / "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json"
    if not v6s_p.is_file():
        pytest.skip("V6 sealed manifest not present")
    mf = json.loads(v6s_p.read_text(encoding="utf-8"))
    fps = []
    for r in mf["records"]:
        if r.get("is_composite_challenge"):
            continue
        img_p = ROOT / r["local_rel_path"]
        if not img_p.is_file():
            continue
        with Image.open(img_p) as im:
            rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
        if detect_composite_collage(rgb).is_composite:
            fps.append(r["v6_seal_id"])
    assert fps == [], f"Unexpected collage FPs on V6SEAL single boards: {fps}"
