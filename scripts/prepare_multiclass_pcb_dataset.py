"""Download, verify, deduplicate, and partition genuine public PCB defect datasets."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend" / "src"))

from prepare_visa_pcb1 import safe_extract_visa_category

import csv

CACHE_DL = ROOT / ".cache" / "downloads"
CACHE_DL.mkdir(parents=True, exist_ok=True)
DS_ROOT = ROOT / "data" / "datasets"

HIST_IMAGES = [
    ("HIST-01", ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img1_media_1798424788818_e1e5d3c0.jpg"),
    ("HIST-02", ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img2_media_1798424805120_2983f1c2.jpg"),
    ("HIST-03", ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img3_media_1798424809727_9e16871f.jpg"),
    ("HIST-04", ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img4_media_1798424813070_42d66088.jpg"),
    ("HIST-05", ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals" / "img5_media_1798424817008_30d56e03.jpg"),
    ("HIST-06", ROOT / "data" / "uploads" / "8121608aa61a4b468ab94f3db2c944b1.jpg"),
    ("HIST-07", ROOT / "data" / "uploads" / "b8f556d6929d47259e5b039fa0aab9cd.jpg"),
]

SOLDER_CLASSES = [
    "insufficient_solder",
    "excess_solder",
    "solder_bridge",
    "solder_void",
    "missing_component",
    "shifted_component",
    "burn",
    "physical_damage",
    "oxidation",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _dhash(path: Path) -> int:
    with Image.open(path) as im:
        gray = np.asarray(im.convert("L").resize((9, 8), Image.Resampling.BILINEAR), dtype=np.int16)
    diff = gray[:, 1:] > gray[:, :-1]
    val = 0
    for bit in diff.ravel():
        val = (val << 1) | int(bool(bit))
    return val


def _hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _download(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "AEGIS-Dataset-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, tmp.open("wb") as out:
        shutil.copyfileobj(r, out, length=1024 * 1024)
    tmp.replace(dest)
    return dest


def prepare_keremberke_seg(hist_hashes: dict[str, tuple[str, int]]) -> dict[str, Any]:
    out_dir = DS_ROOT / "pcb_defect_seg"
    out_dir.mkdir(parents=True, exist_ok=True)
    records = []
    for sp_remote, sp_local in [("train", "train"), ("valid", "val"), ("test", "test")]:
        zp = _download(
            f"https://huggingface.co/datasets/keremberke/pcb-defect-segmentation/resolve/main/data/{sp_remote}.zip",
            CACHE_DL / f"keremberke_{sp_remote}.zip",
        )
        sp_dir = out_dir / sp_local
        if not (sp_dir / "_annotations.coco.json").exists():
            with zipfile.ZipFile(zp, "r") as zf:
                zf.extractall(sp_dir)
        ann_file = sp_dir / "_annotations.coco.json"
        if ann_file.exists():
            coco = json.loads(ann_file.read_text(encoding="utf-8"))
            cats = {c["id"]: c["name"] for c in coco.get("categories", [])}
            anns_by_img: dict[int, list[dict[str, Any]]] = {}
            for a in coco.get("annotations", []):
                anns_by_img.setdefault(a["image_id"], []).append(a)
            for im_info in coco.get("images", []):
                img_p = sp_dir / im_info["file_name"]
                if not img_p.exists():
                    continue
                sha = _sha256_file(img_p)
                dh = _dhash(img_p)
                leaked = any(
                    sha == h_sha or _hamming(dh, h_dh) <= 5
                    for h_sha, h_dh in hist_hashes.values()
                )
                labels = sorted({cats.get(a["category_id"], "unknown") for a in anns_by_img.get(im_info["id"], [])})
                records.append({
                    "dataset": "keremberke/pcb-defect-segmentation",
                    "source_url": "https://huggingface.co/datasets/keremberke/pcb-defect-segmentation",
                    "license": "CC BY 4.0",
                    "split": "quarantined_leakage" if leaked else sp_local,
                    "rel_path": img_p.relative_to(ROOT).as_posix(),
                    "resolution": f"{im_info.get('width')}x{im_info.get('height')}",
                    "categories": labels,
                    "annotation_count": len(anns_by_img.get(im_info["id"], [])),
                    "sha256": sha,
                    "dhash": f"{dh:016x}",
                })
    return {"dataset": "pcb_defect_seg", "count": len(records), "records": records}


def prepare_parsavictor_solder(hist_hashes: dict[str, tuple[str, int]]) -> dict[str, Any]:
    out_dir = DS_ROOT / "pcb_solder_9cls"
    out_dir.mkdir(parents=True, exist_ok=True)
    zp = _download(
        "https://huggingface.co/datasets/ParsaVictor/pcb-solder-defect-detection/resolve/main/images_and_labels.zip",
        CACHE_DL / "parsavictor_solder_9cls.zip",
    )
    if not (out_dir / "final_solder" / "images").exists():
        with zipfile.ZipFile(zp, "r") as zf:
            zf.extractall(out_dir)

    base_dir = out_dir / "final_solder" if (out_dir / "final_solder").exists() else out_dir
    records = []
    seen_split_dhashes: dict[str, str] = {}
    for sp in ("train", "val", "test"):
        img_dir = base_dir / "images" / sp
        lbl_dir = base_dir / "labels" / sp
        if not img_dir.exists():
            continue
        for img_p in sorted(img_dir.iterdir()):
            if not img_p.is_file() or img_p.suffix.lower() not in (".jpg", ".jpeg", ".png", ".bmp"):
                continue
            sha = _sha256_file(img_p)
            dh = _dhash(img_p)
            leaked_hist = any(
                sha == h_sha or _hamming(dh, h_dh) <= 5
                for h_sha, h_dh in hist_hashes.values()
            )
            eff_split = sp
            if leaked_hist:
                eff_split = "quarantined_leakage_hist"
            else:
                # Cross-split dedup by SHA/dHash
                prior = seen_split_dhashes.get(sha)
                if prior is not None and prior != sp:
                    eff_split = f"quarantined_cross_split_from_{prior}"
                else:
                    seen_split_dhashes[sha] = sp

            lbl_p = lbl_dir / f"{img_p.stem}.txt"
            boxes = []
            cls_names = set()
            if lbl_p.exists():
                for line in lbl_p.read_text(encoding="utf-8").splitlines():
                    parts = line.strip().split()
                    if len(parts) >= 5:
                        cid = int(float(parts[0]))
                        cname = SOLDER_CLASSES[cid] if 0 <= cid < len(SOLDER_CLASSES) else f"class_{cid}"
                        cls_names.add(cname)
                        boxes.append({
                            "class_id": cid,
                            "class_name": cname,
                            "xc": float(parts[1]),
                            "yc": float(parts[2]),
                            "w": float(parts[3]),
                            "h": float(parts[4]),
                        })
            with Image.open(img_p) as im:
                w, h = im.size
            records.append({
                "dataset": "ParsaVictor/pcb-solder-defect-detection",
                "source_url": "https://huggingface.co/datasets/ParsaVictor/pcb-solder-defect-detection",
                "license": "Research / educational / internal engineering use",
                "split": eff_split,
                "rel_path": img_p.relative_to(ROOT).as_posix(),
                "resolution": f"{w}x{h}",
                "categories": sorted(cls_names),
                "boxes": boxes,
                "sha256": sha,
                "dhash": f"{dh:016x}",
            })
    return {"dataset": "pcb_solder_9cls", "count": len(records), "records": records}


def _build_visa_subset(raw_dir: Path, out_dir: Path, category: str) -> None:
    split_csv = raw_dir / "split_csv" / "1cls.csv"
    train_n, test_n, test_a = [], [], []
    with split_csv.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("object") != category:
                continue
            sp = row.get("split", "").strip().lower()
            lb = row.get("label", "").strip().lower()
            if sp == "train" and lb == "normal":
                train_n.append(row)
            elif sp == "test" and lb == "normal":
                test_n.append(row)
            elif sp == "test" and lb == "anomaly":
                test_a.append(row)
    train_n.sort(key=lambda r: r.get("image", ""))
    test_n.sort(key=lambda r: r.get("image", ""))
    test_a.sort(key=lambda r: r.get("image", ""))

    plan = [
        ("train/normal", train_n[:40], False),
        ("val/normal", test_n[:20], False),
        ("val/anomaly", test_a[:20], True),
        ("test/normal", test_n[20:50], False),
        ("test/anomaly", test_a[20:50], True),
    ]
    for sub, rows, copy_mask in plan:
        dst_dir = out_dir / sub
        dst_dir.mkdir(parents=True, exist_ok=True)
        for row in rows:
            src = raw_dir / row["image"]
            if src.exists():
                shutil.copy2(src, dst_dir / src.name)
            if copy_mask and row.get("mask"):
                msrc = raw_dir / row["mask"]
                if msrc.exists():
                    gt_dir = out_dir / "ground_truth" / sub.split("/")[0]
                    gt_dir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(msrc, gt_dir / msrc.name)


def main() -> int:
    hist_hashes = {hid: (_sha256_file(p), _dhash(p)) for hid, p in HIST_IMAGES if p.exists()}
    print(f"Computed SHA-256 + dHash for {len(hist_hashes)} historical images.", flush=True)

    # Extract VisA pcb3 & pcb4 on disk (CC BY 4.0)
    tar_path = DS_ROOT / "VisA_20220922.tar"
    if tar_path.exists():
        for cat in ("pcb3", "pcb4"):
            raw_dir = DS_ROOT / f"visa_{cat}_raw"
            out_dir = DS_ROOT / f"visa_{cat}"
            if not (out_dir / "train" / "normal").exists():
                print(f"Extracting VisA {cat}...", flush=True)
                safe_extract_visa_category(tar_path, raw_dir, ROOT, category=cat)
                _build_visa_subset(raw_dir, out_dir, cat)

    print("Downloading & indexing keremberke/pcb-defect-segmentation (CC BY 4.0)...", flush=True)
    seg_info = prepare_keremberke_seg(hist_hashes)
    print(f"  keremberke count: {seg_info['count']}", flush=True)

    print("Downloading & indexing ParsaVictor/pcb-solder-defect-detection...", flush=True)
    solder_info = prepare_parsavictor_solder(hist_hashes)
    print(f"  ParsaVictor count: {solder_info['count']}", flush=True)

    # Summarize splits & quarantine counts
    split_counts: dict[str, int] = {}
    class_counts: dict[str, dict[str, int]] = {}
    for rec in solder_info["records"] + seg_info["records"]:
        sp = rec["split"]
        split_counts[sp] = split_counts.get(sp, 0) + 1
        for c in rec["categories"]:
            class_counts.setdefault(sp, {})[c] = class_counts.get(sp, {}).get(c, 0) + 1

    manifest = {
        "historical_diagnostic_hashes": {k: {"sha256": v[0], "dhash": f"{v[1]:016x}"} for k, v in hist_hashes.items()},
        "split_counts": split_counts,
        "class_counts_by_split": class_counts,
        "solder_9cls_records": solder_info["records"],
        "pcb_defect_seg_records": seg_info["records"],
    }
    manifest_path = DS_ROOT / "pcb_unified_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("Split summary:", split_counts, flush=True)
    print("Class summary (train):", class_counts.get("train", {}), flush=True)
    print("Saved manifest:", manifest_path, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
