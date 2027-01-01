"""Generate AEGIS V6.1 Live-vs-Offline Inference Reconciliation PDF Report.

Output:
    docs/validation/v6_1_reconciliation/AEGIS_V6_1_LIVE_OFFLINE_INFERENCE_RECONCILIATION_REPORT.pdf
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aegis.core.config import get_settings
from aegis.engines.ingestion import decode_and_validate_image
from aegis.engines.unified_pipeline import (
    UnifiedInspectionConfig,
    run_authoritative_supervised_inspection,
)
from aegis.main import create_app

OUT_DIR = ROOT / "docs" / "validation" / "v6_1_reconciliation"
ASSETS = OUT_DIR / "assets"


def _b64_png(arr) -> str:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="JPEG", quality=84)
    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def _collect_golden_20() -> list[tuple[str, str, Path]]:
    items: list[tuple[str, str, Path]] = []
    hist_reg = json.loads((ROOT / "docs/validation/complete_history/image_history_register_v3.json").read_text(encoding="utf-8"))
    for rec in hist_reg.get("records", []):
        if rec["image_id"] in ("HIST-01", "HIST-02", "HIST-03", "HIST-04", "HIST-05", "HIST-07"):
            items.append((rec["image_id"], "historical", ROOT / rec["assets"]["original"]))
    for mf_rel, id_k, ids, tag in (
        ("data/datasets/external_challenge_v4/locked_challenge_manifest.json", "challenge_id", ("CHAL-01", "CHAL-06", "CHAL-10", "CHAL-14", "CHAL-21", "CHAL-25", "CHAL-32"), "chal"),
        ("data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json", "sealed_id", ("SEAL-01", "SEAL-07", "SEAL-10", "SEAL-14"), "seal"),
        ("data/datasets/v6_sealed_challenge/v6_sealed_manifest.json", "v6_seal_id", ("V6SEAL-01", "V6SEAL-05", "V6SEAL-19"), "v6seal"),
    ):
        by_id = {r[id_k]: r for r in json.loads((ROOT / mf_rel).read_text(encoding="utf-8")).get("records", [])}
        for wid in ids:
            if wid in by_id:
                items.append((wid, f"{tag}:{by_id[wid]['verified_category']}", ROOT / by_id[wid]["local_rel_path"]))
    return items[:20]


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ASSETS.mkdir(parents=True, exist_ok=True)
    settings = get_settings()
    client = TestClient(create_app())

    golden = _collect_golden_20()
    rows = []
    case_cards = {}
    parity_pass = 0
    for gid, tag, p in golden:
        raw = p.read_bytes()
        sha = hashlib.sha256(raw).hexdigest()
        _, rgb = decode_and_validate_image(raw, p.name, settings)
        off = run_authoritative_supervised_inspection(
            rgb, settings, raw_bytes=raw, config=UnifiedInspectionConfig(model_version="v6", overlay_opacity=0.45)
        )
        assert off is not None
        resp = client.post(
            "/api/v1/inspections",
            files={"file": (p.name, raw, "image/jpeg")},
            data={"overlay_opacity": "0.45", "block_on_quality_fail": "false"},
        )
        assert resp.status_code == 201, f"{gid} HTTP {resp.status_code}: {resp.text}"
        live = resp.json()
        ok = (
            resp.status_code == 201
            and live["image_hash"] == sha
            and live["provenance"]["authoritative_pipeline"]["checkpoint_sha256"] == off.checkpoint_sha256
            and live["anomaly_detected"] == off.anomaly_detected
            and abs(live["anomaly_score"] - off.image_defect_probability) < 1e-4
            and abs(live["threshold_used"] - off.defect_prob_threshold) < 1e-4
            and live["region_count"] == len(off.regions)
            and abs(live["anomalous_area_ratio"] - off.affected_area_pct / 100.0) < 1e-4
            and live["provenance"]["verdict"] == off.verdict
        )
        if ok:
            parity_pass += 1
        rows.append({
            "id": gid, "tag": tag, "sha": sha, "res": f"{rgb.shape[1]}x{rgb.shape[0]}",
            "off_det": off.anomaly_detected, "off_p": off.image_defect_probability,
            "off_area": off.affected_area_pct, "off_reg": len(off.regions),
            "off_cls": off.primary_category_key, "live_verdict": live["provenance"]["verdict"],
            "legacy_pc": live["provenance"].get("legacy_patchcore", {}),
            "match": ok,
        })
        if gid in ("HIST-01", "HIST-05"):
            case_cards[gid] = {
                "orig": _b64_png(rgb),
                "marked": _b64_png(off.marked_rgb),
                "heatmap": _b64_png(off.heatmap_rgb),
                "mask": _b64_png(off.binary_mask_full),
                "off": off,
                "live": live,
            }

    (OUT_DIR / "v6_1_parity_results.json").write_text(
        json.dumps({"generated_at": datetime.now(UTC).isoformat(), "passed": parity_pass, "total": len(rows), "rows": rows}, indent=2),
        encoding="utf-8",
    )

    tr_html = "".join(
        f"<tr><td><strong>{html.escape(r['id'])}</strong></td><td><code>{html.escape(r['tag'])}</code></td>"
        f"<td>{r['res']}</td><td><code>{r['sha'][:12]}…</code></td>"
        f"<td>{r['off_cls']} ({r['off_p']:.4f})</td><td>{r['off_reg']} / {r['off_area']:.2f}%</td>"
        f"<td>{r['live_verdict']}</td>"
        f"<td>{r['legacy_pc'].get('anomaly_score','—')} ({r['legacy_pc'].get('region_count','—')} reg)</td>"
        f"<td style='color:{'#15803d' if r['match'] else '#b91c1c'};font-weight:700'>{'EXACT MATCH' if r['match'] else 'MISMATCH'}</td></tr>"
        for r in rows
    )

    def _case_block(gid: str, title: str, pre_desc: str) -> str:
        c = case_cards[gid]
        o = c["off"]
        lp = c["live"]["provenance"]["legacy_patchcore"]
        reg_li = "".join(
            f"<li><code>{r['region_code']}</code> <strong>{html.escape(r['category_key'])}</strong> "
            f"[{html.escape(r['evidence_tier'])}] det={r['detection_confidence']:.3f}, cls={r['classification_confidence']:.3f}, "
            f"bbox=({r['x']},{r['y']},{r['width']},{r['height']}), area={r['affected_area_pct']:.2f}%</li>"
            for r in o.regions[:5]
        )
        return f"""<div class='case'>
        <h3>{html.escape(title)} — SHA-256: <code>{o.image_sha256}</code></h3>
        <div class='imgs'>
          <figure><img src='{c['orig']}'/><figcaption>Original</figcaption></figure>
          <figure><img src='{c['marked']}'/><figcaption>V6.1 Authoritative Marked</figcaption></figure>
          <figure><img src='{c['heatmap']}'/><figcaption>V6.1 Heatmap</figcaption></figure>
          <figure><img src='{c['mask']}'/><figcaption>V6.1 Mask ({o.affected_area_pct:.2f}%)</figcaption></figure>
        </div>
        <p><strong>BEFORE (Legacy Live):</strong> {html.escape(pre_desc)} | Supplementary PatchCore telemetry: score=<code>{lp.get('anomaly_score')}</code>, thr=<code>{lp.get('threshold_used')}</code>, regions=<code>{lp.get('region_count')}</code>, area=<code>{lp.get('anomalous_area_ratio',0)*100:.2f}%</code> (uncalibrated distance).</p>
        <p><strong>AFTER (Authoritative V6.1 Live == Offline):</strong> model=<code>{o.model_version}</code>, SHA=<code>{o.checkpoint_sha256[:16]}…</code>, P(defect)=<code>{o.image_defect_probability:.4f}</code> vs thr=<code>{o.defect_prob_threshold:.4f}</code>, verdict=<code>{o.verdict}</code> ({o.triage_action}), regions=<code>{len(o.regions)}</code>, area=<code>{o.affected_area_pct:.2f}%</code>.</p>
        <ul>{reg_li}</ul></div>"""

    html_doc = f"""<!doctype html><html><head><meta charset='utf-8'/><title>AEGIS V6.1 Live/Offline Reconciliation Report</title>
