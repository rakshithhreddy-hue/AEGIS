"""Build separate AEGIS Complete Dataset Archive Inventory Report PDF.

Output:
    docs/validation/v6_milestone/AEGIS_COMPLETE_DATA_ARCHIVE_INVENTORY_REPORT.pdf
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "validation" / "v6_milestone"


def _pdf_page_count(pdf_path: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page(?!s)\b", pdf_path.read_bytes()))


def main() -> int:
    arch = json.loads((ROOT / "data/exports/archive_index_summary.json").read_text(encoding="utf-8"))
    src_rows = "".join(f"<tr><td><code>{html.escape(k)}</code></td><td>{v:,}</td></tr>" for k, v in arch["counts_by_source"].items())
    sp_rows = "".join(f"<tr><td><code>{html.escape(k)}</code></td><td>{v:,}</td></tr>" for k, v in arch["counts_by_split"].items())
    cls_rows = "".join(f"<tr><td><code>{html.escape(k)}</code></td><td>{v:,}</td></tr>" for k, v in arch["counts_by_defect_class"].items())
    lic_rows = "".join(f"<tr><td><strong>{html.escape(k)}</strong></td><td>{html.escape(v)}</td></tr>" for k, v in arch["licenses"].items())
    ex_li = "".join(f"<li>{html.escape(x)}</li>" for x in arch.get("exclusions", []))

    html_doc = f"""<!doctype html><html><head><meta charset='utf-8'/>
<title>AEGIS Complete Dataset Archive Inventory Report</title>
<style>
  @page {{ size: A4; margin: 13mm 12mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color:#0f172a; font-size:9.5px; line-height:1.38; margin:0; }}
  .hero {{ background:#0f172a; color:#f8fafc; padding:18px 20px; border-radius:6px; margin-bottom:12px; }}
  .hero h1 {{ margin:0 0 5px; font-size:18px; }}
  .box {{ background:#eff6ff; border:1px solid #93c5fd; border-left:4px solid #1d4ed8; padding:9px 11px; border-radius:4px; margin:10px 0; }}
  h2 {{ font-size:12px; border-left:3.5px solid #0f766e; padding-left:6px; margin:12px 0 5px; }}
  table {{ width:100%; border-collapse:collapse; margin-bottom:8px; font-size:8.6px; }}
  th, td {{ border:1px solid #cbd5e1; padding:3.5px 6px; text-align:left; }}
  th {{ background:#0f172a; color:#fff; }}
  tr:nth-child(even) td {{ background:#f8fafc; }}
  .cols {{ display:grid; grid-template-columns:1fr 1fr; gap:10px; }}
  code {{ background:#e2e8f0; padding:1px 3px; border-radius:2px; font-size:8.2px; }}
</style></head><body>
<div class='hero'>
  <h1>AEGIS — Complete Dataset Archive Inventory Report</h1>
  <div>Generated: <code>{arch['generated_at'][:19]}Z</code> · Integrity: <strong>{'VERIFIED OK' if arch['zip_integrity_ok'] else 'FAILED'}</strong></div>
</div>
<div class='box'>
  <strong>ZIP Archive Location:</strong> <code>{html.escape(arch['zip_path'])}</code><br/>
  <strong>Extracted Review Directory:</strong> <code>{html.escape(arch['extracted_review_dir'])}</code><br/>
  <strong>Offline HTML Gallery:</strong> <code>{html.escape(arch['extracted_review_dir'])}\\index.html</code><br/>
  <strong>Size:</strong> {arch['zip_size_bytes']/1e6:.1f} MB ({arch['total_bytes_uncompressed']/1e6:.1f} MB uncompressed) · <strong>Entries:</strong> {arch['zip_entry_count']:,} · <strong>Total Catalogued Assets:</strong> {arch['total_files_archived']:,}<br/>
  <strong>ZIP SHA-256:</strong> <code>{arch['zip_sha256']}</code>
</div>
<div class='cols'>
  <div><h2>Files by Dataset Source</h2><table><thead><tr><th>Source</th><th>Count</th></tr></thead><tbody>{src_rows}</tbody></table></div>
  <div><h2>Files by Split</h2><table><thead><tr><th>Split</th><th>Count</th></tr></thead><tbody>{sp_rows}</tbody></table></div>
</div>
<h2>Files by Defect Category / Label</h2>
<table><thead><tr><th>Category</th><th>Count</th></tr></thead><tbody>{cls_rows}</tbody></table>
<h2>Third-Party Licence &amp; Attribution Inventory</h2>
<table><thead><tr><th>Source</th><th>Licence / Usage Terms</th></tr></thead><tbody>{lic_rows}</tbody></table>
<h2>Exclusions &amp; Reproducibility Notes</h2>
<ul>{ex_li}</ul>
<p><strong>Included Metadata Files inside Archive Root:</strong> <code>dataset_catalogue.csv</code>, <code>provenance_manifest.json</code>, <code>SHA256SUMS.txt</code>, <code>LICENSE_INVENTORY.md</code>, <code>index.html</code>, and <code>manifests/</code> (all V2–V6 unified manifests, CHAL/SEAL/V6SEAL manifests, active-learning queues, and V6 evaluation JSON).</p>
</body></html>"""

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    html_p = OUT_DIR / "archive_inventory_report.html"
    pdf_p = OUT_DIR / "AEGIS_COMPLETE_DATA_ARCHIVE_INVENTORY_REPORT.pdf"
    html_p.write_text(html_doc, encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.goto(html_p.as_uri(), wait_until="networkidle")
        page.pdf(path=str(pdf_p), format="A4", print_background=True)
        browser.close()
    print(f"GENERATED ARCHIVE INVENTORY PDF: {pdf_p} ({pdf_p.stat().st_size/1e3:.1f} KB, {_pdf_page_count(pdf_p)} pages)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
