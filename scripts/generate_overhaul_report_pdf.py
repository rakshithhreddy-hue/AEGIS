"""Generate AEGIS Industrial Inspection Reliability Overhaul PDF Report."""

from __future__ import annotations

import base64
import html
import json
import subprocess
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "validation" / "industrial_overhaul"
ORIG_DIR = ROOT / "docs" / "validation" / "five_image_independent_validation" / "originals"
BEFORE_OV_DIR = ROOT / "docs" / "validation" / "five_image_independent_validation" / "overlays"
AFTER_DIR = OUT_DIR / "five_image_after"


def _b64_img(path: Path) -> str:
    if not path.exists():
        return ""
    ext = path.suffix.lower().lstrip(".")
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{data}"


def _git_head() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def main() -> int:
    summary = json.loads((OUT_DIR / "overhaul_evaluation_summary.json").read_text(encoding="utf-8"))
    manifest = json.loads((OUT_DIR / "dataset_manifest.json").read_text(encoding="utf-8"))
    head = _git_head()

    pcb1 = summary["pcb1_benchmark"]
    pcb2 = summary["pcb2_benchmark"]
    five = summary["five_image_comparison"]

    # Build Before-vs-After 5-image pages
    orig_files = sorted(ORIG_DIR.glob("img*.jpg"))
    before_results_dir = ROOT / "docs" / "validation" / "five_image_independent_validation" / "aegis_results"

    five_pages_html = []
    for row, orig_p in zip(five, orig_files):
        idx = row["image_index"]
        before_ov = BEFORE_OV_DIR / f"img{idx}_overlay.png"
        before_mk = BEFORE_OV_DIR / f"img{idx}_mask.png"
        after_ov = AFTER_DIR / f"img{idx}_overlay.png"
        after_mk = AFTER_DIR / f"img{idx}_mask.png"
        after_marked = AFTER_DIR / f"img{idx}_marked.png"

        b = row["before"]
        a = row["after"]
        just = a["justification"]
        reg_rows = "".join(
            f"<li><strong>{html.escape(str(r.get('region_code', '')))}</strong> "
            f"({html.escape(str(r.get('short_label', '')))}): "
            f"{html.escape(str(r.get('defect_category', '')))} · "
            f"{html.escape(str(r.get('location', '')))} · "
            f"{r.get('area_px', 0)} px ({r.get('area_pct', 0)}%) — "
            f"{html.escape(str(r.get('visual_evidence', '')))}</li>"
            for r in just.get("region_assessments", [])[:4]
        )

        five_pages_html.append(f"""
        <div class="page">
          <div class="header-bar">
            <span>AEGIS — Industrial Reliability Overhaul</span>
            <span>Five-Image Diagnostic: Image {idx}</span>
          </div>
          <h2>Image {idx}: {html.escape(row['filename'])}</h2>
          <p class="meta">Dimensions: {row['dimensions']} · SHA-256: <code>{row['sha256'][:24]}...</code> · Formal Ground Truth: <strong>UNKNOWN</strong> (visual assessment only)</p>

          <div class="grid-3">
            <div class="img-box">
              <div class="img-cap">Original Photograph</div>
              <img src="{_b64_img(orig_p)}" />
            </div>
            <div class="img-box">
              <div class="img-cap">BEFORE Overlay ({b['affected_area_pct']}% area)</div>
              <img src="{_b64_img(before_ov)}" />
            </div>
            <div class="img-box">
              <div class="img-cap">AFTER Marked Defects ({a['affected_area_pct']}% peak, {a['verdict']})</div>
              <img src="{_b64_img(after_marked)}" />
            </div>
          </div>

          <div class="grid-2" style="margin-top: 8px;">
            <div class="img-box">
              <div class="img-cap">AFTER Heatmap Overlay</div>
              <img src="{_b64_img(after_ov)}" style="max-height:130px;" />
            </div>
            <div class="img-box">
              <div class="img-cap">AFTER Binary Mask ({a['affected_area_pct']}%, reliable={a['area_reliable']})</div>
              <img src="{_b64_img(after_mk)}" style="max-height:130px;" />
            </div>
          </div>

          <table>
            <thead>
              <tr><th>Metric / Gate</th><th>BEFORE (Baseline)</th><th>AFTER (Overhaul)</th></tr>
            </thead>
            <tbody>
              <tr><td>Operational Verdict / State</td><td>{html.escape(str(b['reliability_state']))}</td><td><strong>{html.escape(str(a['verdict']))}</strong></td></tr>
              <tr><td>Anomaly Score / Threshold</td><td>{b['anomaly_score']} / {b['threshold']} (uncalibrated)</td><td>{a['anomaly_score']} / {a['threshold']} (uncalibrated)</td></tr>
              <tr><td>Regions / Affected Area %</td><td>{b['regions']} region(s) · <strong>{b['affected_area_pct']}%</strong></td><td>{a['regions']} region(s) · <strong>{a['affected_area_pct']}%</strong> (reliable={a['area_reliable']})</td></tr>
              <tr><td>OOD / Mask Sanity / Markup</td><td>Not implemented</td><td>OOD={a['ood_detected']} · MaskSanity={a['mask_sanity_warning']} · Markup={a['markup_detected']}</td></tr>
              <tr><td>Semantic Diagnosis</td><td>None</td><td>{html.escape(str(a['overall_defect_category']))}</td></tr>
            </tbody>
          </table>

          <div class="callout">
            <strong>Justification:</strong> {html.escape(str(just.get('summary', '')))}
            {f'<ul style="margin:4px 0 0 16px;padding:0;">{reg_rows}</ul>' if reg_rows else ''}
          </div>
        </div>
        """)

    def _bench_row(name: str, b: dict) -> str:
        m = b["test_image_metrics"]
        px = b["test_pixel_metrics"]
        return f"""
        <tr>
          <td><strong>{html.escape(name)}</strong><br/><span class="muted">{html.escape(b['extractor'])} ({b['image_size']}px, g={b['grid_size']})</span></td>
          <td>{m['auroc']} / {m['average_precision']}</td>
          <td>P={m['precision']} · R={m['recall']} · F1={m['f1']} · FPR={m['fpr']}</td>
          <td>TP={m['tp']} TN={m['tn']} FP={m['fp']} FN={m['fn']}</td>
          <td>PxAUROC={px.get('mean_pixel_auroc')} · PxAP={px.get('mean_pixel_ap')} · AUPRO={px.get('mean_pro_auc')}</td>
          <td>IoU={b['test_mask_iou_mean']} · Dice={b['test_mask_dice_mean']}</td>
          <td>{b['ood_control_visa_candle']['caught_as_ood']}/{b['ood_control_visa_candle']['tested']} OOD · {b['markup_stress_test']['caught_as_markup']}/{b['markup_stress_test']['tested']} Markup</td>
        </tr>
        """

    html_doc = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  @page {{ size: A4; margin: 12mm; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #0f172a; font-size: 10.5px; line-height: 1.4; margin: 0; }}
  .page {{ page-break-after: always; }}
  .page:last-child {{ page-break-after: auto; }}
  .header-bar {{ display: flex; justify-content: space-between; font-size: 9px; color: #64748b; border-bottom: 1px solid #cbd5e1; padding-bottom: 4px; margin-bottom: 10px; }}
  h1 {{ font-size: 22px; color: #0f172a; margin: 12px 0 6px; }}
  h2 {{ font-size: 15px; color: #0f172a; margin: 10px 0 6px; border-left: 4px solid #0284c7; padding-left: 8px; }}
  h3 {{ font-size: 12px; color: #1e293b; margin: 8px 0 4px; }}
  .meta {{ font-size: 9.5px; color: #475569; margin: 2px 0 8px; }}
  .muted {{ color: #64748b; font-size: 9px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 8px 0; font-size: 9.5px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 5px 6px; text-align: left; vertical-align: top; }}
  th {{ background: #f1f5f9; font-weight: 600; }}
  .callout {{ background: #f8fafc; border: 1px solid #cbd5e1; border-left: 4px solid #0284c7; padding: 7px 10px; margin: 8px 0; border-radius: 3px; font-size: 9.5px; }}
  .warn-box {{ background: #fffbeb; border: 1px solid #fcd34d; border-left: 4px solid #d97706; padding: 8px 10px; margin: 8px 0; border-radius: 3px; font-size: 9.5px; }}
  .grid-3 {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }}
  .grid-2 {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px; }}
  .img-box {{ border: 1px solid #cbd5e1; padding: 4px; text-align: center; background: #fff; }}
  .img-box img {{ max-width: 100%; max-height: 155px; object-fit: contain; }}
  .img-cap {{ font-size: 8.5px; font-weight: 600; color: #334155; margin-bottom: 3px; }}
  code {{ background: #f1f5f9; padding: 1px 4px; border-radius: 3px; font-size: 9px; }}
</style>
</head>
<body>
  <div class="page">
    <div class="header-bar"><span>AEGIS — Spatial Intelligence</span><span>Engineering Reliability Overhaul Report</span></div>
    <h1>AEGIS — Industrial Inspection Reliability Overhaul</h1>
    <p class="meta">Repository Commit: <code>{head}</code> · Generated: {html.escape(summary['generated_at'])} · Scope: Evidence-led Remediation of E1–E9</p>

    <div class="callout">
      <strong>Executive Summary:</strong> This overhaul investigated and remediated the localisation collapse, silent out-of-domain false alarms, digital markup contamination, unclear area semantics, and missing uncertainty/semantic honesty gates identified in <em>AEGIS_Previous_Diagnostics_Error_Analysis_READABLE.pdf</em> (E1–E9). No metrics or ground-truth labels were fabricated.
    </div>

    <h2>1. Root-Cause Diagnosis (E1–E9) Tied to Code</h2>
    <table>
      <thead><tr><th>Issue</th><th>Verified Root Cause in Code</th><th>Implemented Correction</th></tr></thead>
      <tbody>
        <tr><td><strong>E1 / E5</strong> Localisation collapse &amp; 100% area</td><td><code>spatial.py</code> applied the image-level distance threshold directly to <code>smooth</code>. On cross-domain images where 100% of non-padded PCB patches exceeded <code>1.8373</code>, the entire frame became 1 connected component (<code>anomalous_area_ratio=1.0</code>).</td><td>Added <code>max_plausible_area_ratio=0.35</code> mask sanity gate, capped adaptive local-contrast fallback, and explicit <code>defective_mask_pixels / valid_inspection_pixels * 100</code> with <code>area_reliable</code> flag.</td></tr>
        <tr><td><strong>E2 / E6</strong> Domain shift &amp; no abstention</td><td><code>inspection.py</code> had no valid-content OOD gate and forced <code>anomalous</code> even when &gt;50% of valid patches exceeded threshold or scores were cross-SKU.</td><td>Added <code>assess_domain_shift()</code> in <code>reliability.py</code> inspecting valid non-letterbox patches and enforcing <code>PASS / FAIL / REVIEW_REQUIRED</code>.</td></tr>
        <tr><td><strong>E3</strong> No semantic diagnosis</td><td>Output contained only raw distance score and bounding boxes with no physical cues or uncertainty disclaimer.</td><td>Added <code>build_inspection_justification()</code> extracting visual cues and reporting <code>ANOMALY DETECTED — DEFECT TYPE UNCONFIRMED — HUMAN INSPECTION REQUIRED</code> without inventing defect classes.</td></tr>
        <tr><td><strong>E4</strong> Markup contamination</td><td>Hand-drawn yellow arrow in Image 2 biased Lab/chroma texture features without warning.</td><td>Added <code>detect_markup_contamination()</code> in <code>reliability.py</code> flagging hyper-saturated low-variance synthetic overlays and forcing <code>REVIEW_REQUIRED</code>.</td></tr>
        <tr><td><strong>E7–E9</strong> Comparator, GT &amp; scope</td><td>Five external photos lack physical/IPC-A-610/X-ray ground truth; external API keys absent.</td><td>Kept five-image formal GT as <code>UNKNOWN</code> and external comparators as <code>NOT TESTED</code>; evaluated held-out <code>visa_pcb1</code>, <code>visa_pcb2</code>, and <code>visa_candle</code> OOD controls.</td></tr>
      </tbody>
    </table>

    <h2>2. Held-Out Benchmark &amp; Stress-Test Results (Sealed Test Splits)</h2>
    <table>
      <thead>
        <tr>
          <th>Dataset / Model</th>
          <th>Img AUROC / AP</th>
          <th>P / R / F1 / FPR</th>
          <th>Confusion Matrix</th>
          <th>Pixel Metrics</th>
          <th>Mask IoU / Dice</th>
          <th>OOD &amp; Markup Gates</th>
        </tr>
      </thead>
      <tbody>
        {_bench_row("VisA PCB1", pcb1)}
        {_bench_row("VisA PCB2", pcb2)}
      </tbody>
    </table>
    <p class="muted">Threshold calibration performed strictly on <code>val</code> split via Youden's J. Held-out <code>test</code> split (30 normal + 30 anomaly) remained sealed until evaluation.</p>

    <div class="warn-box">
      <strong>WHAT AEGIS GETS WRONG (Honest Remaining Limitations):</strong>
      <ul style="margin: 4px 0 0 16px; padding: 0;">
        <li><strong>Image 5 (HC-SR04) OOD Miss:</strong> Scored <code>2.1372</code> vs <code>1.8373</code> (1.163×, just outside the ±15% borderline band) with valid-patch median <code>0.224</code> (&lt; threshold), so it was flagged <code>FAIL</code> instead of <code>REVIEW_REQUIRED</code>. Texture-only OOD gating cannot reliably detect different PCB SKUs whose background texture resembles the reference set; explicit SKU/product-family metadata enforcement is required.</li>
        <li><strong>PCB1 MobileNetV3 OOD Control Miss:</strong> Caught <code>0/20</code> <code>visa_candle</code> images as OOD under the <code>valid_patch_median &gt;= threshold</code> rule because MobileNetV3's calibrated threshold (<code>10.6721</code>) is higher than the global candle patch median, whereas PCB2 texture caught <code>20/20</code>.</li>
        <li><strong>Coarse Pixel Localisation (IoU/Dice):</strong> Held-out mean mask IoU remains low (<code>0.0184</code> on PCB1 at 32×32 grid, <code>0.1603</code> on PCB2 at 16×16 grid) because coarse patch grids blur tiny defects (&lt;0.2% area).</li>
        <li><strong>No Supervised Defect Classifier:</strong> AEGIS cannot autonomously distinguish excess solder, void, burn, or bent pins; it intentionally withholds confirmed class names and requires human verification.</li>
      </ul>
    </div>
  </div>

  {''.join(five_pages_html)}
</body>
</html>
"""
    html_path = OUT_DIR / "overhaul_report.html"
    pdf_path = OUT_DIR / "AEGIS_INDUSTRIAL_RELIABILITY_OVERHAUL_REPORT.pdf"
    html_path.write_text(html_doc, encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.goto(html_path.as_uri(), wait_until="networkidle")
        page.pdf(path=str(pdf_path), format="A4", print_background=True)
        browser.close()

    print(f"Generated PDF: {pdf_path} ({pdf_path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
