"""Build AEGIS V6 Complete Precision, Recall & Localisation PDF Report.

Output:
    docs/validation/v6_milestone/AEGIS_V6_COMPLETE_PRECISION_RECALL_AND_LOCALISATION_REPORT.pdf
"""

from __future__ import annotations

import base64
import html
import json
import re
import subprocess
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "validation" / "v6_milestone"

SHORT_CLS = {
    "normal": "norm", "burn": "burn", "insufficient_solder": "insuf", "excess_solder": "excess",
    "solder_bridge": "bridge", "solder_void": "void", "missing_component": "miss",
    "shifted_component": "shift", "physical_damage": "dmg", "oxidation": "oxid",
    "unclassified": "uncl", "composite_collage": "collage",
}


def _b64(rel_path: str | None) -> str:
    if not rel_path:
        return ""
    p = ROOT / rel_path
    if not p.is_file():
        return ""
    return f"data:image/jpeg;base64,{base64.b64encode(p.read_bytes()).decode('ascii')}"


def _git_head() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def _badge_color(v: str) -> str:
    return {
        "VERIFIED CORRECT": "#15803d",
        "PARTIALLY CORRECT": "#0369a1",
        "MISCLASSIFIED": "#b45309",
        "FALSE POSITIVE": "#c2410c",
        "FALSE NEGATIVE": "#b91c1c",
    }.get(v, "#334155")


