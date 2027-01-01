"""Collect genuine real-world defective PCB photos via strict `intitle:` Wikimedia Commons queries.

Using `intitle:` guarantees the filename itself refers to a PCB/component defect (eliminating false
full-text hits like wildfires, hares, or soldiers). Open-license only, SHA-256 + dHash dedup against ALL
existing AEGIS datasets, contact sheet generated for mandatory visual audit.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "datasets" / "v6_real_defects_intitle"
RAW_DIR = OUT_DIR / "raw"
SHEETS_DIR = OUT_DIR / "sheets"

USER_AGENT = "AEGIS-SpatialIntelligence-Research/1.0 (educational PCB defect benchmark)"
ALLOWED_LICENSE_RE = re.compile(
    r"(cc0|public domain|pd-|cc by|cc-by|creative commons attribution|fal|free art)", re.IGNORECASE
)
BAD_TITLE_RE = re.compile(
    r"(svg|diagram|schematic|chart|graph|logo|icon|drawing|poster|advert|war|army|soldier|ukraine|fire\b)",
    re.IGNORECASE,
)

INTITLE_QUERIES: list[tuple[str, str]] = [
    ("intitle:bulging capacitor", "physical_damage"),
    ("intitle:swollen capacitor", "physical_damage"),
    ("intitle:blown capacitor", "physical_damage"),
    ("intitle:bad capacitor", "physical_damage"),
    ("intitle:leaking capacitor", "oxidation"),
    ("intitle:burnt capacitor", "burn"),
    ("intitle:burnt resistor", "burn"),
    ("intitle:burned resistor", "burn"),
    ("intitle:burnt pcb", "burn"),
    ("intitle:burned pcb", "burn"),
    ("intitle:corroded pcb", "oxidation"),
    ("intitle:corrosion pcb", "oxidation"),
    ("intitle:battery leak pcb", "oxidation"),
    ("intitle:cold solder", "insufficient_solder"),
    ("intitle:solder bridge", "solder_bridge"),
    ("intitle:cracked solder", "insufficient_solder"),
    ("intitle:bent pins", "physical_damage"),
    ("intitle:damaged pcb", "physical_damage"),
    ("intitle:tombstone smd", "shifted_component"),
    ("intitle:exploded capacitor", "burn"),
]


def _api_get(params: dict[str, str]) -> dict[str, Any]:
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({**params, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _download_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as resp:
        return resp.read()


def _dhash(img: Image.Image) -> str:
    g = img.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    px = list(g.get_flattened_data())
    bits = 0
    for r in range(8):
        row = px[r * 9 : (r + 1) * 9]
        for c in range(8):
            bits = (bits << 1) | (1 if row[c] > row[c + 1] else 0)
    return f"{bits:016x}"


def _hamming(h1: str, h2: str) -> int:
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except Exception:
        return 64


def _load_existing_hashes() -> tuple[set[str], list[str]]:
    shas: set[str] = set()
    dhashes: list[str] = []
    for rel in (
        "data/datasets/external_challenge_v4/locked_challenge_manifest.json",
        "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json",
        "data/datasets/v6_real_expansion/hard_normal_manifest.json",
        "data/datasets/pcb_unified_manifest_v5.json",
    ):
        p = ROOT / rel
        if not p.is_file():
            continue
        obj = json.loads(p.read_text(encoding="utf-8"))
        for key in ("records", "v5_wikimedia_train_records"):
            for r in obj.get(key, []):
                if r.get("sha256"):
                    shas.add(r["sha256"])
                if r.get("dhash"):
                    dhashes.append(r["dhash"])
    return shas, dhashes


def _refine_hint(title: str, default_hint: str) -> str:
    t = title.lower()
    if "bridge" in t:
        return "solder_bridge"
    if any(k in t for k in ("burnt", "burned", "fried", "charred", "exploded", "smoke")):
        return "burn"
    if any(k in t for k in ("corrod", "corrosion", "oxid", "battery")):
        return "oxidation"
    if any(k in t for k in ("cold", "cracked", "dry", "insufficient", "bad solder")):
        return "insufficient_solder"
    if "tombstone" in t:
        return "shifted_component"
    return default_hint


def _make_contact_sheet(records: list[dict[str, Any]], out_p: Path) -> None:
    if not records:
        return
    cols = 6
    cw, ch = 260, 210
    rows = (len(records) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * cw, rows * ch), (18, 22, 30))
    draw = ImageDraw.Draw(canvas)
    for i, r in enumerate(records):
        rx = (i % cols) * cw
        ry = (i // cols) * ch
        with Image.open(ROOT / r["local_rel_path"]) as im:
            th = ImageOps.contain(im.convert("RGB"), (cw - 8, ch - 26))
        canvas.paste(th, (rx + (cw - th.width) // 2, ry + 22 + (ch - 26 - th.height) // 2))
        draw.text((rx + 5, ry + 4), f"{r['id']} [{r['hint_category'][:10]}]", fill=(240, 244, 248))
    canvas.save(out_p, format="JPEG", quality=85, optimize=True)


def main() -> int:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    existing_shas, existing_dhashes = _load_existing_hashes()
    seen_titles: set[str] = set()
    candidates: list[tuple[str, str, str]] = []

    for q, hint in INTITLE_QUERIES:
        try:
            d = _api_get({"action": "query", "list": "search", "srnamespace": "6", "srsearch": q, "srlimit": "20"})
            hits = d.get("query", {}).get("search", [])
            kept = 0
            for m in hits:
                t = m.get("title", "")
                tl = t.lower()
                if not any(tl.endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
                    continue
                if BAD_TITLE_RE.search(t) or t in seen_titles:
                    continue
                seen_titles.add(t)
                candidates.append((t, _refine_hint(t, hint), q))
                kept += 1
            print(f"  [srch] {kept:2d}/{len(hits):2d} kept | {q[:65]}", flush=True)
        except Exception as exc:
            print(f"  [warn] {q[:45]}: {exc}", flush=True)
        time.sleep(0.6)

    print(f"Discovered {len(candidates)} strict intitle candidates.", flush=True)
    records: list[dict[str, Any]] = []
    seen_shas = set(existing_shas)
    seen_dh = list(existing_dhashes)

    for i in range(0, len(candidates), 15):
        if len(records) >= 48:
            break
        batch = candidates[i : i + 15]
        meta_by_t = {t: (h, q) for t, h, q in batch}
        try:
            info_d = _api_get({
                "action": "query",
                "titles": "|".join(t for t, _, _ in batch),
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": "960",
            })
        except Exception as exc:
            print(f"  [warn] imageinfo: {exc}", flush=True)
            time.sleep(2.0)
            continue
        for pg in info_d.get("query", {}).get("pages", {}).values():
            if len(records) >= 48:
                break
            title = pg.get("title", "")
            ii_list = pg.get("imageinfo") or []
            if not ii_list or title not in meta_by_t:
                continue
            ii = ii_list[0]
            mime = ii.get("mime", "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            ow, oh = int(ii.get("width", 0)), int(ii.get("height", 0))
            if min(ow, oh) < 300 or max(ow, oh) / max(min(ow, oh), 1) > 3.0:
                continue
            extmeta = ii.get("extmetadata") or {}
            lic = str((extmeta.get("LicenseShortName") or {}).get("value", "")).strip()
            if not lic or not ALLOWED_LICENSE_RE.search(lic):
                continue
            author_raw = str((extmeta.get("Artist") or {}).get("value", "Wikimedia contributor"))
            author = re.sub(r"<[^>]+>", "", author_raw).strip()[:120]
            dl_url = ii.get("thumburl") if ow > 1100 and ii.get("thumburl") else ii.get("url")
            if not dl_url:
                continue
            hint, qtag = meta_by_t[title]
            try:
                raw = _download_bytes(dl_url)
                if len(raw) < 10000 or len(raw) > 5_000_000:
                    continue
                sha = hashlib.sha256(raw).hexdigest()
                if sha in seen_shas:
                    continue
                with Image.open(BytesIO(raw)) as im:
                    rgb = im.convert("RGB")
                    dw, dh_px = rgb.size
                    dh = _dhash(rgb)
                    if any(_hamming(dh, prev) <= 6 for prev in seen_dh):
                        continue
                    ext = ".png" if mime == "image/png" else ".jpg"
                    rid = f"V6DI-{len(records)+1:03d}"
                    out_p = RAW_DIR / f"{rid}_{hint}{ext}"
                    out_p.write_bytes(raw)
                seen_shas.add(sha)
                seen_dh.append(dh)
                records.append({
                    "id": rid,
                    "hint_category": hint,
                    "query": qtag,
                    "wiki_title": title,
                    "original_filename": title.removeprefix("File:"),
                    "source_page_url": ii.get("descriptionurl", f"https://commons.wikimedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}"),
                    "downloaded_url": dl_url,
                    "local_rel_path": out_p.relative_to(ROOT).as_posix(),
                    "license": lic,
                    "author": author,
                    "sha256": sha,
                    "dhash": dh,
                    "resolution": f"{dw}x{dh_px}",
                    "original_resolution": f"{ow}x{oh}",
                    "file_size_bytes": len(raw),
                    "download_date": datetime.now(UTC).isoformat(),
                })
            except Exception as exc:
                print(f"  [skip] {title[:55]}: {exc}", flush=True)
            time.sleep(0.35)
        time.sleep(1.0)

    sheet_p = SHEETS_DIR / f"intitle_defects_1_{len(records)}.jpg"
    _make_contact_sheet(records, sheet_p)
    mf_p = OUT_DIR / "candidates_manifest.json"
    mf_p.write_text(json.dumps({
        "manifest_version": "v6_real_defects_intitle",
        "generated_at": datetime.now(UTC).isoformat(),
        "count": len(records),
        "sheet": sheet_p.relative_to(ROOT).as_posix() if records else None,
        "records": records,
    }, indent=2), encoding="utf-8")
    print(f"DONE: {len(records)} strict intitle defect photos saved -> {mf_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
