"""Recursive AEGIS asset inventory, model/manifest backup, and SHA-256 restore verifier."""

from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def sha256_stream(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def inventory_directory(base: Path, aegis_root: Path, category: str) -> list[dict[str, Any]]:
    if not base.is_dir():
        return []
    entries: list[dict[str, Any]] = []
    for p in sorted(base.rglob("*")):
        if not p.is_file():
            continue
        rel = str(p.relative_to(aegis_root)).replace("\\", "/")
        sz = p.stat().st_size
        entries.append(
            {
                "category": category,
                "rel_path": rel,
                "size_bytes": sz,
                "sha256": sha256_stream(p) if sz < 512 * 1024 * 1024 else "large_archive_skipped",
            }
        )
    return entries


def build_summary_inventory(aegis_root: Path) -> dict[str, Any]:
    entries = (
        inventory_directory(aegis_root / "data" / "models", aegis_root, "models")
        + inventory_directory(aegis_root / "data" / "datasets", aegis_root, "datasets")
        + inventory_directory(
            aegis_root / ".cache" / "torch" / "hub" / "checkpoints", aegis_root, "weights"
        )
    )
    by_cat: dict[str, dict[str, int]] = {}
    for e in entries:
        cat = e["category"]
        by_cat.setdefault(cat, {"files": 0, "bytes": 0})
        by_cat[cat]["files"] += 1
        by_cat[cat]["bytes"] += e["size_bytes"]
    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "root": str(aegis_root),
        "total_files": len(entries),
        "total_bytes": sum(e["size_bytes"] for e in entries),
        "by_category": by_cat,
    }


def backup_and_verify_assets(
    aegis_root: Path,
    archive_path: Path,
    staging_dir: Path,
) -> dict[str, Any]:
    """Backup models, cached weights, and dataset manifests, then restore & verify SHA-256 parity."""
    selected: list[Path] = []
    for pattern_base, glob_pat in (
        (aegis_root / "data" / "models", "**/*"),
        (aegis_root / ".cache" / "torch" / "hub" / "checkpoints", "*.pth"),
        (aegis_root / "data" / "datasets", "*/manifest*.json"),
    ):
        if pattern_base.is_dir():
            selected.extend(sorted(p for p in pattern_base.glob(glob_pat) if p.is_file()))

    source_hashes: dict[str, tuple[int, str]] = {}
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in selected:
            rel = str(p.relative_to(aegis_root)).replace("\\", "/")
            source_hashes[rel] = (p.stat().st_size, sha256_stream(p))
            zf.write(p, arcname=rel)

    zip_sha = sha256_stream(archive_path)
    archive_path.with_suffix(archive_path.suffix + ".sha256").write_text(
        f"{zip_sha}  {archive_path.name}\n", encoding="utf-8"
    )

    staging_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "r") as zf:
        zf.extractall(staging_dir)

    mismatches: list[str] = []
    for rel, (expected_sz, expected_sha) in source_hashes.items():
        restored = staging_dir / rel
        if not restored.is_file():
            mismatches.append(f"missing:{rel}")
            continue
        if restored.stat().st_size != expected_sz:
            mismatches.append(f"size:{rel}")
            continue
        if sha256_stream(restored) != expected_sha:
            mismatches.append(f"sha256:{rel}")

    return {
        "archive_path": str(archive_path),
        "archive_size_bytes": archive_path.stat().st_size,
        "archive_sha256": zip_sha,
        "staging_dir": str(staging_dir),
        "file_count": len(source_hashes),
        "parity_ok": len(mismatches) == 0,
        "mismatches": mismatches,
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    summary = build_summary_inventory(root)
    summary_path = root / "reports" / "assets" / "phase27_asset_summary.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    drill = backup_and_verify_assets(
        root,
        root / ".cache" / "backups" / "aegis_assets_p27_verified.zip",
        root / ".cache" / "restore_staging_p27_assets",
    )
    drill_path = root / "reports" / "assets" / "phase27_asset_restore_drill.json"
    drill_path.write_text(json.dumps(drill, indent=2), encoding="utf-8")

    print(json.dumps({"summary": summary, "drill": drill}, indent=2))
    return 0 if drill["parity_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
