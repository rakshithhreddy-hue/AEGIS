"""Build Complete Local AEGIS Data & Inspection Image Archive (Part 10).

Creates:
- Extracted review directory: `data/exports/AEGIS_ALL_DATA_AND_INSPECTION_IMAGES/`
- Verified ZIP archive:       `data/exports/AEGIS_ALL_DATA_AND_INSPECTION_IMAGES.zip`
- CSV dataset catalogue:      `dataset_catalogue.csv`
- JSON provenance manifest:   `provenance_manifest.json`
- Licence inventory:          `LICENSE_INVENTORY.md`
- SHA-256 verification file:  `SHA256SUMS.txt`
- HTML image gallery:         `index.html` (with compact thumbnails)
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import shutil
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
EXPORTS_DIR = ROOT / "data" / "exports"
ARCHIVE_NAME = "AEGIS_ALL_DATA_AND_INSPECTION_IMAGES"
OUT_ROOT = EXPORTS_DIR / ARCHIVE_NAME
ZIP_PATH = EXPORTS_DIR / f"{ARCHIVE_NAME}.zip"

LICENSES = {
    "VisA": "CC BY 4.0 (Amazon Science, Zou et al. 2022) — Attribution required; redistribution permitted with attribution.",
    "PCBSPDefect": "CC BY 4.0 (Zenodo 23307359) — Attribution required.",
    "ParsaVictor": "HuggingFace community dataset (license:other) — Local research review only; verify upstream terms before external redistribution.",
    "keremberke": "HuggingFace pcb-defect-segmentation (CC BY 4.0 / Roboflow export) — Attribution required.",
    "Wikimedia_CHAL": "Wikimedia Commons CC0 / Public Domain / CC BY / CC BY-SA — Individual author & licence recorded in manifest.",
    "Wikimedia_SEAL": "Wikimedia Commons CC0 / Public Domain / CC BY / CC BY-SA — Individual author & licence recorded in manifest.",
    "Wikimedia_V5_Train": "Wikimedia Commons CC0 / Public Domain / CC BY / CC BY-SA — Individual author & licence recorded in manifest.",
    "Wikimedia_V6_Expansion": "Wikimedia Commons CC0 / Public Domain / CC BY / CC BY-SA — Individual author & licence recorded in manifest.",
    "Wikimedia_V6_Sealed": "Wikimedia Commons CC0 / Public Domain / CC BY / CC BY-SA — Individual author & licence recorded in manifest.",
    "HIST_01_07": "User-submitted local diagnostic inspection photographs (retained strictly locally; private project evidence).",
}


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_name(s: str) -> str:
    return "".join(c if c.isalnum() or c in ("-", "_", ".") else "_" for c in s)[:80]


def _copy_if_exists(src: Path, dst: Path) -> bool:
    if not src.is_file():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        shutil.copy2(src, dst)
    return True


def _make_thumb(src: Path, dst: Path, size: int = 200) -> bool:
    if dst.exists():
        return True
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(src) as im:
            rgb = ImageOps.contain(im.convert("RGB"), (size, size))
            rgb.save(dst, format="JPEG", quality=76, optimize=True)
        return True
    except Exception:
        return False


def main() -> int:
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    if OUT_ROOT.exists():
        shutil.rmtree(OUT_ROOT)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    thumb_dir = OUT_ROOT / "thumbnails"
    thumb_dir.mkdir(parents=True, exist_ok=True)
    manifests_dir = OUT_ROOT / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)

    # Copy all key JSON manifests into archive
    for rel_m in (
        "data/datasets/pcb_unified_manifest_v2.json",
        "data/datasets/pcb_unified_manifest_v3.json",
        "data/datasets/pcb_unified_manifest_v4.json",
        "data/datasets/pcb_unified_manifest_v5.json",
        "data/datasets/pcb_unified_manifest_v6.json",
        "data/datasets/external_challenge_v4/locked_challenge_manifest.json",
        "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json",
        "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json",
        "data/datasets/v6_real_expansion/hard_normal_manifest.json",
        "data/datasets/v6_real_defects/candidates_manifest.json",
        "data/active_learning/v4_review_queue.json",
        "data/active_learning/v5_reviewed_queue.json",
        "data/active_learning/v6_reviewed_queue.json",
        "docs/validation/complete_history/image_history_register_v3.json",
        "docs/validation/v6_milestone/v6_complete_evaluation_results.json",
    ):
        p = ROOT / rel_m
        if p.is_file():
            shutil.copy2(p, manifests_dir / p.name)

    catalogue_rows: list[dict[str, Any]] = []
    sha_lines: list[str] = []
    gallery_items: list[dict[str, str]] = []
    counts_by_src = Counter()
    counts_by_split = Counter()
    counts_by_cls = Counter()

    def _register(src_p: Path, arch_rel: str, dataset: str, split: str, defect_class: str, license_str: str, url: str = "", orig_id: str = "", add_thumb: bool = False) -> None:
        dst_p = OUT_ROOT / arch_rel
        if not _copy_if_exists(src_p, dst_p):
            return
        sha = _sha256_file(dst_p)
        sz = dst_p.stat().st_size
        catalogue_rows.append({
            "id": orig_id or dst_p.stem,
            "dataset_source": dataset,
            "split": split,
            "defect_class": defect_class,
            "archive_rel_path": arch_rel,
            "original_rel_path": src_p.relative_to(ROOT).as_posix(),
            "file_size_bytes": sz,
            "sha256": sha,
            "license": license_str,
            "source_url": url,
        })
        sha_lines.append(f"{sha}  {arch_rel}")
        counts_by_src[dataset] += 1
        counts_by_split[split] += 1
        counts_by_cls[defect_class] += 1
        if add_thumb and len(gallery_items) < 900:
            t_rel = f"thumbnails/{_safe_name(dataset)}_{_safe_name(orig_id or dst_p.stem)}.jpg"
            if _make_thumb(dst_p, OUT_ROOT / t_rel):
                gallery_items.append({
                    "id": orig_id or dst_p.stem,
                    "dataset": dataset,
                    "split": split,
                    "cls": defect_class,
                    "img": arch_rel,
                    "thumb": t_rel,
                    "lic": license_str,
                })

    # 1. Historical HIST-01..07 originals & human references
    hist_p = ROOT / "docs/validation/complete_history/image_history_register_v3.json"
    if hist_p.is_file():
        hr = json.loads(hist_p.read_text(encoding="utf-8"))
        for rec in hr.get("records", []):
            hid = rec["image_id"]
            if rec.get("assets", {}).get("original"):
                op = ROOT / rec["assets"]["original"]
                _register(op, f"historical/{hid}/original{op.suffix}", "HIST_01_07", "historical_regression", "historical", "Private user submission", orig_id=f"{hid}_orig", add_thumb=True)
            if rec.get("assets", {}).get("human_ref"):
                hp = ROOT / rec["assets"]["human_ref"]
                _register(hp, f"historical/{hid}/human_ref{hp.suffix}", "HIST_01_07", "historical_regression", "human_reference", "Private user submission", orig_id=f"{hid}_ref", add_thumb=True)

    # 2. CHAL-01..33
    chal_p = ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json"
    if chal_p.is_file():
        for r in json.loads(chal_p.read_text(encoding="utf-8")).get("records", []):
            src = ROOT / r["local_rel_path"]
            _register(src, f"external_challenges/CHAL_v4/{r['verified_category']}/{r['challenge_id']}_{_safe_name(r['original_filename'])}", "Wikimedia_CHAL", "historical_regression_chal", r["verified_category"], r["license"], r.get("source_page_url", ""), r["challenge_id"], add_thumb=True)

    # 3. SEAL-01..20
    seal_p = ROOT / "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json"
    if seal_p.is_file():
        for r in json.loads(seal_p.read_text(encoding="utf-8")).get("records", []):
            src = ROOT / r["local_rel_path"]
            _register(src, f"external_challenges/SEAL_v5/{r['verified_category']}/{r['sealed_id']}_{_safe_name(r['original_filename'])}", "Wikimedia_SEAL", "historical_regression_seal", r["verified_category"], r["license"], r.get("source_page_url", ""), r["sealed_id"], add_thumb=True)

    # 4. V6 Sealed External Challenge (V6SEAL)
    v6s_p = ROOT / "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json"
    if v6s_p.is_file():
        for r in json.loads(v6s_p.read_text(encoding="utf-8")).get("records", []):
            src = ROOT / r["local_rel_path"]
            _register(src, f"external_challenges/V6_SEALED/{r['verified_category']}/{r['v6_seal_id']}_{_safe_name(r['original_filename'])}", "Wikimedia_V6_Sealed", "sealed_external_v6", r["verified_category"], r["license"], r.get("source_page_url", ""), r["v6_seal_id"], add_thumb=True)

    # 5. V5 & V6 Wikimedia train/val expansion
    v6m_p = ROOT / "data/datasets/pcb_unified_manifest_v6.json"
    if v6m_p.is_file():
        m6 = json.loads(v6m_p.read_text(encoding="utf-8"))
        for r in m6.get("v5_wikimedia_train_records", []):
            src = ROOT / r["local_rel_path"]
            _register(src, f"wikimedia_train/v5/{r['verified_category']}/{src.name}", "Wikimedia_V5_Train", "train", r["verified_category"], r["license"], r.get("source_page_url", ""), r.get("id", src.stem), add_thumb=True)
        for r in m6.get("v6_hard_normal_records", []):
            src = ROOT / r["local_rel_path"]
            _register(src, f"wikimedia_train/v6_hard_normal/{r['split']}/{src.name}", "Wikimedia_V6_Expansion", r["split"], "normal", r["license"], r.get("source_page_url", ""), r.get("id", src.stem), add_thumb=True)
        for r in m6.get("v6_defect_train_records", []):
            src = ROOT / r["local_rel_path"]
            _register(src, f"wikimedia_train/v6_defects/{r['split']}/{r['verified_category']}/{src.name}", "Wikimedia_V6_Expansion", r["split"], r["verified_category"], r["license"], r.get("source_page_url", ""), r.get("id", src.stem), add_thumb=True)

        # 6. Core benchmark datasets: PCBSPDefect, ParsaVictor, keremberke, VisA PCB1-4 + masks
        print("Copying core benchmark datasets into organised review directory...", flush=True)
        for r in m6.get("pcbsp_records", []):
            src = ROOT / r["rel_path"]
            _register(src, f"datasets/PCBSPDefect/{r['split']}/{r['unified_class']}/{src.name}", "PCBSPDefect", r["split"], r["unified_class"], "CC BY 4.0", r.get("source_url", ""))
        for r in m6.get("solder_9cls_records", []):
            src = ROOT / r["rel_path"]
            cls0 = r["boxes"][0]["class_name"] if r.get("boxes") else "unlabeled"
            _register(src, f"datasets/ParsaVictor/{r['split']}/{cls0}/{src.name}", "ParsaVictor", r["split"], cls0, "HF license:other (local review)")
        for r in m6.get("pcb_defect_seg_records", []):
            src = ROOT / r["rel_path"]
            cls0 = r["categories"][0] if r.get("categories") else "normal"
            _register(src, f"datasets/keremberke/{r['split']}/{cls0}/{src.name}", "keremberke", r["split"], cls0, "CC BY 4.0", r.get("source_url", ""))
        for r in m6.get("visa_anomaly_records", []):
            src = ROOT / r["rel_path"]
            vcat = r["dataset"].replace("/", "_")
            _register(src, f"datasets/VisA_anomalies/{vcat}/{r['split']}/{r['unified_class']}/{src.name}", "VisA", r["split"], r["unified_class"], "CC BY 4.0")
            if r.get("mask_rel_path"):
                mp = ROOT / r["mask_rel_path"]
                _register(mp, f"datasets/VisA_anomalies/{vcat}/{r['split']}/{r['unified_class']}_masks/{mp.name}", "VisA", f"{r['split']}_mask", r["unified_class"], "CC BY 4.0")
        # VisA prepared splits (normals + test anomalies + ground_truth)
        for vcat in ("visa_pcb1", "visa_pcb2", "visa_pcb3", "visa_pcb4"):
            vdir = ROOT / "data" / "datasets" / vcat
            if not vdir.is_dir():
                continue
            for f in sorted(vdir.rglob("*")):
                if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png"):
                    rel_sub = f.relative_to(vdir).as_posix()
                    sp = rel_sub.split("/")[0]
                    lbl = "mask" if sp == "ground_truth" else (rel_sub.split("/")[1] if len(rel_sub.split("/")) > 1 else "unknown")
                    _register(f, f"datasets/VisA_prepared/{vcat}/{rel_sub}", "VisA", f"visa_{sp}", lbl, "CC BY 4.0")

        # VisA bent-pin evaluation directory
        vb_dir = ROOT / "data" / "datasets" / "visa_bent_eval"
        if vb_dir.is_dir():
            for f in sorted(vb_dir.rglob("*")):
                if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png"):
                    rel_sub = f.relative_to(vb_dir).as_posix()
                    lbl = "mask" if "masks" in rel_sub else "bent_pin"
                    _register(f, f"datasets/VisA_bent_eval/{rel_sub}", "VisA", "bent_eval", lbl, "CC BY 4.0")

    # 6b. V6 False-Positive / False-Negative / Misclassified Error Galleries
    v6_eval_p = ROOT / "docs/validation/v6_milestone/v6_complete_evaluation_results.json"
    if v6_eval_p.is_file():
        v6_eval = json.loads(v6_eval_p.read_text(encoding="utf-8"))
        for err in v6_eval.get("error_gallery", []):
            dom = err["domain"]
            eid = err["id"]
            verd = _safe_name(err["verdict"])
            for asset_k, rel_a in err.get("assets", {}).items():
                ap = ROOT / rel_a
                _register(
                    ap,
                    f"galleries/fp_fn_v6/{dom}_{verd}/{eid}_{asset_k}{ap.suffix}",
                    f"Gallery_V6_{verd}",
                    f"error_gallery_{dom.lower()}",
                    err.get("gt", "unknown"),
                    "Derived AEGIS inspection evidence",
                    orig_id=f"{eid}_{asset_k}",
                    add_thumb=(asset_k in ("orig", "v6")),
                )

    # 7. Save CSV catalogue, JSON provenance manifest, LICENSE_INVENTORY.md, SHA256SUMS.txt
    cat_csv = OUT_ROOT / "dataset_catalogue.csv"
    with cat_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "dataset_source", "split", "defect_class", "archive_rel_path", "original_rel_path", "file_size_bytes", "sha256", "license", "source_url"])
        w.writeheader()
        w.writerows(catalogue_rows)

    prov_json = OUT_ROOT / "provenance_manifest.json"
    summary = {
        "archive_name": ARCHIVE_NAME,
        "generated_at": datetime.now(UTC).isoformat(),
        "total_files_archived": len(catalogue_rows),
        "total_bytes_uncompressed": sum(r["file_size_bytes"] for r in catalogue_rows),
        "counts_by_source": dict(sorted(counts_by_src.items())),
        "counts_by_split": dict(sorted(counts_by_split.items())),
        "counts_by_defect_class": dict(sorted(counts_by_cls.items())),
        "licenses": LICENSES,
        "exclusions": [
            "EPID (Enfield PCB Inspection Dataset, ~946 MB): not downloaded locally due to resource constraints; obtain directly from Zenodo record for academic use.",
            "Original VisA_20220922.tar (1.93 GB raw tar) omitted from ZIP to avoid duplication; prepared VisA PCB1-4 images & pixel ground-truth masks are included.",
        ],
    }
    prov_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (OUT_ROOT / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    lic_md = ["# AEGIS Complete Data Archive — Licence & Provenance Inventory\n"]
    for k, v in LICENSES.items():
        lic_md.append(f"- **{k}**: {v}")
    lic_md.append("\n## Exclusions\n")
    for ex in summary["exclusions"]:
        lic_md.append(f"- {ex}")
    (OUT_ROOT / "LICENSE_INVENTORY.md").write_text("\n".join(lic_md) + "\n", encoding="utf-8")

    # 8. HTML thumbnail gallery with offline source & category filters
    unique_srcs = sorted({g["dataset"] for g in gallery_items})
    unique_clss = sorted({g["cls"] for g in gallery_items})
    src_opts = "".join(f"<option value='{html.escape(s)}'>{html.escape(s)}</option>" for s in unique_srcs)
    cls_opts = "".join(f"<option value='{html.escape(c)}'>{html.escape(c)}</option>" for c in unique_clss)
    cards = "".join(
        f"<div class='c' data-src='{html.escape(g['dataset'])}' data-cls='{html.escape(g['cls'])}' data-id='{html.escape(g['id'].lower())}'>"
        f"<a href='{html.escape(g['img'])}'><img loading='lazy' src='{html.escape(g['thumb'])}' /></a>"
        f"<div class='t'><strong>{html.escape(g['id'])}</strong> [{html.escape(g['cls'])}]<br/>{html.escape(g['dataset'])} · {html.escape(g['split'])}</div></div>"
        for g in gallery_items
    )
    gal_html = f"""<!doctype html><html><head><meta charset='utf-8'/><title>AEGIS Complete Data Gallery</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;background:#0f172a;color:#e2e8f0;margin:16px;}}
