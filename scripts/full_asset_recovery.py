"""Full prepared-dataset + model-weight backup, isolated restore, and complete SHA-256 parity proof."""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2


def sha256_stream(path: Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_required_assets(aegis_root: Path) -> list[Path]:
    """Collect every file in prepared datasets, data/models/, and cached .pth weights."""
    selected: list[Path] = []
    ds_root = aegis_root / "data" / "datasets"
    if ds_root.is_dir():
        for name in ("visa_pcb1", "visa_pcb2", "visa_candle", "synth_ds"):
            sub = ds_root / name
            if sub.is_dir():
                selected.extend(sorted(p for p in sub.rglob("*") if p.is_file()))
    models_root = aegis_root / "data" / "models"
    if models_root.is_dir():
        selected.extend(sorted(p for p in models_root.rglob("*") if p.is_file()))
    weights_root = aegis_root / ".cache" / "torch" / "hub" / "checkpoints"
    if weights_root.is_dir():
        selected.extend(sorted(p for p in weights_root.glob("*.pth") if p.is_file()))
    return selected


def run_full_recovery_drill(
    aegis_root: Path,
    archive_path: Path,
    staging_dir: Path,
) -> dict[str, Any]:
    required_files = collect_required_assets(aegis_root)
    source_map: dict[str, tuple[int, str]] = {}
    total_bytes = 0

    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as zf:
        for p in required_files:
            rel = str(p.relative_to(aegis_root)).replace("\\", "/")
            sz = p.stat().st_size
            total_bytes += sz
            source_map[rel] = (sz, sha256_stream(p))
            zf.write(p, arcname=rel)

    zip_sha = sha256_stream(archive_path)
    archive_path.with_suffix(archive_path.suffix + ".sha256").write_text(
        f"{zip_sha}  {archive_path.name}\n", encoding="utf-8"
    )

    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    staging_resolved = staging_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            dest = (staging_resolved / member.filename).resolve()
            if not str(dest).startswith(str(staging_resolved)):
                raise ValueError(f"Unsafe path traversal entry in archive: {member.filename}")
        zf.extractall(staging_resolved)

    restored_paths = {
        str(p.relative_to(staging_resolved)).replace("\\", "/")
        for p in staging_resolved.rglob("*")
        if p.is_file()
    }
    expected_paths = set(source_map.keys())
    missing_files = sorted(expected_paths - restored_paths)
    unexpected_files = sorted(restored_paths - expected_paths)

    size_mismatches: list[str] = []
    checksum_mismatches: list[str] = []
    invalid_images: list[str] = []
    invalid_masks: list[str] = []
    unresolved_manifest_paths: list[str] = []

    for rel in sorted(expected_paths & restored_paths):
        exp_sz, exp_sha = source_map[rel]
        rp = staging_resolved / rel
        if rp.stat().st_size != exp_sz:
            size_mismatches.append(rel)
            continue
        if sha256_stream(rp) != exp_sha:
            checksum_mismatches.append(rel)
            continue

        low = rel.lower()
        if low.endswith((".jpg", ".jpeg", ".png")):
            if "/ground_truth/" in low:
                m = cv2.imread(str(rp), cv2.IMREAD_GRAYSCALE)
                if m is None:
                    invalid_masks.append(rel)
            else:
                img = cv2.imread(str(rp), cv2.IMREAD_COLOR)
                if img is None:
                    invalid_images.append(rel)
        elif low.endswith(("manifest.json", "manifest_aegis.json")):
            data = json.loads(rp.read_text(encoding="utf-8"))
            ds_dir = rp.parent
            for item in data.get("items", []):
                rpath = item.get("rel_path", "")
                if rpath and not (ds_dir / rpath).is_file():
                    unresolved_manifest_paths.append(f"{rel}:{rpath}")

    model_weights_ok = all(
        rel not in missing_files and rel not in size_mismatches and rel not in checksum_mismatches
        for rel in expected_paths
        if rel.endswith(".pth")
    )
    overall_ok = not (
        missing_files
        or unexpected_files
        or size_mismatches
        or checksum_mismatches
        or invalid_images
        or invalid_masks
        or unresolved_manifest_paths
    ) and model_weights_ok

    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "archive_path": str(archive_path),
        "archive_size_bytes": archive_path.stat().st_size,
        "archive_sha256": zip_sha,
        "staging_dir": str(staging_resolved),
        "source_total_bytes": total_bytes,
        "expected_files": len(expected_paths),
        "restored_files": len(restored_paths),
        "missing_files": missing_files,
        "unexpected_files": unexpected_files,
        "size_mismatches": size_mismatches,
        "checksum_mismatches": checksum_mismatches,
        "invalid_images": invalid_images,
        "invalid_masks": invalid_masks,
        "unresolved_manifest_paths": unresolved_manifest_paths,
        "model_integrity_status": "PASS" if model_weights_ok else "FAIL",
        "overall_parity_status": "PASS" if overall_ok else "FAIL",
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    report = run_full_recovery_drill(
        root,
        root / ".cache" / "backups" / "aegis_full_assets_p28.zip",
        root / ".cache" / "restore_staging_p28",
    )
    out = root / "reports" / "assets" / "phase28_full_recovery_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report["overall_parity_status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
