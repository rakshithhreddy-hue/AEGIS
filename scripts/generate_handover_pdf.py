"""Generate a neat 5-page AEGIS Handover Summary PDF using Playwright + Edge."""

from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>AEGIS — Project Handover Summary</title>
<style>
  @page {
    size: A4 portrait;
    margin: 14mm 14mm 14mm 14mm;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "Segoe UI", system-ui, -apple-system, Roboto, sans-serif;
    color: #1e293b;
    background: #ffffff;
    font-size: 9.2pt;
    line-height: 1.42;
  }
  .page {
    page-break-after: always;
    position: relative;
    min-height: 266mm;
    padding-bottom: 10mm;
  }
  .page:last-child { page-break-after: auto; }
  .footer {
    position: absolute;
    bottom: 0;
    left: 0;
    right: 0;
    border-top: 1px solid #cbd5e1;
    padding-top: 4px;
    display: flex;
    justify-content: space-between;
    font-size: 7.6pt;
    color: #64748b;
  }
  .hero {
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
    color: #ffffff;
    padding: 18px 20px;
    border-radius: 8px;
    margin-bottom: 14px;
  }
  .hero .eyebrow {
    font-size: 7.8pt;
    letter-spacing: 1.4px;
    text-transform: uppercase;
    color: #93c5fd;
    font-weight: 700;
    margin-bottom: 4px;
  }
  .hero h1 { font-size: 20pt; font-weight: 800; letter-spacing: -0.3px; margin-bottom: 4px; }
  .hero p { font-size: 9.6pt; color: #dbeafe; }
  .page-header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 2px solid #1e3a8a;
    padding-bottom: 5px;
    margin-bottom: 12px;
  }
  .page-header h2 { font-size: 13.5pt; color: #0f172a; font-weight: 800; }
  .page-header span { font-size: 8pt; color: #64748b; font-weight: 600; text-transform: uppercase; }
  h3 {
    font-size: 10pt;
    color: #1e3a8a;
    font-weight: 700;
    margin: 12px 0 5px 0;
    border-left: 3px solid #2563eb;
    padding-left: 7px;
  }
  p { margin-bottom: 6px; }
  ul { margin: 4px 0 8px 16px; }
  li { margin-bottom: 3px; }
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin: 10px 0 14px 0;
  }
  .kpi {
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-top: 3px solid #2563eb;
    border-radius: 6px;
    padding: 9px 10px;
  }
  .kpi .val { font-size: 14pt; font-weight: 800; color: #0f172a; }
  .kpi .lbl { font-size: 7.4pt; color: #475569; text-transform: uppercase; letter-spacing: 0.4px; margin-top: 2px; }
  .meta-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 6px 14px;
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 10px 12px;
    margin-bottom: 12px;
    font-size: 8.6pt;
  }
  .meta-grid strong { color: #0f172a; }
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 6px 0 10px 0;
    font-size: 8pt;
  }
  th, td {
    border: 1px solid #cbd5e1;
    padding: 4.5px 6px;
    text-align: left;
    vertical-align: top;
  }
  th {
    background: #0f172a;
    color: #ffffff;
    font-weight: 700;
    font-size: 7.6pt;
  }
  tr:nth-child(even) td { background: #f8fafc; }
  tr.highlight td { background: #eff6ff; font-weight: 600; }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .badge {
    display: inline-block;
    padding: 1.5px 5px;
    border-radius: 4px;
    font-size: 6.9pt;
    font-weight: 700;
    text-transform: uppercase;
  }
  .b-ok { background: #dcfce7; color: #166534; }
  .b-warn { background: #fef3c7; color: #92400e; }
  .b-rej { background: #fee2e2; color: #991b1b; }
  .b-info { background: #dbeafe; color: #1e40af; }
  .callout {
    background: #eff6ff;
    border-left: 4px solid #2563eb;
    padding: 8px 11px;
    border-radius: 0 6px 6px 0;
    margin: 8px 0 10px 0;
    font-size: 8.5pt;
  }
  .callout-warn {
    background: #fffbeb;
    border-left: 4px solid #d97706;
    padding: 8px 11px;
    border-radius: 0 6px 6px 0;
    margin: 8px 0 10px 0;
    font-size: 8.5pt;
  }
  .code-box {
    background: #0f172a;
    color: #e2e8f0;
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 7.6pt;
    padding: 9px 11px;
    border-radius: 6px;
    white-space: pre-wrap;
    word-break: break-word;
    margin: 6px 0 10px 0;
    line-height: 1.45;
  }
  .bar-row {
    display: grid;
    grid-template-columns: 155px 1fr 48px;
    align-items: center;
    gap: 8px;
    margin-bottom: 5px;
    font-size: 7.9pt;
  }
  .bar-track {
    height: 10px;
    background: #e2e8f0;
    border-radius: 5px;
    overflow: hidden;
  }
  .bar-fill { height: 100%; background: #2563eb; border-radius: 5px; }
  .bar-fill-green { background: #16a34a; }
  .bar-fill-amber { background: #d97706; }
  code {
    font-family: "Cascadia Code", Consolas, monospace;
    background: #f1f5f9;
    padding: 0.5px 3px;
    border-radius: 3px;
    font-size: 7.8pt;
  }
  .two-col {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .card {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 9px 11px;
    background: #f8fafc;
  }
</style>
</head>
<body>

<!-- PAGE 1 -->
<div class="page">
  <div class="hero">
    <div class="eyebrow">Engineering Handover &amp; Continuity Dossier</div>
    <h1>AEGIS — Spatial Intelligence</h1>
    <p>Local-first, software-only, image-only industrial visual anomaly detection, spatial defect localisation, reliability evaluation, and evidence-backed inspection platform.</p>
  </div>

  <div class="meta-grid">
    <div><strong>Project Root:</strong> <code>F:\ENGINEERING PROJECTS\AEGIS</code></div>
    <div><strong>Handover Date:</strong> 2026-12-21 (IST)</div>
    <div><strong>Git Branch:</strong> <code>master</code></div>
    <div><strong>Remote Status:</strong> Ahead by 18 commits (<strong>NOT pushed</strong>)</div>
    <div><strong>Last Committed HEAD:</strong> <code>2c6ce2d</code> (Phase 15)</div>
    <div><strong>Stop Point:</strong> Phase 16 experiments done; doc/commit pending</div>
  </div>

  <div class="kpi-grid">
    <div class="kpi"><div class="val">21 / 24</div><div class="lbl">Reqs Verified (87.5%)</div></div>
    <div class="kpi"><div class="val">37 / 37</div><div class="lbl">Pytest Suite Passing</div></div>
    <div class="kpi"><div class="val">0.9978</div><div class="lbl">VisA PCB1 Image AUROC</div></div>
    <div class="kpi"><div class="val">0</div><div class="lbl">Critical / High Defects</div></div>
  </div>

  <h3>1. Original Project Identity &amp; Non-Negotiable Scope</h3>
  <ul>
    <li><strong>Image-only industrial inspection:</strong> Static-image anomaly detection, pixel/region localisation, objective quality gating, reliability states, human review notes, batch inspection, and reproducible benchmarking.</li>
    <li><strong>Explicitly excluded:</strong> Video processing, VIGIL, physical hardware integration, cloud microservices (Kubernetes/Kafka/Redis), and unverified confidence percentages.</li>
    <li><strong>Strict storage confinement:</strong> All code, virtual environments, caches (<code>.cache/</code>), model weights (<code>.cache/torch/</code>), datasets (<code>data/datasets/</code>), SQLite DB (<code>data/db/</code>), reports (<code>data/reports/</code>), and logs remain strictly inside <code>F:\ENGINEERING PROJECTS\AEGIS</code>.</li>
    <li><strong>Scientific integrity:</strong> Never fabricate scores, benchmarks, or test results. Validation-only threshold selection (<code>Youden</code>, <code>F1</code>, <code>recall_at_min</code>, <code>pixel_dice_max</code>) is strictly separate from probability calibration. Held-out <code>test</code> splits are never tuned against.</li>
  </ul>

  <h3>2. System Architecture (Modular Monolith)</h3>
  <div class="two-col">
    <div class="card">
      <strong>Backend (<code>backend/src/aegis/</code>)</strong>
      <ul>
        <li>FastAPI REST API + Pydantic schemas</li>
        <li>SQLite (WAL mode + safe additive migrations)</li>
        <li>Engines: <code>ingestion.py</code>, <code>quality.py</code>, <code>preprocessing.py</code>, <code>features.py</code>, <code>anomaly.py</code>, <code>spatial.py</code>, <code>evaluation.py</code>, <code>datasets.py</code>, plus experimental <code>structural.py</code> &amp; <code>novelty.py</code></li>
        <li>Security: <code>ensure_within_root()</code>, <code>sanitize_filename()</code>, SHA-256 artifact checks before pickle load</li>
      </ul>
    </div>
    <div class="card">
      <strong>Frontend (<code>frontend/src/</code>)</strong>
      <ul>
        <li>React 19 + TypeScript + Vite production build (<code>1.38s</code>)</li>
        <li>7-tab UI including <code>BatchTab.tsx</code>, <code>DatasetsTab.tsx</code>, <code>BenchmarksTab.tsx</code></li>
        <li>Interactive zoom, image/overlay compare, region highlighting, human review notes</li>
        <li>Exports: JSON report, Regions CSV, Evidence ZIP bundle</li>
      </ul>
    </div>
  </div>

  <h3>3. Where Work Stopped (Executive Status)</h3>
  <div class="callout-warn">
    <strong>Exact Stop Point:</strong> Phase 16 (Hybrid Score Alignment &amp; Per-Stage Pixel Calibration) finished both its <strong>validation-only comparison</strong> and its <strong>single frozen held-out <code>test</code> run</strong> (<code>zscore_blend_50</code>, exit code <code>0</code>). A server restart occurred right before writing <code>PHASE_16</code> docs, running <code>scripts/verify_all.ps1</code>, and committing locally. <strong>No committed files are corrupted or broken.</strong>
  </div>
  <p>Only one untracked script exists in Git: <code>scripts/phase16_alignment_experiment.py</code>. Both JSON outputs are safely saved in <code>data/reports/phase16_alignment_val.json</code> and <code>data/reports/phase16_alignment_final_test.json</code>.</p>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Handover Summary</span>
    <span>Page 1 of 5</span>
  </div>
</div>

<!-- PAGE 2 -->
<div class="page">
  <div class="page-header">
    <h2>Complete Phase &amp; Commit History</h2>
    <span>Phases 0 – 16</span>
  </div>
  <p>All 18 local commits on <code>master</code> are clean, verified, and preserved (not pushed to GitHub). Phase 16 is ready for documentation and commit.</p>

  <table>
    <thead>
      <tr>
        <th style="width:18%;">Phase</th>
        <th style="width:10%;">Commit</th>
        <th style="width:42%;">Key Engineering Deliverables</th>
        <th style="width:30%;">Verified Evidence</th>
      </tr>
    </thead>
    <tbody>
      <tr><td>Phase 0 — Initial</td><td><code>39e310e</code></td><td>Full-stack static-image anomaly platform (FastAPI, SQLite, 6 engines, React 19 UI)</td><td>Baseline build &amp; tests</td></tr>
      <tr><td>Phase 1 — Governance</td><td><code>0487837</code></td><td>Governance docs, evaluation/calibration &amp; dataset manifest engines</td><td>Ruff 0, Pytest passed</td></tr>
      <tr><td>Phase 2 — APIs</td><td><code>58bf108</code></td><td>Dataset &amp; benchmark persistence, REST APIs, traversal confinement</td><td>Ruff 0, Pytest 10/10</td></tr>
      <tr><td>Phase 2b — Lifecycle</td><td><code>162763e</code></td><td>Model lifecycle, SHA-256 checks, reliability states, review, batch runner, 7-tab UI</td><td>Ruff 0, Pytest 13/13</td></tr>
      <tr><td>Phase 3 — Live E2E</td><td><code>300e704</code></td><td>7-tab Playwright E2E (Edge), MobileNetV3-Small CPU, zoom/compare/deactivate</td><td>Ruff 0, Pytest 15/15</td></tr>
      <tr><td>Phase 3b — Val Thr</td><td><code>04472f2</code></td><td>Validation-only threshold promotion endpoint (rejects <code>test</code> split)</td><td>Ruff 0, Pytest 15/15</td></tr>
      <tr><td>Phase 4 — Ops &amp; PX</td><td><code>30de47a</code></td><td>Pixel AUROC/IoU/Dice, Hann tiling, <code>/verify</code>, CSV/ZIP exports, backup/restore</td><td>Pytest 18/18, restore drill</td></tr>
      <tr><td>Phase 4b — CLI</td><td><code>2b7e95d</code></td><td><code>doctor.ps1</code>, <code>run_benchmark.py</code>, continuation prompt</td><td>doctor 10/10, Pytest 19/19</td></tr>
      <tr><td>Phase 5 — AU-PRO</td><td><code>8f19f79</code></td><td><code>compute_pro_auc</code>, <code>pixel_ap</code>, CSV export, experimental <code>structural.py</code></td><td>doctor 10/10, Pytest 22/22</td></tr>
      <tr><td>Phase 5b — Harden</td><td><code>90de1d1</code></td><td>Hardened <code>compute_pro_auc()</code> &amp; <code>StructuralLayoutChecker</code> validation</td><td>Pytest 24/24, build 995ms</td></tr>
      <tr><td>Phase 6–8 — Novelty</td><td><code>a1e4756</code></td><td>Dataset licensing matrix, structural annotation, <code>novelty.py</code>, RSS tracking</td><td>Pytest 27/27, build 1.30s</td></tr>
      <tr><td>Phase 9 — VisA PCB1</td><td><code>73427cf</code></td><td>Verified VisA archive (CC BY 4.0), leak-free PCB1 adapter, real benchmarks</td><td>Test AUROC 1.0000, 29/29</td></tr>
      <tr><td>Phase 10 — 512px</td><td><code>2f21116</code></td><td><code>recall_at_min</code> / <code>precision_at_min</code> / <code>max_fnr</code>, 512px/g32 runs</td><td>Pytest 32/32, build 1.64s</td></tr>
      <tr><td>Phase 10B — Bank</td><td><code>93cd674</code></td><td><code>--max-memory-patches 4096</code> scaling on 512px/g32</td><td>AUROC 0.9978, Pytest 33/33</td></tr>
      <tr><td>Phase 11 — PX Cal</td><td><code>5d1ffa0</code></td><td><code>select_pixel_validation_threshold()</code> decoupled calibration engine</td><td>Pytest 35/35, build 1.82s</td></tr>
      <tr><td>Phase 12 — CLI PX</td><td><code>2730672</code></td><td>Wired <code>--calibrate-pixel</code> / <code>--pixel-candidates</code> into <code>run_benchmark.py</code></td><td>IoU +17.2%, Dice +20.9%</td></tr>
      <tr class="highlight"><td>Phase 13 — Smooth</td><td><code>0e05bf5</code></td><td>Root-cause diagnostics, <code>--pixel-smooth-sigma 8.0</code> <span class="badge b-ok">Baseline</span></td><td>AP 0.1328, Pytest 37/37</td></tr>
      <tr><td>Phase 14 — Tiling</td><td><code>05f50e3</code></td><td>Val-only overlap tiling (<code>512t/0.25o</code>) <span class="badge b-rej">Rejected</span></td><td>AUROC 0.8275, FPR 0.55</td></tr>
      <tr><td>Phase 15 — Hybrid</td><td><code>2c6ce2d</code></td><td>Stage 1 gating + conditional Stage 2 tiling <span class="badge b-warn">Not Promoted</span></td><td>AU-PRO 0.7306, AP 0.0935</td></tr>
      <tr class="highlight"><td>Phase 16 — Align</td><td><em>untracked</em></td><td>Per-stage calibration &amp; z-score alignment <span class="badge b-info">Run Done</span></td><td>AP 0.1184, AU-PRO 0.7244</td></tr>
    </tbody>
  </table>

  <h3>Requirement Traceability Snapshot</h3>
  <div class="callout">
    <strong>21 / 24 (87.5%) VERIFIED</strong> &nbsp;|&nbsp;
    <strong>1 PARTIALLY VERIFIED:</strong> <code>AEGIS-REQ-07</code> (<code>mobilenet_v3_small_v1</code> verified; <code>resnet18_v1</code> deferred on &lt;2 GB free RAM) &nbsp;|&nbsp;
    <strong>2 EXPERIMENTAL:</strong> <code>AEGIS-REQ-14</code> (<code>structural.py</code>), <code>AEGIS-REQ-15</code> (<code>novelty.py</code>).
  </div>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Handover Summary</span>
    <span>Page 2 of 5</span>
  </div>
</div>

<!-- PAGE 3 -->
<div class="page">
  <div class="page-header">
    <h2>Verified VisA PCB1 Benchmark Results</h2>
    <span>CC BY 4.0 | Leak-Free Split</span>
  </div>
  <p><strong>Dataset:</strong> <code>data/datasets/VisA_20220922.tar</code> (<code>1,929,840,640 bytes</code>, SHA-256 <code>2eb8690c803ab37de0324772964100169ec8ba1fa3f7e94291c9ca673f40f362</code>). Adapted leak-free <code>data/datasets/visa_pcb1/</code>: <code>40</code> train normal, <code>20+20</code> val, <code>30+30</code> test, <code>50</code> pixel masks, <code>0</code> missing/corrupt/duplicates/leakage.</p>

  <h3>Held-Out <code>test</code> Split Comparison (<code>n=60</code>, <code>30</code> pixel masks, MobileNetV3-Small + PatchCore-Lite)</h3>
  <table>
    <thead>
      <tr>
        <th>Phase / Config</th>
        <th class="num">Img AUROC</th>
        <th class="num">Img AP</th>
        <th class="num">F1 / FPR</th>
        <th class="num">PX AUROC</th>
        <th class="num">PX AP</th>
        <th class="num">AU-PRO</th>
        <th class="num">IoU / Dice</th>
        <th class="num">Latency</th>
      </tr>
    </thead>
    <tbody>
      <tr><td>P9: <code>256px/g16/b2048/youden</code></td><td class="num"><strong>1.0000</strong></td><td class="num"><strong>1.0000</strong></td><td class="num">0.87 / 0.00</td><td class="num">0.8792</td><td class="num">0.1241</td><td class="num">0.5839</td><td class="num">0.0247 / 0.0411</td><td class="num">25.3 ms</td></tr>
      <tr><td>P10B: <code>256px/g16/b2048/recall</code></td><td class="num"><strong>1.0000</strong></td><td class="num"><strong>1.0000</strong></td><td class="num">0.80 / 0.00</td><td class="num">0.8792</td><td class="num">0.1241</td><td class="num">0.5839</td><td class="num">0.0167 / 0.0281</td><td class="num">27.0 ms</td></tr>
      <tr><td>P10: <code>512px/g32/b2048/recall</code></td><td class="num">0.9522</td><td class="num">0.9303</td><td class="num">0.90 / 0.10</td><td class="num">0.9035</td><td class="num">0.1009</td><td class="num">0.6518</td><td class="num">0.0153 / 0.0257</td><td class="num">62.3 ms</td></tr>
      <tr><td>P10B: <code>512px/g32/b4096/recall</code></td><td class="num">0.9978</td><td class="num">0.9978</td><td class="num">0.80 / 0.00</td><td class="num">0.9150</td><td class="num">0.1280</td><td class="num">0.6876</td><td class="num">0.0238 / 0.0392</td><td class="num">108.4 ms</td></tr>
      <tr><td>P12: <code>+ --calibrate-pixel</code></td><td class="num">0.9978</td><td class="num">0.9978</td><td class="num">0.80 / 0.00</td><td class="num">0.9150</td><td class="num">0.1280</td><td class="num">0.6876</td><td class="num"><strong>0.0279</strong> / 0.0474</td><td class="num">90.3 ms</td></tr>
      <tr class="highlight"><td>P13: <code>+ sigma=8.0</code> (Baseline)</td><td class="num">0.9978</td><td class="num">0.9978</td><td class="num">0.80 / 0.00</td><td class="num">0.9160</td><td class="num"><strong>0.1328</strong></td><td class="num">0.6903</td><td class="num"><strong>0.0279 / 0.0475</strong></td><td class="num">105.6 ms</td></tr>
      <tr><td>P15: Hybrid (single px thr)</td><td class="num">0.9978</td><td class="num">0.9978</td><td class="num">0.80 / 0.00</td><td class="num">0.9146</td><td class="num">0.0935</td><td class="num"><strong>0.7306</strong></td><td class="num">0.0095 / 0.0180</td><td class="num">258.0 ms</td></tr>
      <tr class="highlight"><td>P16: Hybrid <code>zscore_blend_50</code></td><td class="num">0.9978</td><td class="num">0.9978</td><td class="num">0.80 / 0.00</td><td class="num"><strong>0.9194</strong></td><td class="num">0.1184</td><td class="num">0.7244</td><td class="num">0.0213 / 0.0373</td><td class="num">476.1 ms</td></tr>
    </tbody>
  </table>

  <h3>Validation-Only Alignment Comparison (Phase 16, <code>val</code>, <code>n=40</code>, <code>20</code> masks)</h3>
  <table>
    <thead>
      <tr>
        <th>Strategy (S1 Image AUROC <code>0.9650</code>, FPR <code>0.05</code>)</th>
        <th class="num">PX AUROC</th>
        <th class="num">PX AP</th>
        <th class="num">AU-PRO</th>
        <th class="num">IoU</th>
        <th class="num">Dice</th>
      </tr>
    </thead>
    <tbody>
      <tr><td><code>stage1_only</code> (Phase 13 baseline)</td><td class="num">0.9471</td><td class="num">0.0764</td><td class="num">0.8175</td><td class="num">0.0583</td><td class="num">0.1027</td></tr>
      <tr><td><code>per_stage_threshold</code> (independent S1/S2 thr)</td><td class="num">0.9532</td><td class="num">0.0980</td><td class="num">0.8395</td><td class="num"><strong>0.0715</strong></td><td class="num"><strong>0.1259</strong></td></tr>
      <tr class="highlight"><td><code>zscore_blend_50</code> (val z-score + 50/50 blend)</td><td class="num"><strong>0.9563</strong></td><td class="num"><strong>0.1123</strong></td><td class="num"><strong>0.8486</strong></td><td class="num">0.0711</td><td class="num">0.1248</td></tr>
      <tr><td><code>aligned_blend_50</code> (affine-equiv. to z-score)</td><td class="num"><strong>0.9563</strong></td><td class="num"><strong>0.1123</strong></td><td class="num"><strong>0.8486</strong></td><td class="num">0.0711</td><td class="num">0.1248</td></tr>
    </tbody>
  </table>

  <h3>Held-Out <code>test</code> Visual Comparison (Phase 13 vs Phase 15 vs Phase 16)</h3>
  <div class="bar-row"><span>Image AUROC (all 3)</span><div class="bar-track"><div class="bar-fill bar-fill-green" style="width:99.8%;"></div></div><span class="num">0.9978</span></div>
  <div class="bar-row"><span>Pixel AUROC — P13 / P16</span><div class="bar-track"><div class="bar-fill" style="width:91.9%;"></div></div><span class="num">0.9194</span></div>
  <div class="bar-row"><span>AU-PRO — Phase 13</span><div class="bar-track"><div class="bar-fill" style="width:69.0%;"></div></div><span class="num">0.6903</span></div>
  <div class="bar-row"><span>AU-PRO — Phase 15 Hybrid</span><div class="bar-track"><div class="bar-fill bar-fill-green" style="width:73.1%;"></div></div><span class="num">0.7306</span></div>
  <div class="bar-row"><span>AU-PRO — Phase 16 Aligned</span><div class="bar-track"><div class="bar-fill bar-fill-green" style="width:72.4%;"></div></div><span class="num">0.7244</span></div>
  <div class="bar-row"><span>Pixel AP — Phase 13</span><div class="bar-track"><div class="bar-fill bar-fill-amber" style="width:66.4%;"></div></div><span class="num">0.1328*</span></div>
  <div class="bar-row"><span>Pixel AP — Phase 15</span><div class="bar-track"><div class="bar-fill bar-fill-amber" style="width:46.8%;"></div></div><span class="num">0.0935*</span></div>
  <div class="bar-row"><span>Pixel AP — Phase 16</span><div class="bar-track"><div class="bar-fill bar-fill-amber" style="width:59.2%;"></div></div><span class="num">0.1184*</span></div>
  <p style="font-size:7.2pt;color:#64748b;margin-top:2px;">*Pixel AP bars scaled to 0.20 max for readability; AUROC &amp; AU-PRO bars scaled to 1.00 max. Source: <code>data/reports/</code> JSON outputs.</p>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Handover Summary</span>
    <span>Page 3 of 5</span>
  </div>
</div>

<!-- PAGE 4 -->
<div class="page">
  <div class="page-header">
    <h2>Technical Findings, Defects &amp; Hardware</h2>
    <span>Diagnostics &amp; Constraints</span>
  </div>

  <h3>1. Why Pixel AP Remains Near 0.12–0.13 (Phase 13 Root Cause)</h3>
  <ul>
    <li><strong>Extreme pixel class imbalance:</strong> On <code>val</code> (<code>n=20</code> masks), defective pixels cover only <strong><code>0.2129%</code></strong> of each image on average (min <code>0.1014%</code>, max <code>0.3768%</code>) — roughly a <strong>500:1</strong> background-to-defect ratio.</li>
    <li><strong>Background tail overlap:</strong> Mean defect score (<code>9.4708</code>) separates well from mean background (<code>5.1363</code>), but the background <strong>99th percentile (<code>10.1081</code>) exceeds the mean defect score</strong>, flooding the top of the precision-recall curve.</li>
    <li><strong>Defect-size gap (<code>val</code>):</strong> Tiny defects (<code>&lt;0.2%</code>, <code>n=11</code>) average Pixel AP <strong><code>0.0309</code></strong> / IoU <code>0.0270</code>, whereas small defects (<code>0.2–1.0%</code>, <code>n=9</code>) average Pixel AP <strong><code>0.1200</code></strong> (<strong>3.88× higher</strong>) / IoU <code>0.0906</code>.</li>
  </ul>

  <h3>2. Phase 14–16 Engineering Takeaways</h3>
  <div class="two-col">
    <div class="card">
      <strong>Phase 14 — Standalone Tiling</strong><br/>
      Rejected on <code>val</code> (<code>test</code> untouched). Higher patch density boosted Pixel AP (<code>0.0764 → 0.0947</code>) and AU-PRO (<code>0.8175 → 0.8415</code>), but a global 4096-patch bank over 120 tiles lost spatial context, collapsing Image AUROC (<code>0.9650 → 0.8275</code>) and raising FPR 11× (<code>0.05 → 0.55</code>).
    </div>
    <div class="card">
      <strong>Phase 15 &amp; 16 — Hybrid &amp; Alignment</strong><br/>
      Conditional Stage 2 tiling (invoked on only <strong>33.3%</strong> of <code>test</code> images) preserved Stage 1 image detection (<code>AUROC 0.9978</code>, <code>FPR 0.00</code>). Z-score alignment recovered most of Phase 15's regression (AP <code>0.0935 → 0.1184</code>, IoU <code>0.0095 → 0.0213</code>, Dice <code>0.0180 → 0.0373</code>) and hit the best Pixel AUROC (<strong><code>0.9194</code></strong>), though latency rose to <code>476 ms</code> and RSS to <code>742 MB</code>.
    </div>
  </div>

  <h3>3. Open Defect Register</h3>
  <table>
    <thead>
      <tr><th style="width:12%;">ID</th><th style="width:24%;">Area</th><th style="width:12%;">Severity</th><th style="width:52%;">Status / Resolution</th></tr>
    </thead>
    <tbody>
      <tr><td><code>DEF-010</code></td><td><code>engines/features.py</code></td><td>Open</td><td><code>mobilenet_v3_small_v1</code> cached &amp; verified. <code>resnet18_v1</code> weights deferred until host free RAM exceeds <code>2.0 GB</code>.</td></tr>
      <tr><td><code>DEF-012</code></td><td><code>backend/.venv</code></td><td>Info</td><td>Non-blocking <code>StarletteDeprecationWarning</code> for <code>httpx</code> with <code>TestClient</code>.</td></tr>
      <tr><td colspan="4" style="background:#dcfce7;color:#166534;"><strong>All other defects (DEF-001 to DEF-009, DEF-011, DEF-013, DEF-014) are FIXED or MITIGATED. 0 critical/high open defects.</strong></td></tr>
    </tbody>
  </table>

  <h3>4. Host Hardware &amp; Environment (<code>scripts/doctor.ps1</code>: 10/10 PASS)</h3>
  <table>
    <thead>
      <tr><th>Component</th><th>Measured State</th><th>Operating Rule</th></tr>
    </thead>
    <tbody>
      <tr><td>CPU / GPU</td><td>i7-10750H, GTX 1650 Max-Q (<code>cuda=False</code>)</td><td>CPU-only PyTorch; preserve lazy imports &amp; model unloading</td></tr>
      <tr><td>System RAM</td><td><code>7.83 GB</code> total (<code>1.81 GB</code> free at Phase 16 start)</td><td>Run CPU workloads sequentially only; no parallel builds + benchmarks</td></tr>
      <tr><td>Disk (<code>F:</code>)</td><td><code>178.79 GB</code> free</td><td>All caches, weights, DB, datasets stay inside project root</td></tr>
      <tr><td>Python / Torch</td><td><code>Python 3.12.2</code>, <code>torch 2.16.0+cpu</code>, <code>tv 0.29.2+cpu</code></td><td>Cached: <code>mobilenet_v3_small-047dcff4.pth</code> (<code>9.83 MB</code>)</td></tr>
      <tr><td>Frontend / E2E</td><td><code>node v24.21.0</code>, <code>npm 12.2.2</code>, Playwright + Edge OK</td><td>SQLite DB: <code>aegis.db</code> (<code>68 KB</code>)</td></tr>
    </tbody>
  </table>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Handover Summary</span>
    <span>Page 4 of 5</span>
  </div>
</div>

<!-- PAGE 5 -->
<div class="page">
  <div class="page-header">
    <h2>Exact Stop Point &amp; Continuation Guide</h2>
    <span>Resume Safely</span>
  </div>

  <h3>1. Current Working-Tree State</h3>
  <ul>
    <li><strong>Committed HEAD:</strong> <code>2c6ce2d</code> (<code>master</code>, 18 commits ahead of <code>origin/master</code>, <strong>NOT pushed</strong>).</li>
    <li><strong>Untracked file:</strong> <code>scripts/phase16_alignment_experiment.py</code> (completed execution with exit code <code>0</code>).</li>
    <li><strong>Generated reports (gitignored <code>data/reports/</code>):</strong> <code>phase16_alignment_val.json</code> and <code>phase16_alignment_final_test.json</code>.</li>
    <li><strong>Recommendation for Phase 16:</strong> Keep <strong>Phase 13 (<code>0e05bf5</code>)</strong> as the default production baseline (fastest at <code>105.6 ms</code>, highest Pixel AP <code>0.1328</code>, IoU <code>0.0279</code>, Dice <code>0.0475</code>), and document Phase 16 <code>zscore_blend_50</code> as an <strong>optional high-AUROC / high-AU-PRO research mode</strong> (Pixel AUROC <code>0.9194</code>, AU-PRO <code>0.7244</code>) with a clear latency/RAM trade-off (<code>476 ms</code>, <code>742 MB</code> RSS).</li>
  </ul>

  <h3>2. Immediate Next Steps (Finish Phase 16 Cleanly)</h3>
  <ol style="margin:4px 0 8px 18px;">
    <li>Write <code>docs/research/PHASE_16_SCORE_ALIGNMENT_REPORT.md</code> using the recorded metrics from <code>phase16_alignment_val.json</code> and <code>phase16_alignment_final_test.json</code>.</li>
    <li>Run <code>scripts/verify_all.ps1</code> (Ruff + Pytest + Vite build) and record its actual output and exit code.</li>
    <li>Update <code>LIVE_PROGRESS.md</code>, <code>CURRENT_PHASE.md</code>, <code>PHASE_HISTORY.md</code>, <code>INTERRUPTION_HANDOVER.md</code>, and <code>MASTER_CONTINUATION_PROMPT.md</code>.</li>
    <li>Commit Phase 16 locally on <code>master</code> (<strong>do NOT push to GitHub</strong>).</li>
  </ol>

  <h3>3. Essential Verification Commands</h3>
  <div class="code-box"># Check Git state &amp; host environment
git status
git log -n 6 --oneline
powershell -ExecutionPolicy Bypass -File scripts/doctor.ps1

# Full verification suite (Ruff + Pytest + Frontend build)
powershell -ExecutionPolicy Bypass -File scripts/verify_all.ps1</div>

  <h3>4. Self-Contained Continuation Prompt (Copy-Paste to Resume)</h3>
  <div class="code-box">Resume AEGIS — Spatial Intelligence at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, HEAD `2c6ce2d`, 18 commits ahead of origin/master, NOT pushed).

Current state: Phase 16 experiments already completed cleanly with exit code 0!
- Untracked script: `scripts/phase16_alignment_experiment.py`
- Saved results: `data/reports/phase16_alignment_val.json` and `data/reports/phase16_alignment_final_test.json`
- Phase 16 `zscore_blend_50` held-out test: Image AUROC 0.9978 (preserved), Pixel AUROC 0.9194 (best), AU-PRO 0.7244 (+0.0341 vs P13), Pixel AP 0.1184 (recovered from P15 0.0935, below P13 0.1328), IoU 0.0213, Dice 0.0373, latency 476.1 ms, RSS 742.3 MB.

Do NOT re-run the expensive held-out test unless needed.
1. Run `git status` and `scripts/doctor.ps1`.
2. Write `docs/research/PHASE_16_SCORE_ALIGNMENT_REPORT.md` documenting the val + test results and keeping Phase 13 (`0e05bf5`) as the production baseline.
3. Run `scripts/verify_all.ps1` (record actual exit code).
4. Update `LIVE_PROGRESS.md`, `CURRENT_PHASE.md`, `PHASE_HISTORY.md`, `INTERRUPTION_HANDOVER.md`, and `MASTER_CONTINUATION_PROMPT.md`.
5. Commit Phase 16 locally. Never push to GitHub. Never add video/VIGIL or hardware integration.</div>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Handover Summary</span>
    <span>Page 5 of 5</span>
  </div>
</div>

</body>
</html>
"""


def main() -> int:
    root = Path(r"F:\ENGINEERING PROJECTS\AEGIS")
    out_pdf = root / "docs" / "handovers" / "AEGIS_HANDOVER_SUMMARY.pdf"
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="msedge")
        page = browser.new_page()
        page.set_content(HTML, wait_until="load")
        page.pdf(
            path=str(out_pdf),
            format="A4",
            print_background=True,
            prefer_css_page_size=True,
        )
        browser.close()
    print(f"PDF written: {out_pdf} ({out_pdf.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
