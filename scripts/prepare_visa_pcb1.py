"""Safely extract and adapt the user-provided official VisA archive (PCB1 only).

Rules:
- Never downloads anything.
- Keeps the original VisA_20220922.tar intact inside data/datasets/.
- Confines all extracted and derived files strictly inside F:\\ENGINEERING PROJECTS\\AEGIS.
- Rejects path-traversal tar entries and verifies image/mask pairing & dimensions.
- Splits official 1-class `train`/`test` deterministically without cross-split leakage.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import tarfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from aegis.core.config import get_settings
from aegis.core.paths import ensure_within_root
from aegis.engines.datasets import build_dataset_manifest, save_manifest

OFFICIAL_SOURCE_URL = "https://amazon-visual-anomaly.s3.us-west-2.amazonaws.com/VisA_20220922.tar"
OFFICIAL_REGISTRY_URL = "https://registry.opendata.aws/visa/"
OFFICIAL_REPO_URL = "https://github.com/amazon-science/spot-diff"
CITATION = (
    "Zou, Y., Jeong, J., Pemula, L., Zhang, D., & Dabeer, O. (2022). "
    "SPot-the-Difference Self-Supervised Pre-training for Anomaly Detection and Segmentation. "
    "ECCV 2022."
)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_extract_visa_category(
    archive_path: Path,
    raw_dir: Path,
    aegis_root: Path,
    category: str = "pcb1",
) -> dict[str, Any]:
    """Extract only LICENSE-DATASET, split_csv/1cls.csv, and <category>/* safely."""
    cat = category.strip()
    if not cat or "/" in cat or "\\" in cat or ".." in cat:
        raise ValueError(f"Invalid VisA category: {category!r}")
    safe_archive = ensure_within_root(archive_path, root=aegis_root)
    safe_raw = ensure_within_root(raw_dir, root=aegis_root)
    safe_raw.mkdir(parents=True, exist_ok=True)

    extracted = 0
    skipped_existing = 0
    total_bytes = 0

    with tarfile.open(safe_archive, "r:*") as tf:
        for member in tf.getmembers():
            norm = member.name.replace("\\", "/").lstrip("./")
            if not (
                norm == "LICENSE-DATASET"
                or norm == "split_csv/1cls.csv"
                or norm == cat
                or norm.startswith(f"{cat}/")
            ):
                continue
            parts = Path(norm).parts
            if norm.startswith("/") or ".." in parts:
                raise ValueError(f"Unsafe tar entry rejected: {member.name}")
            if member.issym() or member.islnk():
                raise ValueError(f"Symlink/hardlink tar entry rejected: {member.name}")

            target = ensure_within_root(safe_raw / norm, root=safe_raw)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                continue
            if target.exists() and target.stat().st_size == member.size:
                skipped_existing += 1
                total_bytes += member.size
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted += 1
            total_bytes += member.size

    return {
        "category": cat,
        "raw_dir": str(safe_raw),
        "extracted_files": extracted,
        "skipped_existing_files": skipped_existing,
        "total_bytes": total_bytes,
    }


def safe_extract_pcb1(archive_path: Path, raw_dir: Path, aegis_root: Path) -> dict[str, Any]:
    """Backwards-compatible wrapper for PCB1 extraction."""
    return safe_extract_visa_category(archive_path, raw_dir, aegis_root, category="pcb1")


def build_visa_pcb1_subset(
    raw_dir: Path,
    out_dir: Path,
    aegis_root: Path,
    archive_path: Path | None = None,
    archive_sha256: str = "",
    max_train_normal: int = 40,
    val_normal_count: int = 20,
    val_anomaly_count: int = 20,
    test_normal_count: int = 30,
    test_anomaly_count: int = 30,
) -> dict[str, Any]:
    """Adapt extracted raw VisA PCB1 into AEGIS train/val/test + ground_truth layout."""
    safe_raw = ensure_within_root(raw_dir, root=aegis_root)
    safe_out = ensure_within_root(out_dir, root=aegis_root)
    split_csv = safe_raw / "split_csv" / "1cls.csv"
    if not split_csv.is_file():
        raise FileNotFoundError(f"Missing official split CSV: {split_csv}")

    train_normals: list[dict[str, str]] = []
    test_normals: list[dict[str, str]] = []
    test_anomalies: list[dict[str, str]] = []

    with split_csv.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            if row.get("object") != "pcb1":
                continue
            split = row.get("split", "").strip().lower()
            label = row.get("label", "").strip().lower()
            if split == "train" and label == "normal":
                train_normals.append(row)
            elif split == "test" and label == "normal":
                test_normals.append(row)
            elif split == "test" and label == "anomaly":
                test_anomalies.append(row)

    # Deterministic order for reproducibility
    train_normals.sort(key=lambda r: r.get("image", ""))
    test_normals.sort(key=lambda r: r.get("image", ""))
    test_anomalies.sort(key=lambda r: r.get("image", ""))

    # Partition official test split strictly into disjoint val and held-out test sets.
    selected_train = train_normals[:max_train_normal]
    selected_val_n = test_normals[:val_normal_count]
    selected_test_n = test_normals[val_normal_count : val_normal_count + test_normal_count]
    selected_val_a = test_anomalies[:val_anomaly_count]
    selected_test_a = test_anomalies[val_anomaly_count : val_anomaly_count + test_anomaly_count]

    missing_masks: list[str] = []
    dim_mismatches: list[str] = []
    corrupt_images: list[str] = []
    copied = {"train_normal": 0, "val_normal": 0, "val_anomaly": 0, "test_normal": 0, "test_anomaly": 0, "masks": 0}

    def _copy_entry(row: dict[str, str], split: str, label: str, bucket: str) -> None:
        img_rel = row["image"].replace("\\", "/").lstrip("./")
        src_img = ensure_within_root(safe_raw / img_rel, root=safe_raw)
        if not src_img.is_file():
            corrupt_images.append(f"missing:{img_rel}")
            return
        img_arr = cv2.imread(str(src_img), cv2.IMREAD_COLOR)
        if img_arr is None:
            corrupt_images.append(f"decode_failed:{img_rel}")
            return
        ih, iw = img_arr.shape[:2]

        dst_dir = ensure_within_root(safe_out / split / label, root=safe_out)
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst_img = dst_dir / f"{src_img.stem}{src_img.suffix.lower()}"
        if not dst_img.exists():
            shutil.copy2(src_img, dst_img)
        copied[bucket] += 1

        if label == "anomaly":
            mask_rel = (row.get("mask") or "").replace("\\", "/").lstrip("./")
            if not mask_rel:
                missing_masks.append(img_rel)
                return
            src_mask = ensure_within_root(safe_raw / mask_rel, root=safe_raw)
            if not src_mask.is_file():
                missing_masks.append(mask_rel)
                return
            mask_arr = cv2.imread(str(src_mask), cv2.IMREAD_GRAYSCALE)
            if mask_arr is None:
                corrupt_images.append(f"mask_decode_failed:{mask_rel}")
                return
            if mask_arr.shape[:2] != (ih, iw):
                dim_mismatches.append(f"{img_rel}:{iw}x{ih}!={mask_arr.shape[1]}x{mask_arr.shape[0]}")
                return
            # Convert VisA integer class mask (>0 anomalous) to clean 0/255 binary PNG.
            bin_mask = np.where(mask_arr > 0, 255, 0).astype(np.uint8)
            gt_dir = ensure_within_root(safe_out / "ground_truth" / split, root=safe_out)
            gt_dir.mkdir(parents=True, exist_ok=True)
            dst_mask = gt_dir / f"{src_img.stem}.png"
            if not dst_mask.exists():
                cv2.imwrite(str(dst_mask), bin_mask)
            copied["masks"] += 1

    for r in selected_train:
        _copy_entry(r, "train", "normal", "train_normal")
    for r in selected_val_n:
        _copy_entry(r, "val", "normal", "val_normal")
    for r in selected_val_a:
        _copy_entry(r, "val", "anomaly", "val_anomaly")
    for r in selected_test_n:
        _copy_entry(r, "test", "normal", "test_normal")
    for r in selected_test_a:
        _copy_entry(r, "test", "anomaly", "test_anomaly")

    manifest = build_dataset_manifest(
        safe_out,
        name="visa_pcb1",
        version="VisA_20220922",
        license_name="CC BY 4.0",
        aegis_root=aegis_root,
    )
    save_manifest(manifest, safe_out / "manifest_aegis.json", aegis_root=aegis_root)

    provenance = {
        "dataset": "VisA",
        "category": "pcb1",
        "archive_identity": "VisA_20220922.tar",
        "official_source_url": OFFICIAL_SOURCE_URL,
        "official_registry_url": OFFICIAL_REGISTRY_URL,
        "official_repo_url": OFFICIAL_REPO_URL,
        "license": "CC BY 4.0",
        "citation": CITATION,
        "local_archive_path": str(archive_path) if archive_path else "",
        "archive_sha256": archive_sha256,
        "extracted_at_utc": datetime.now(UTC).isoformat(),
        "raw_split_totals": {
            "train_normal": len(train_normals),
            "test_normal": len(test_normals),
            "test_anomaly": len(test_anomalies),
        },
        "subset_counts": copied,
        "missing_masks": missing_masks,
        "dimension_mismatches": dim_mismatches,
        "corrupt_images": corrupt_images,
        "duplicate_count": len(manifest.duplicates),
        "leakage_hash_count": len(manifest.split_leakage),
    }
    prov_path = ensure_within_root(safe_out / "provenance.json", root=aegis_root)
    prov_path.write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return provenance


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract and adapt local VisA PCB1 dataset")
    parser.add_argument("--archive", default=r"F:\ENGINEERING PROJECTS\AEGIS\data\datasets\VisA_20220922.tar")
    parser.add_argument("--raw-dir", default=r"F:\ENGINEERING PROJECTS\AEGIS\data\datasets\visa_pcb1_raw")
    parser.add_argument("--out-dir", default=r"F:\ENGINEERING PROJECTS\AEGIS\data\datasets\visa_pcb1")
    parser.add_argument("--archive-sha256", default="")
    args = parser.parse_args()

    settings = get_settings()
    archive_path = Path(args.archive)
    ext_info = safe_extract_pcb1(archive_path, Path(args.raw_dir), settings.root)
    sha = args.archive_sha256 or _sha256_file(archive_path)
    prov = build_visa_pcb1_subset(
        Path(args.raw_dir),
        Path(args.out_dir),
        settings.root,
        archive_path=archive_path,
        archive_sha256=sha,
    )
    print(json.dumps({"extraction": ext_info, "provenance": prov}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