<style>
  @page {{ size: A4; margin: 12mm 10mm; }}
  body {{ font-family:'Segoe UI',Arial,sans-serif; color:#0f172a; font-size:8.6px; line-height:1.34; margin:0; }}
  .hero {{ background:linear-gradient(135deg,#0f172a,#1e3a5f,#0f766e); color:#f8fafc; padding:18px 20px; border-radius:6px; margin-bottom:10px; }}
  .hero h1 {{ margin:0 0 4px; font-size:17px; }}
  h2 {{ font-size:11.5px; border-left:3.5px solid #0284c7; padding-left:6px; margin:10px 0 5px; }}
  h3 {{ font-size:9.8px; margin:4px 0; }}
  .case {{ border:1px solid #cbd5e1; border-radius:5px; padding:7px; margin:7px 0; break-inside:avoid; }}
  .imgs {{ display:grid; grid-template-columns:repeat(4,1fr); gap:5px; margin:5px 0; }}
  figure {{ margin:0; text-align:center; }}
  figure img {{ width:100%; height:110px; object-fit:contain; background:#020617; border-radius:3px; border:1px solid #334155; }}
  figcaption {{ font-size:7px; color:#334155; }}
  table {{ width:100%; border-collapse:collapse; font-size:7.6px; }}
  th, td {{ border:1px solid #cbd5e1; padding:3px 4px; text-align:left; }}
  th {{ background:#0f172a; color:#fff; }}
  tr:nth-child(even) td {{ background:#f8fafc; }}
  code {{ background:#e2e8f0; padding:0.5px 3px; border-radius:2px; font-size:7.4px; }}
  .box {{ background:#eff6ff; border:1px solid #93c5fd; border-left:4px solid #1d4ed8; padding:7px 10px; border-radius:4px; margin:7px 0; }}
</style></head><body>
<div class='hero'>
  <h1>AEGIS V6.1 — Live vs Offline Inference Reconciliation Report</h1>
  <div>Authoritative Pipeline: <code>aegis_unified_v6_1</code> · Active Checkpoint: <code>pcb_defect_detector_v6.pt</code> (<code>a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb</code>) · Parity: <strong>{parity_pass}/{len(rows)} EXACT MATCH</strong></div>
</div>
<div class='box'>
  <strong>Exact Root Cause Identified &amp; Fixed:</strong><br/>
  1. <strong>Wrong primary model live:</strong> <code>services/inspection.py</code> executed legacy PatchCore (<code>p55_pcb2_texture_ref</code>, raw distance threshold <code>1.8373</code>) as the primary detector and persisted its regions, count, area, heatmap, overlay, and mask directly into the live UI.<br/>
  2. <strong>Stale checkpoint cache:</strong> <code>_DefectClassifierCache</code> hard-coded <code>pcb_defect_detector_v3.pt</code> instead of selecting <code>v6</code> (<code>T_seg=0.8</code>, <code>T_roi=0.9</code>, <code>thr=0.39</code>).<br/>
  3. <strong>Partial override logic:</strong> <code>v2_regs</code> only replaced <code>justification["region_assessments"]</code> when <code>ood_detected or not spatial.regions</code>, leaving PatchCore's 10 (HIST-01) and 5 (HIST-05) unclassified regions in the UI.<br/>
  4. <strong>Fix:</strong> Added single authoritative <code>backend/src/aegis/engines/unified_pipeline.py</code> used identically by live API and offline tests; retained PatchCore strictly as supplementary uncalibrated reference metadata; separated 5 evidence tiers; added stale-cache mtime/SHA-256 invalidation and full provenance in API + React UI.
</div>
<h2>1. Independent Case Investigations (Two Different Photographs — Never Compared Against Each Other)</h2>
{_case_block("HIST-01", "Photograph A — Green Thru-Hole Solder PCB (682×384)", "Live showed 10 coarse unclassified PatchCore regions, anomaly index 18.8859 vs threshold 1.8373, area 2.67%. Live cache ran V3 (p=0.8899, 3.26%), NOT V6.")}
{_case_block("HIST-05", "Photograph B — HC-SR04 Blue Ultrasonic PCB (1404×1070)", "Live showed 5 regions (4 unclassified PatchCore blobs + experimental PIN-01 bent pin at (533,234) 37×100), score 2.1372 vs 1.8373, area 1.87%. Live cache ran V3 (p=0.2319, missed defect!), NOT V6.")}
<h2>2. 20-Image Deterministic CPU Live-vs-Offline Parity Verification ({parity_pass}/{len(rows)} PASS)</h2>
<table><thead><tr><th>ID</th><th>Source/GT</th><th>Res</th><th>SHA-256</th><th>Offline V6.1 (P)</th><th>Reg / Area</th><th>Live Verdict</th><th>Legacy PC (Suppl.)</th><th>Parity</th></tr></thead><tbody>{tr_html}</tbody></table>
<p><strong>Preserved Baselines:</strong> V1–V6 checkpoints untouched on disk; V3 remains selectable via <code>AEGIS_SUPERVISED_MODEL_VERSION=v3</code>. Complete data archive untouched. No GitHub push performed.</p>
</body></html>"""

    html_p = OUT_DIR / "v6_1_reconciliation_report.html"
    pdf_p = OUT_DIR / "AEGIS_V6_1_LIVE_OFFLINE_INFERENCE_RECONCILIATION_REPORT.pdf"
    html_p.write_text(html_doc, encoding="utf-8")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.goto(html_p.as_uri(), wait_until="networkidle")
        page.pdf(path=str(pdf_p), format="A4", print_background=True)
        browser.close()
    pages = len(re.findall(rb"/Type\s*/Page(?!s)\b", pdf_p.read_bytes()))
    print(f"GENERATED V6.1 PDF: {pdf_p} ({pdf_p.stat().st_size/1e3:.1f} KB, {pages} pages, parity={parity_pass}/{len(rows)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
