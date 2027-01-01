"""Collect diverse genuine real-world defective PCB photographs from Wikimedia Commons (V6 pass 2).

Uses concise 2-word queries & real Wikimedia Commons category names verified against Commons taxonomy.
Strictly excludes non-PCB false hits, open-license only, SHA-256 + dHash dedup against ALL existing datasets.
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
OUT_DIR = ROOT / "data" / "datasets" / "v6_real_defects"
RAW_DIR = OUT_DIR / "raw"
SHEETS_DIR = OUT_DIR / "sheets"

USER_AGENT = "AEGIS-SpatialIntelligence-Research/1.0 (https://commons.wikimedia.org; educational PCB defect research)"

ALLOWED_LICENSE_RE = re.compile(
    r"(cc0|public domain|pd-|cc by|cc-by|creative commons attribution|fal|free art)", re.IGNORECASE
)
BAD_TITLE_RE = re.compile(
    r"(soldier|ukraine|army|military|rifle|weapon|war\b|painting|drawing|diagram|schematic|logo|icon|"
    r"screenshot|advert|poster|brochure|chart|graph|map\b|flag|coin|stamp|building|river|street|train|"
    r"ship|plane|person|portrait|food|plant|flower|animal|wildfire|forest|car\b|truck|bike|bridge over|"
    r"violin|guitar|piano|statue|church|bridge_of|suspension)",
    re.IGNORECASE,
)

CATEGORY_TARGETS: list[tuple[str, str]] = [
    ("Category:Capacitor_plague", "physical_damage"),
    ("Category:Bulging_electrolytic_capacitors", "physical_damage"),
    ("Category:Failed_electronic_components", "physical_damage"),
    ("Category:Burnt_electronic_components", "burn"),
    ("Category:Battery_leakage_damage", "oxidation"),
    ("Category:Battery_acid_corrosion", "oxidation"),
    ("Category:Soldering", "insufficient_solder"),
    ("Category:Corrosion_of_electronics", "oxidation"),
]

SEARCH_TARGETS: list[tuple[str, str]] = [
    ("burnt pcb", "burn"),
    ("burned pcb", "burn"),
    ("burnt resistor", "burn"),
    ("burnt capacitor", "burn"),
    ("charred circuit", "burn"),
    ("exploded capacitor", "burn"),
    ("blown capacitor", "physical_damage"),
    ("bulging capacitor", "physical_damage"),
    ("swollen capacitor", "physical_damage"),
    ("leaking capacitor", "oxidation"),
    ("corroded pcb", "oxidation"),
    ("corrosion circuit", "oxidation"),
    ("battery leak pcb", "oxidation"),
    ("solder bridge", "solder_bridge"),
    ("cold solder", "insufficient_solder"),
    ("bad solder", "insufficient_solder"),
    ("cracked solder", "insufficient_solder"),
    ("excess solder", "excess_solder"),
    ("bent pins", "physical_damage"),
    ("bent pin", "physical_damage"),
    ("cracked pcb", "physical_damage"),
    ("broken pcb", "physical_damage"),
    ("damaged pcb", "physical_damage"),
    ("tombstone smd", "shifted_component"),
    ("tombstoned", "shifted_component"),
    ("lifted pad", "physical_damage"),
    ("lifted trace", "physical_damage"),
    ("missing capacitor", "missing_component"),
    ("damaged capacitor", "physical_damage"),
    ("fried circuit", "burn"),
    ("melted connector", "burn"),
    ("rusty pcb", "oxidation"),
    ("solder joint", "insufficient_solder"),
    ("pcb defect", "physical_damage"),
    ("defective pcb", "physical_damage"),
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


def _is_good_title(title: str) -> bool:
    t = title.lower()
    if not any(t.endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
        return False
    cleaned = re.sub(r"solder(ing)?\s*bridge", "solder_joint", t)
    if BAD_TITLE_RE.search(cleaned):
        return False
    return True


def _collect_titles() -> list[tuple[str, str, str]]:
    seen: set[str] = set()
    out: list[tuple[str, str, str]] = []
    for cat, hint in CATEGORY_TARGETS:
        try:
            d = _api_get({"action": "query", "list": "categorymembers", "cmtitle": cat, "cmtype": "file", "cmlimit": "40"})
            members = d.get("query", {}).get("categorymembers", [])
            if members:
                print(f"  [cat] {cat}: {len(members)} members", flush=True)
            for m in members:
                title = m.get("title", "")
                if title not in seen and _is_good_title(title):
                    seen.add(title)
                    out.append((title, hint, cat))
        except Exception as exc:
            print(f"  [warn] category {cat}: {exc}", flush=True)
        time.sleep(0.15)

    for q, hint in SEARCH_TARGETS:
        try:
            # No filetype:bitmap wrapper — simpler query matches far better on Commons
            d = _api_get({"action": "query", "list": "search", "srnamespace": "6", "srsearch": q, "srlimit": "15"})
            hits = d.get("query", {}).get("search", [])
            good_hits = [m.get("title", "") for m in hits if _is_good_title(m.get("title", ""))]
            if good_hits:
                print(f"  [srch] '{q}': {len(good_hits)}/{len(hits)} kept", flush=True)
            for title in good_hits:
                if title not in seen:
                    seen.add(title)
                    out.append((title, hint, f"search:{q}"))
        except Exception as exc:
            print(f"  [warn] search {q}: {exc}", flush=True)
        time.sleep(0.15)
    return out


def _make_contact_sheets(records: list[dict[str, Any]], per_sheet: int = 36) -> list[str]:
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)
    paths = []
    cols = 6
    cw, ch = 260, 210
    for s in range(0, len(records), per_sheet):
        chunk = records[s : s + per_sheet]
        rows = (len(chunk) + cols - 1) // cols
        canvas = Image.new("RGB", (cols * cw, rows * ch), (18, 22, 30))
        draw = ImageDraw.Draw(canvas)
        for i, r in enumerate(chunk):
            rx = (i % cols) * cw
            ry = (i // cols) * ch
            fp = ROOT / r["local_rel_path"]
            try:
                with Image.open(fp) as im:
                    th = ImageOps.contain(im.convert("RGB"), (cw - 8, ch - 26))
                ox = rx + (cw - th.width) // 2
                oy = ry + 22 + (ch - 26 - th.height) // 2
                canvas.paste(th, (ox, oy))
            except Exception:
                pass
            lbl = f"{r['id']} [{r['hint_category'][:10]}]"
            draw.text((rx + 5, ry + 4), lbl, fill=(240, 244, 248))
        out_p = SHEETS_DIR / f"defects_{s+1}_{s+len(chunk)}.jpg"
        canvas.save(out_p, format="JPEG", quality=84, optimize=True)
        paths.append(out_p.relative_to(ROOT).as_posix())
    return paths


def main() -> int:
    # Clean old pass-1 candidates cleanly before pass 2
    if RAW_DIR.exists():
        for f in RAW_DIR.glob("*"):
            f.unlink()
    if SHEETS_DIR.exists():
        for f in SHEETS_DIR.glob("*"):
            f.unlink()
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    SHEETS_DIR.mkdir(parents=True, exist_ok=True)

    existing_shas, existing_dhashes = _load_existing_hashes()
    print(f"Loaded {len(existing_shas)} existing SHA-256 and {len(existing_dhashes)} dHashes.", flush=True)

    candidates = _collect_titles()
    print(f"Discovered {len(candidates)} filtered Wikimedia candidate titles.", flush=True)

    records: list[dict[str, Any]] = []
    seen_shas = set(existing_shas)
    seen_dh = list(existing_dhashes)
    max_total = 72
    per_hint_cap = 16
    hint_counts: dict[str, int] = {}

    for idx_start in range(0, len(candidates), 20):
        if len(records) >= max_total:
            break
        batch = candidates[idx_start : idx_start + 20]
        titles_str = "|".join(t for t, _, _ in batch)
        meta_by_title = {t: (h, src) for t, h, src in batch}
        try:
            info_d = _api_get({
                "action": "query",
                "titles": titles_str,
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": "960",
            })
        except Exception as exc:
            print(f"  [warn] imageinfo batch: {exc}", flush=True)
            continue
        for pg in info_d.get("query", {}).get("pages", {}).values():
            if len(records) >= max_total:
                break
            title = pg.get("title", "")
            ii_list = pg.get("imageinfo") or []
            if not ii_list or title not in meta_by_title:
                continue
            hint, src_tag = meta_by_title[title]
            if hint_counts.get(hint, 0) >= per_hint_cap:
                continue
            ii = ii_list[0]
            mime = ii.get("mime", "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            ow, oh = int(ii.get("width", 0)), int(ii.get("height", 0))
            if min(ow, oh) < 320 or max(ow, oh) / max(min(ow, oh), 1) > 3.0:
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
            try:
                raw = _download_bytes(dl_url)
                if len(raw) < 12000 or len(raw) > 5_000_000:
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
                    rid = f"V6DF-{len(records)+1:03d}"
                    out_p = RAW_DIR / f"{rid}_{hint}{ext}"
                    out_p.write_bytes(raw)
                seen_shas.add(sha)
                seen_dh.append(dh)
                hint_counts[hint] = hint_counts.get(hint, 0) + 1
                records.append({
                    "id": rid,
                    "hint_category": hint,
                    "source_query_or_category": src_tag,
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
                if len(records) % 10 == 0:
                    print(f"  Downloaded {len(records)}/{max_total} ({hint_counts})", flush=True)
            except Exception as exc:
                print(f"  [skip] {title[:60]}: {exc}", flush=True)
            time.sleep(0.12)

    sheets = _make_contact_sheets(records, per_sheet=36)
    mf = {
        "manifest_version": "v6_real_defects_candidates_pass2",
        "generated_at": datetime.now(UTC).isoformat(),
        "count": len(records),
        "hint_counts": hint_counts,
        "sheets": sheets,
        "records": records,
    }
    mf_p = OUT_DIR / "candidates_manifest.json"
    mf_p.write_text(json.dumps(mf, indent=2), encoding="utf-8")
    print(f"DONE: {len(records)} unique open-license defect candidates saved -> {mf_p}")
    print(f"Hint counts: {hint_counts}")
    print(f"Contact sheets: {sheets}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