.bar{{display:flex;gap:10px;flex-wrap:wrap;margin:12px 0;background:#1e293b;padding:10px;border-radius:6px;}}
select,input{{background:#0f172a;color:#e2e8f0;border:1px solid #475569;padding:6px 8px;border-radius:4px;}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,1fr));gap:10px;}}
.c{{background:#1e293b;border:1px solid #334155;border-radius:6px;padding:6px;font-size:11px;}}
.c img{{width:100%;height:130px;object-fit:contain;background:#020617;border-radius:3px;}}
.t{{margin-top:4px;line-height:1.25;}}</style></head><body>
<h1>AEGIS — Complete Data &amp; Inspection Image Review Gallery</h1>
<p>Total archived files: <strong>{len(catalogue_rows):,}</strong> · Uncompressed: <strong>{summary['total_bytes_uncompressed']/1e6:.1f} MB</strong> · Showing {len(gallery_items)} representative thumbnails (Historical + CHAL + SEAL + V6SEAL + Wikimedia expansion + V6 FP/FN galleries). Full index in <code>dataset_catalogue.csv</code>.</p>
<div class='bar'>
  <label>Source: <select id='fs' onchange='flt()'><option value=''>All sources</option>{src_opts}</select></label>
  <label>Category: <select id='fc' onchange='flt()'><option value=''>All categories</option>{cls_opts}</select></label>
  <label>Search ID: <input id='fq' oninput='flt()' placeholder='e.g. SEAL-07, V6DF'/></label>
  <span id='cnt'></span>
</div>
<div class='g' id='grid'>{cards}</div>
<script>function flt(){{const s=fs.value,c=fc.value,q=fq.value.toLowerCase();let n=0;for(const el of document.querySelectorAll('.c')){{const ok=(!s||el.dataset.src===s)&&(!c||el.dataset.cls===c)&&(!q||el.dataset.id.includes(q));el.style.display=ok?'':'none';if(ok)n++;}}cnt.textContent=n+' shown';}}flt();</script>
</body></html>"""
    (OUT_ROOT / "index.html").write_text(gal_html, encoding="utf-8")

    # 9. Build & verify ZIP archive (stored without re-compressing JPEGs/PNGs for speed & fidelity!)
    print(f"Creating ZIP archive: {ZIP_PATH} ...", flush=True)
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_STORED) as zf:
        for dirpath, _, filenames in os.walk(OUT_ROOT):
            for fn in sorted(filenames):
                fp = Path(dirpath) / fn
                zf.write(fp, fp.relative_to(EXPORTS_DIR).as_posix())

    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        bad = zf.testzip()
        zcount = len(zf.namelist())
    assert bad is None, f"ZIP integrity failed at {bad}"

    meta_out = {
        **summary,
        "zip_path": str(ZIP_PATH),
        "zip_size_bytes": ZIP_PATH.stat().st_size,
        "zip_entry_count": zcount,
        "zip_integrity_ok": True,
        "zip_sha256": _sha256_file(ZIP_PATH),
        "extracted_review_dir": str(OUT_ROOT),
    }
    (EXPORTS_DIR / "archive_index_summary.json").write_text(json.dumps(meta_out, indent=2), encoding="utf-8")
    print("=" * 72)
    print("AEGIS COMPLETE DATA ARCHIVE VERIFIED")
    print(f"  ZIP ARCHIVE   : {ZIP_PATH}")
    print(f"  EXTRACTED DIR : {OUT_ROOT}")
    print(f"  GALLERY HTML  : {OUT_ROOT / 'index.html'}")
    print(f"  SIZE          : {meta_out['zip_size_bytes']/1e6:.1f} MB ({meta_out['total_bytes_uncompressed']/1e6:.1f} MB uncompressed)")
    print(f"  ENTRIES       : {zcount:,} (integrity=OK)")
    print(f"  ZIP SHA-256   : {meta_out['zip_sha256']}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
