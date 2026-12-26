"""Dataset manifest registration, SHA-256 integrity, and leakage detection engine."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from aegis.core.paths import ensure_within_root


@dataclass(frozen=True)
class DatasetItem:
    rel_path: str
    split: str  # train | val | test
    label: str  # normal | anomaly
    sha256: str
    file_size_bytes: int


@dataclass
class DatasetManifest:
    name: str
    version: str
    license_name: str
    items: list[DatasetItem] = field(default_factory=list)
    duplicates: list[tuple[str, str]] = field(default_factory=list)
    split_leakage: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "license_name": self.license_name,
            "total_items": len(self.items),
            "duplicate_count": len(self.duplicates),
            "leakage_hash_count": len(self.split_leakage),
            "items": [asdict(i) for i in self.items],
            "duplicates": self.duplicates,
            "split_leakage": self.split_leakage,
        }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_dataset_manifest(
    dataset_root: Path,
    name: str,
    version: str = "1.0.0",
    license_name: str = "custom",
    aegis_root: Path | None = None,
) -> DatasetManifest:
    """Scan `<dataset_root>/<split>/<label>/*` and build a verified integrity manifest.

    Detects exact duplicate hashes within the dataset and hash leakage across splits.
    """
    if aegis_root is not None:
        dataset_root = ensure_within_root(dataset_root, root=aegis_root)
    else:
        dataset_root = dataset_root.resolve()

    allowed_exts = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
    items: list[DatasetItem] = []
    hash_to_paths: dict[str, list[tuple[str, str]]] = {}

    for split in ("train", "val", "test"):
        split_dir = dataset_root / split
        if not split_dir.is_dir():
            continue
        for label in ("normal", "anomaly"):
            label_dir = split_dir / label
            if not label_dir.is_dir():
                continue
            for file_path in sorted(label_dir.iterdir()):
                if not file_path.is_file() or file_path.suffix.lower() not in allowed_exts:
                    continue
                digest = _sha256_file(file_path)
                rel = file_path.relative_to(dataset_root).as_posix()
                items.append(
                    DatasetItem(
                        rel_path=rel,
                        split=split,
                        label=label,
                        sha256=digest,
                        file_size_bytes=file_path.stat().st_size,
                    )
                )
                hash_to_paths.setdefault(digest, []).append((split, rel))

    duplicates: list[tuple[str, str]] = []
    leakage: list[str] = []
    for digest, entries in hash_to_paths.items():
        if len(entries) > 1:
            first_rel = entries[0][1]
            for _, other_rel in entries[1:]:
                duplicates.append((first_rel, other_rel))
            splits = {s for s, _ in entries}
            if len(splits) > 1:
                leakage.append(digest)

    return DatasetManifest(
        name=name,
        version=version,
        license_name=license_name,
        items=items,
        duplicates=duplicates,
        split_leakage=sorted(leakage),
    )


def save_manifest(manifest: DatasetManifest, out_path: Path, aegis_root: Path | None = None) -> Path:
    target = ensure_within_root(out_path, root=aegis_root) if aegis_root else out_path.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(manifest.to_dict(), indent=2), encoding="utf-8")
    return target


def resolve_ground_truth_mask(
    ds_dir: Path,
    split_name: str,
    img_path: Path,
    expected_hw: tuple[int, int] | None = None,
) -> tuple[Any | None, str]:
    """Resolve and validate a ground-truth binary mask for an anomaly image.

    Supports ``<stem>.png``, ``<stem>_mask.png``, and ``<stem>_gt.png``.
    Rejects ambiguous multi-match cases, undecodable masks, and dimension mismatches.
    Returns ``(binary_uint8_mask_or_None, status)`` where status is one of:
    ``"matched"``, ``"missing"``, ``"rejected_ambiguous"``, ``"rejected_corrupt"``,
    or ``"rejected_dimension_mismatch"``.
    """
    import cv2
    import numpy as np

    gt_dir = ds_dir / "ground_truth" / split_name
    candidates = [
        gt_dir / f"{img_path.stem}.png",
        gt_dir / f"{img_path.stem}_mask.png",
        gt_dir / f"{img_path.stem}_gt.png",
    ]
    found = [p for p in candidates if p.is_file()]
    if not found:
        return None, "missing"
    if len(found) > 1:
        return None, "rejected_ambiguous"

    mask = cv2.imread(str(found[0]), cv2.IMREAD_GRAYSCALE)
    if mask is None:
        return None, "rejected_corrupt"
    if expected_hw is not None and mask.shape[:2] != expected_hw:
        return None, "rejected_dimension_mismatch"

    bin_mask = np.where(mask > 0, 255, 0).astype(np.uint8)
    return bin_mask, "matched"
