"""Tests for Phase 27 recursive asset inventory and SHA-256 restore parity."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from verify_asset_restore import backup_and_verify_assets, build_summary_inventory


def test_asset_inventory_backup_and_restore_parity(tmp_path: Path):
    root = tmp_path / "aegis"
    (root / "data" / "models").mkdir(parents=True)
    (root / "data" / "datasets" / "prod_a").mkdir(parents=True)
    (root / ".cache" / "torch" / "hub" / "checkpoints").mkdir(parents=True)

    (root / "data" / "models" / "m1.bin").write_bytes(b"model-weights-data-123")
    (root / "data" / "datasets" / "prod_a" / "manifest.json").write_text(
        json.dumps({"name": "prod_a"}), encoding="utf-8"
    )
    (root / ".cache" / "torch" / "hub" / "checkpoints" / "net.pth").write_bytes(b"pth-bytes")

    summary = build_summary_inventory(root)
    assert summary["total_files"] == 3
    assert summary["by_category"]["models"]["files"] == 1
    assert summary["by_category"]["datasets"]["files"] == 1
    assert summary["by_category"]["weights"]["files"] == 1

    drill = backup_and_verify_assets(
        root,
        root / ".cache" / "backups" / "assets.zip",
        root / ".cache" / "restore_staging",
    )
    assert drill["file_count"] == 3
    assert drill["parity_ok"] is True
    assert drill["mismatches"] == []
    assert (root / ".cache" / "backups" / "assets.zip.sha256").is_file()