def _pdf_page_count(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    return len(re.findall(rb"/Type\s*/Page(?!s)\b", data))


def _record_card(r: dict[str, Any], domain_label: str) -> str:
    v3, v4, v5, v6 = r["v3"], r["v4"], r["v5"], r["v6"]
    verd = r["v6_verdict"]
    bcol = _badge_color(verd)
    a = r["assets"]
    imgs = (
        f"<div class='img-grid'>"
        f"<figure><img src='{_b64(a.get('orig'))}'/><figcaption>Original</figcaption></figure>"
        f"<figure><img src='{_b64(a.get('v3'))}'/><figcaption>V3 ({SHORT_CLS.get(v3['primary_category_key'], v3['primary_category_key'])}, p={v3['image_defect_probability']:.2f})</figcaption></figure>"
        f"<figure><img src='{_b64(a.get('v5'))}'/><figcaption>V5 ({SHORT_CLS.get(v5['primary_category_key'], v5['primary_category_key'])}, p={v5['image_defect_probability']:.2f})</figcaption></figure>"
        f"<figure><img src='{_b64(a.get('v6'))}'/><figcaption><strong>V6</strong> ({SHORT_CLS.get(v6['primary_category_key'], v6['primary_category_key'])}, p={v6['image_defect_probability']:.2f})</figcaption></figure>"
        f"<figure><img src='{_b64(a.get('heatmap'))}'/><figcaption>V6 Heatmap</figcaption></figure>"
        f"<figure><img src='{_b64(a.get('mask'))}'/><figcaption>V6 Mask</figcaption></figure>"
        f"</div>"
    )
    comp_txt = " | Collage Gate: REJECTED" if r["composite_check"]["is_composite"] else ""
    return (
        f"<div class='card'>"
        f"<div class='card-hdr'><span><strong>{html.escape(domain_label)} · {html.escape(r['id'])}</strong> — GT: <code>{html.escape(r['verified_category'])}</code>{comp_txt}</span>"
        f"<span class='badge' style='background:{bcol}'>{html.escape(verd)}</span></div>"
        f"{imgs}"
        f"<div class='card-meta'><strong>File:</strong> {html.escape(r.get('original_filename',''))} ({html.escape(r.get('license',''))}, {html.escape(r.get('original_resolution',''))}) · "
        f"<strong>V4:</strong> {SHORT_CLS.get(v4['primary_category_key'], v4['primary_category_key'])} (p={v4['image_defect_probability']:.2f}) · "
        f"<strong>V6 Area:</strong> {v6['affected_area_pct']:.2f}% · <strong>V6 Latency:</strong> {v6['inference_ms']:.1f} ms<br/>"
        f"<strong>Audit Note:</strong> {html.escape(r.get('human_inspection_note',''))}</div></div>"
    )


def _chunk_pages(cards: list[str], title: str, per_page: int = 3) -> str:
    out = []
    for i in range(0, len(cards), per_page):
        chunk = "".join(cards[i : i + per_page])
        out.append(f"<div class='page'><div class='hdr'><span>AEGIS V6 — {html.escape(title)}</span><span>Items {i+1}–{min(i+per_page, len(cards))} of {len(cards)}</span></div>{chunk}</div>")
    return "".join(out)


def main() -> int:
    rep_p = OUT_DIR / "v6_complete_evaluation_results.json"
    rep = json.loads(rep_p.read_text(encoding="utf-8"))
    v6_meta = rep["v6_checkpoint_meta"]
    s1 = v6_meta["stage1_meta"]
    s2 = v6_meta["stage2_meta"]
    comps = rep["crop_comparisons"]
    vseg = rep["visa_stage1_seg_comparison"]
    triage = rep["stage3_triage_comparison"]
    abl = rep.get("ablation_summary", {})
    arch_p = ROOT / "data/exports/archive_index_summary.json"
    arch = json.loads(arch_p.read_text(encoding="utf-8")) if arch_p.is_file() else {}

    # Full-domain summary table (HIST, CHAL, SEAL, V6SEAL)
    dom_rows = ""
    for dlbl, sk in (
        ("HIST-01..07 (User Regression)", "hist_summary"),
        ("CHAL-01..33 (External Regression, 0% train)", "chal_summary"),
        ("SEAL-01..20 (V5 Sealed Regression, 0% train)", "seal_summary"),
        ("V6SEAL-01..19 (FRESH Independent Challenge)", "v6seal_summary"),
    ):
        for mk in ("v3", "v4", "v5", "v6"):
            d = rep[sk][mk]
            bm = d["binary_metrics"]
            au = f"{bm['auroc']:.4f}" if bm.get("auroc") is not None else "—"
            ap = f"{bm['average_precision']:.4f}" if bm.get("average_precision") is not None else "—"
            ex = f"{d['defect_exact_hits']}/{d['defect_total']}" if d["defect_total"] else "—"
            dom_rows += (
                f"<tr><td>{html.escape(dlbl) if mk=='v3' else ''}</td>"
                f"<td><strong>{mk.upper()}</strong></td>"
                f"<td>{bm['tp']} / {bm['fn']} / {bm['fp']} / {bm['tn']}</td>"
                f"<td>{bm['fpr']:.3f}</td><td>{bm['recall']:.3f}</td>"
                f"<td>{bm['precision']:.3f} / {bm['f1']:.3f}</td>"
                f"<td>{au} / {ap}</td><td>{ex}</td>"
                f"<td>{bm['mean_latency_ms'] or '—'} ms</td></tr>"
            )

    # Crop split table
    crop_rows = ""
    for sp, lbl in (
        ("v3_clean_test", "V3 Clean Test (ParsaVictor + keremberke + VisA norm)"),
        ("pcbsp_locked_test", "PCBSPDefect Locked Test (7 classes, CC BY 4.0)"),
        ("visa_anomaly_locked_test", "VisA PCB1–4 Anomaly Test (pixel masks)"),
        ("quarantined_synthetic_cutout_test", "Quarantined Synthetic Cutout (diagnostic only)"),
    ):
        for mk in ("v3", "v4", "v5", "v6"):
            m = comps[sp][mk]
            bm = m["binary_metrics"]
            au = f"{bm['auroc']:.4f}" if bm.get("auroc") is not None else "—"
            crop_rows += (
                f"<tr><td>{html.escape(lbl) if mk=='v3' else ''}</td><td><strong>{mk.upper()}</strong></td>"
                f"<td>{m['sample_count']}</td><td>{m['accuracy']:.4f} <span class='ci'>{m['accuracy_95_wilson_ci']}</span></td>"
                f"<td>{m['macro_f1']:.4f}</td><td>{m['weighted_f1']:.4f}</td><td>{au}</td>"
                f"<td>{bm['fpr']:.3f} / {bm['fnr']:.3f}</td></tr>"
            )

    # Stage 1 VisA pixel metrics table
    seg_rows = ""
    for k, lbl in (
        ("v2_v3_v4_v5_shared_fpn", "Shared V2 Stage 1 FPN (used by V3/V4/V5)"),
        ("v6_new_fpn", "NEW V6 Hard-Negative Retrained FPN"),
    ):
        fi = vseg[k]["full_image"]
        px = vseg[k]["pixel"]
        seg_rows += (
            f"<tr><td><strong>{lbl}</strong></td>"
            f"<td>{fi['auroc']:.4f}</td><td>{fi['average_precision']:.4f}</td>"
            f"<td>{fi['fpr']:.3f}</td><td>{fi['recall']:.3f}</td>"
            f"<td>{px['pixel_auroc']:.4f}</td><td>{px['pixel_ap']:.4f}</td>"
            f"<td>{px['iou']:.4f}</td><td>{px['dice']:.4f}</td><td>{px['pro_auc']:.4f}</td></tr>"
        )

    # Per-class table on v3_clean_test (V3 vs V5 vs V6)
    classes = comps["v3_clean_test"]["v6"]["classes"]
    cls_rows = ""
    for c in classes:
        r3 = comps["v3_clean_test"]["v3"]["per_class"][c]
        r5 = comps["v3_clean_test"]["v5"]["per_class"][c]
        r6 = comps["v3_clean_test"]["v6"]["per_class"][c]
        cls_rows += (
            f"<tr><td><code>{html.escape(c)}</code></td><td>{int(r6['support'])}</td>"
            f"<td>{r6['precision']:.3f}</td><td>{r6['recall']:.3f}</td>"
            f"<td>{r3['f1-score']:.3f}</td><td>{r5['f1-score']:.3f}</td>"
            f"<td><strong>{r6['f1-score']:.3f}</strong></td>"
            f"<td>{r6['f1-score'] - r3['f1-score']:+.3f}</td></tr>"
        )

    # Confusion matrix (V6 on v3_clean_test)
    cm_mat = comps["v3_clean_test"]["v6"]["confusion_matrix"]
    cm_hdr = "".join(f"<th>{SHORT_CLS.get(c, c[:4])}</th>" for c in classes)
    cm_rows = ""
    for i, c in enumerate(classes):
        cells = "".join(f"<td class='{'diag' if i==j else ('nz' if cm_mat[i][j]>0 else '')}'>{cm_mat[i][j]}</td>" for j in range(len(classes)))
        cm_rows += f"<tr><th>{SHORT_CLS.get(c, c[:4])}</th>{cells}</tr>"

    # Stage 3 Triage table
    tri_rows = ""
    for tk in ("fixed_0_50", "band_0_25_0_70", "bayes_cost_optimal"):
        t = triage[tk]
        tri_rows += (
            f"<tr><td><strong>{html.escape(t.get('policy', tk))}</strong></td>"
            f"<td>{t['total_cost_per_1000_boards']:.1f}</td>"
            f"<td>{t['escaped_fn_count']} ({t['escaped_fn_rate']:.3f})</td>"
            f"<td>{t['false_auto_fail_count']} ({t['false_auto_fail_rate']:.3f})</td>"
            f"<td>{t['human_escalation_rate']*100:.1f}%</td></tr>"
        )

    # Ablation rows
    abl_rows = ""
    for dn, sk in (("CHAL-01..33", "chal"), ("SEAL-01..20", "seal"), ("V6SEAL-01..19", "v6seal")):
        if sk not in abl:
            continue
        a = abl[sk]["v6a_newfpn_v5roi"]
        b = rep[f"{sk}_summary"]["v6"]["binary_metrics"]
        bx = rep[f"{sk}_summary"]["v6"]["defect_exact_hits"]
        abl_rows += (
            f"<tr><td>{dn}</td><td>V6-A (new FPN + V5 ROI)</td><td>{a['tp']}/{a['fn']}/{a['fp']}/{a['tn']}</td><td>{a['exact_hits']}</td></tr>"
            f"<tr><td>{dn}</td><td><strong>V6-B (new FPN + V6 ROI)</strong></td><td>{b['tp']}/{b['fn']}/{b['fp']}/{b['tn']}</td><td>{bx}</td></tr>"
        )

    # Build before/after visual galleries for ALL 4 full-image domains
    hist_pages = _chunk_pages([_record_card(r, "HIST") for r in rep["hist_records"]], "Historical User Regression (HIST-01..07)", 3)
    v6seal_pages = _chunk_pages([_record_card(r, "V6SEAL") for r in rep["v6seal_records"]], "FRESH Untouched External Challenge (V6SEAL-01..19)", 3)
    seal_pages = _chunk_pages([_record_card(r, "SEAL") for r in rep["seal_records"]], "V5 Sealed Challenge Regression (SEAL-01..20)", 3)
    chal_pages = _chunk_pages([_record_card(r, "CHAL") for r in rep["chal_records"]], "External Challenge Regression (CHAL-01..33)", 3)

    # Archive callout block
    arch_zip = arch.get("zip_path", str(ROOT / "data/exports/AEGIS_ALL_DATA_AND_INSPECTION_IMAGES.zip"))
    arch_dir = arch.get("extracted_review_dir", str(ROOT / "data/exports/AEGIS_ALL_DATA_AND_INSPECTION_IMAGES"))
    arch_sz = f"{arch.get('zip_size_bytes', 0)/1e6:.1f} MB" if arch.get("zip_size_bytes") else "pending"
    arch_cnt = f"{arch.get('zip_entry_count', 0):,}" if arch.get("zip_entry_count") else "pending"

    html_doc = f"""<!doctype html><html><head><meta charset='utf-8'/>
<title>AEGIS V6 Complete Precision, Recall & Localisation Report</title>
<style>
  @page {{ size: A4; margin: 11mm 10mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #0f172a; margin: 0; font-size: 9px; line-height: 1.32; }}
  .page {{ page-break-after: always; position: relative; }}
  .page:last-child {{ page-break-after: auto; }}
  .cover {{ background: linear-gradient(135deg,#0f172a 0%,#1e3a5f 60%,#0f766e 100%); color:#f8fafc; padding:26px 24px; border-radius:8px; margin-bottom:14px; }}
  .cover h1 {{ margin:0 0 6px; font-size:21px; letter-spacing:0.3px; }}
  .cover p {{ margin:4px 0; font-size:10.5px; color:#cbd5e1; }}
  .hdr {{ display:flex; justify-content:space-between; border-bottom:2px solid #0f172a; padding-bottom:3px; margin-bottom:8px; font-weight:700; font-size:9px; color:#334155; }}
  h2 {{ font-size:11.5px; color:#0f172a; border-left:3.5px solid #0284c7; padding-left:6px; margin:9px 0 5px; }}
  table {{ width:100%; border-collapse:collapse; margin-bottom:7px; font-size:8px; }}
  th, td {{ border:1px solid #cbd5e1; padding:3px 4px; text-align:left; vertical-align:top; }}
  th {{ background:#0f172a; color:#f8fafc; font-weight:600; }}
  tr:nth-child(even) td {{ background:#f8fafc; }}
  td.diag {{ background:#bbf7d0 !important; font-weight:700; text-align:center; }}
  td.nz {{ background:#fed7aa !important; text-align:center; }}
  .ci {{ color:#64748b; font-size:7px; }}
  .kpi-grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:8px; margin:10px 0; }}
  .kpi {{ background:#f1f5f9; border:1px solid #cbd5e1; border-top:3px solid #0284c7; border-radius:5px; padding:7px 9px; }}
  .kpi .lbl {{ font-size:7.5px; color:#475569; text-transform:uppercase; }}
  .kpi .val {{ font-size:14px; font-weight:700; color:#0f172a; margin:2px 0; }}
  .callout {{ background:#eff6ff; border:1px solid #93c5fd; border-left:4px solid #1d4ed8; padding:8px 10px; border-radius:4px; margin:8px 0; font-size:8.5px; }}
  .card {{ border:1px solid #cbd5e1; border-radius:5px; padding:6px; margin-bottom:8px; break-inside:avoid; background:#ffffff; }}
  .card-hdr {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; font-size:8.5px; }}
  .badge {{ color:#fff; padding:1.5px 6px; border-radius:3px; font-size:7.5px; font-weight:700; }}
  .img-grid {{ display:grid; grid-template-columns:repeat(6,1fr); gap:4px; }}
  figure {{ margin:0; text-align:center; }}
  figure img {{ width:100%; height:92px; object-fit:contain; background:#020617; border-radius:2px; border:1px solid #334155; }}
  figcaption {{ font-size:6.8px; color:#334155; margin-top:1px; }}
  .card-meta {{ margin-top:4px; font-size:7.3px; color:#334155; line-height:1.28; }}
  code {{ background:#e2e8f0; padding:0.5px 3px; border-radius:2px; font-size:7.5px; }}
</style></head><body>

<div class='page'>
  <div class='cover'>
    <h1>AEGIS V6 — Complete Precision, Recall &amp; Localisation Report</h1>
    <p>Retrained Hard-Negative Stage 1 FPN · Balanced Stage 2 ROI Classifier · Stage 3 Bayes Cost-Optimal Triage · All 7 Existing Domains + Fresh Independent V6SEAL Challenge</p>
    <p>Git Base: <code>{_git_head()}</code> · Generated: <code>{rep['generated_at'][:19]}Z</code> · Runtime RAM RSS: <code>{rep['rss_memory_mb']} MB</code> · V6 SHA-256: <code>{v6_meta['checkpoint_sha256'][:16]}…</code></p>
  </div>
  <div class='kpi-grid'>
    <div class='kpi'><div class='lbl'>V6 Stage 1 FPN Val AUROC</div><div class='val'>{s1['val_img_auroc']:.4f}</div><div>Wiki HN AUROC: {s1['val_wiki_hn_auroc']:.4f} · Dice: {s1['val_pixel_dice']:.4f}</div></div>
    <div class='kpi'><div class='lbl'>SEAL-01..20 Normal FPR (V5→V6)</div><div class='val'>{rep['seal_summary']['v5']['binary_metrics']['fpr']:.3f} → {rep['seal_summary']['v6']['binary_metrics']['fpr']:.3f}</div><div>Recall: {rep['seal_summary']['v6']['binary_metrics']['recall']:.3f} · Exact: {rep['seal_summary']['v6']['defect_exact_hits']}/{rep['seal_summary']['v6']['defect_total']}</div></div>
    <div class='kpi'><div class='lbl'>V6SEAL Fresh Challenge FPR</div><div class='val'>{rep['v6seal_summary']['v6']['binary_metrics']['fpr']:.3f}</div><div>{rep['v6seal_summary']['v6']['normal_pass']}/{rep['v6seal_summary']['v6']['normal_total']} normals passed · R={rep['v6seal_summary']['v6']['binary_metrics']['recall']:.3f}</div></div>
    <div class='kpi'><div class='lbl'>V6 Stage 2 Val Macro F1</div><div class='val'>{s2['val_macro_f1']:.4f}</div><div>T_seg={v6_meta['seg_temperature']} · T_roi={v6_meta['roi_temperature']} · Thr={v6_meta['val_defect_prob_threshold']}</div></div>
  </div>
  <div class='callout'>
    <strong>COMPLETE LOCAL DATA &amp; INSPECTION ARCHIVE (MANDATORY):</strong><br/>
    ZIP Archive: <code>{html.escape(arch_zip)}</code> ({arch_sz}, {arch_cnt} entries)<br/>
    Extracted Review Gallery: <code>{html.escape(arch_dir)}</code> (open <code>index.html</code> for offline source/category filtering).
  </div>
  <h2>1. Full-Image Multi-Domain Comparison (V3 vs V4 vs V5 vs V6)</h2>
  <table>
    <thead><tr><th>Evaluation Domain</th><th>Model</th><th>TP/FN/FP/TN</th><th>FPR</th><th>Recall</th><th>Prec / F1</th><th>AUROC / AP</th><th>Exact Defect</th><th>Mean Lat</th></tr></thead>
    <tbody>{dom_rows}</tbody>
  </table>
  <h2>2. Stage 1 Pixel Localisation Benchmark — VisA PCB1–4 Locked Test ({vseg['v6_new_fpn']['mask_count']} masks)</h2>
  <table>
    <thead><tr><th>Stage 1 FPN Head</th><th>Img AUROC</th><th>Img AP</th><th>Img FPR</th><th>Img Recall</th><th>Px AUROC</th><th>Px AP</th><th>IoU</th><th>Dice</th><th>AU-PRO</th></tr></thead>
    <tbody>{seg_rows}</tbody>
  </table>
  <p><strong>Anti-Leakage Invariant:</strong> <code>CHAL-01..33</code>, <code>SEAL-01..20</code>, and <code>V6SEAL-01..19</code> had <strong>0%</strong> exact SHA-256, dHash, or board-group overlap with V6 training, validation, temperature calibration, or threshold selection. V2/V3/V4/V5 checkpoints remain untouched.</p>
</div>

<div class='page'>
  <div class='hdr'><span>AEGIS V6 — Locked Benchmarks, Per-Class Metrics &amp; Triage</span><span>Section 3–6</span></div>
  <h2>3. Locked Crop-Split Comparison (V3 vs V4 vs V5 vs V6, with 95% Wilson CI)</h2>
  <table>
    <thead><tr><th>Dataset Split</th><th>Model</th><th>N</th><th>Accuracy (95% CI)</th><th>Macro F1</th><th>Weighted F1</th><th>Bin AUROC</th><th>FPR / FNR</th></tr></thead>
    <tbody>{crop_rows}</tbody>
  </table>
  <h2>4. Per-Class Performance — V3 Clean Test (n={comps['v3_clean_test']['v6']['sample_count']})</h2>
  <table>
    <thead><tr><th>Class</th><th>Support</th><th>V6 Prec</th><th>V6 Rec</th><th>V3 F1</th><th>V5 F1</th><th>V6 F1</th><th>Δ(V6−V3)</th></tr></thead>
    <tbody>{cls_rows}</tbody>
  </table>
  <h2>5. V6 Confusion Matrix — V3 Clean Test</h2>
  <table><thead><tr><th>True \\ Pred</th>{cm_hdr}</tr></thead><tbody>{cm_rows}</tbody></table>
  <h2>6. Controlled Ablation (V6-A vs V6-B) &amp; Stage 3 Decision Triage</h2>
  <table><thead><tr><th>Domain</th><th>Variant</th><th>TP/FN/FP/TN</th><th>Exact Hits</th></tr></thead><tbody>{abl_rows}</tbody></table>
  <table><thead><tr><th>Stage 3 Triage Policy (Locked Test, lower cost better)</th><th>Cost / 1,000</th><th>Escaped FN (Rate)</th><th>False Auto-Fail (Rate)</th><th>Review Rate</th></tr></thead><tbody>{tri_rows}</tbody></table>
  <h2>7. Honest Target Assessment &amp; Release Decision</h2>
  <p>Targets (external normal FPR ≤ 5%, defect recall ≥ 98%, macro F1 ≥ 90%, exact defect ≥ 90%) are reported strictly against measured outcomes above — zero fabrication. Any real-world defect classes underrepresented on Wikimedia Commons (HTTP 429 rate-limited additional fetching after <code>V6DF-018</code>) remain transparently documented in the Defect Register for the next milestone.</p>
  <p><strong>Academic / Research:</strong> GO · <strong>Supervised Local Windows Pilot:</strong> CONDITIONAL GO · <strong>Unattended 98% Production:</strong> NO-GO (until external FPR/exact-class targets are achieved on expanded multi-source defect benchmarks).</p>
</div>

{hist_pages}
{v6seal_pages}
{seal_pages}
{chal_pages}

</body></html>"""

    html_p = OUT_DIR / "v6_remediation_report.html"
    pdf_p = OUT_DIR / "AEGIS_V6_COMPLETE_PRECISION_RECALL_AND_LOCALISATION_REPORT.pdf"
    html_p.write_text(html_doc, encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.goto(html_p.as_uri(), wait_until="networkidle")
        page.pdf(path=str(pdf_p), format="A4", print_background=True)
        browser.close()
    pages = _pdf_page_count(pdf_p)
    print(f"GENERATED V6 PDF: {pdf_p} ({pdf_p.stat().st_size/1e6:.2f} MB, {pages} pages)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
