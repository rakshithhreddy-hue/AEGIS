"""Generate the 5-page AEGIS_COMPLETE_PROJECT_HANDOVER.pdf using Playwright + Edge."""

from __future__ import annotations

from pathlib import Path
from playwright.sync_api import sync_playwright

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<title>AEGIS — Complete Project Handover</title>
<style>
  @page { size: A4 portrait; margin: 13mm 14mm 13mm 14mm; }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: "Segoe UI", system-ui, -apple-system, Roboto, sans-serif;
    color: #1e293b;
    background: #ffffff;
    font-size: 8.9pt;
    line-height: 1.4;
  }
  .page {
    page-break-after: always;
    position: relative;
    min-height: 268mm;
    padding-bottom: 9mm;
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
    font-size: 7.4pt;
    color: #64748b;
  }
  .hero {
    background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 100%);
    color: #ffffff;
    padding: 16px 18px;
    border-radius: 8px;
    margin-bottom: 12px;
  }
  .hero .eyebrow {
    font-size: 7.6pt;
    letter-spacing: 1.3px;
    text-transform: uppercase;
    color: #93c5fd;
    font-weight: 700;
    margin-bottom: 3px;
  }
  .hero h1 { font-size: 19pt; font-weight: 800; margin-bottom: 4px; }
  .hero p { font-size: 9.2pt; color: #dbeafe; }
  .page-header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    border-bottom: 2px solid #1e3a8a;
    padding-bottom: 4px;
    margin-bottom: 10px;
  }
  .page-header h2 { font-size: 13pt; color: #0f172a; font-weight: 800; }
  .page-header span { font-size: 7.8pt; color: #64748b; font-weight: 600; text-transform: uppercase; }
  h3 {
    font-size: 9.6pt;
    color: #1e3a8a;
    font-weight: 700;
    margin: 10px 0 4px 0;
    border-left: 3px solid #2563eb;
    padding-left: 7px;
  }
  p { margin-bottom: 5px; }
  ul, ol { margin: 4px 0 7px 16px; }
  li { margin-bottom: 2.5px; }
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin: 8px 0 12px 0;
  }
  .kpi {
    background: #f8fafc;
    border: 1px solid #cbd5e1;
    border-top: 3px solid #2563eb;
    border-radius: 6px;
    padding: 8px 9px;
  }
  .kpi .val { font-size: 13.5pt; font-weight: 800; color: #0f172a; }
  .kpi .lbl { font-size: 7.2pt; color: #475569; text-transform: uppercase; margin-top: 2px; }
  .meta-grid {
    display: grid;
    grid-template-columns: repeat(2, 1fr);
    gap: 5px 12px;
    background: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 9px 11px;
    margin-bottom: 10px;
    font-size: 8.3pt;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 5px 0 8px 0;
    font-size: 7.6pt;
  }
  th, td {
    border: 1px solid #cbd5e1;
    padding: 3.5px 5px;
    text-align: left;
    vertical-align: top;
  }
  th { background: #0f172a; color: #ffffff; font-weight: 700; font-size: 7.3pt; }
  tr:nth-child(even) td { background: #f8fafc; }
  tr.highlight td { background: #eff6ff; font-weight: 600; }
  .num { text-align: right; font-variant-numeric: tabular-nums; }
  .badge {
    display: inline-block;
    padding: 1px 4px;
    border-radius: 3px;
    font-size: 6.7pt;
    font-weight: 700;
    text-transform: uppercase;
  }
  .b-ok { background: #dcfce7; color: #166534; }
  .b-warn { background: #fef3c7; color: #92400e; }
  .b-rej { background: #fee2e2; color: #991b1b; }
  .callout {
    background: #eff6ff;
    border-left: 4px solid #2563eb;
    padding: 7px 10px;
    border-radius: 0 6px 6px 0;
    margin: 6px 0 8px 0;
    font-size: 8.3pt;
  }
  .code-box {
    background: #0f172a;
    color: #e2e8f0;
    font-family: "Cascadia Code", Consolas, monospace;
    font-size: 7.4pt;
    padding: 8px 10px;
    border-radius: 6px;
    white-space: pre-wrap;
    word-break: break-word;
    margin: 5px 0 8px 0;
    line-height: 1.42;
  }
  code {
    font-family: "Cascadia Code", Consolas, monospace;
    background: #f1f5f9;
    padding: 0.5px 3px;
    border-radius: 3px;
    font-size: 7.5pt;
  }
  .two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 9px; }
  .card {
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 8px 10px;
    background: #f8fafc;
    font-size: 8.3pt;
  }
</style>
</head>
<body>

<!-- PAGE 1 -->
<div class="page">
  <div class="hero">
    <div class="eyebrow">Complete Technical Audit &amp; Continuity Dossier</div>
    <h1>AEGIS — Spatial Intelligence</h1>
    <p>Local-first, software-only, image-only industrial visual anomaly detection, spatial defect localisation, reliability evaluation, and evidence-backed inspection platform.</p>
  </div>

  <div class="meta-grid">
    <div><strong>Project Root:</strong> <code>F:\ENGINEERING PROJECTS\AEGIS</code></div>
    <div><strong>Audit Date:</strong> 2026-12-21 (IST)</div>
    <div><strong>Latest Phase:</strong> Phase 19 (Live Novelty E2E &amp; Audit)</div>
    <div><strong>Latest Commit:</strong> <code>d439086</code> (<code>master</code>)</div>
    <div><strong>GitHub Remote:</strong> <code>aegis-spatial-intelligence.git</code></div>
    <div><strong>Sync Status:</strong> Ahead by 22 commits (NOT pushed)</div>
  </div>

  <div class="kpi-grid">
    <div class="kpi"><div class="val">21 / 24</div><div class="lbl">Reqs Verified (87.5%)</div></div>
    <div class="kpi"><div class="val">45 / 45</div><div class="lbl">Pytest Suite Passing</div></div>
    <div class="kpi"><div class="val">0.9978</div><div class="lbl">VisA PCB1 Image AUROC</div></div>
    <div class="kpi"><div class="val">0</div><div class="lbl">Critical / High Defects</div></div>
  </div>

  <h3>1. Project Vision &amp; Problem Being Solved</h3>
  <p>Industrial visual inspection on resource-constrained local workstations requires deterministic, explainable, and leak-free anomaly detection without cloud dependencies or fabricated confidence scores. AEGIS provides an end-to-end static-image inspection workflow: objective image quality gating, normal-reference anomaly scoring, pixel/region localisation, validation-only threshold calibration, human review persistence, and evidence ZIP/CSV exports.</p>

  <h3>2. Strict Scope &amp; Non-Negotiable Exclusions</h3>
  <ul>
    <li><strong>Included:</strong> Static-image anomaly detection (<code>padim_lite</code>, <code>patchcore_lite</code>), spatial heatmaps/overlays/masks/bounding boxes, dataset manifest &amp; leakage checks, validation-only calibration, compatibility-scoped experimental novelty warnings, batch inspection, and reproducible CLI benchmarking.</li>
    <li><strong>Excluded:</strong> Video processing, VIGIL, physical hardware integration, cloud microservices (Kubernetes/Kafka/Redis), and unverified confidence percentages or probability claims.</li>
    <li><strong>Storage Confinement:</strong> All source code, venvs, caches (<code>.cache/</code>), weights (<code>.cache/torch/</code>), datasets (<code>data/datasets/</code>), SQLite DB (<code>data/db/</code>), and reports remain strictly inside <code>F:\ENGINEERING PROJECTS\AEGIS</code>.</li>
  </ul>

  <h3>3. Current Completion Status</h3>
  <div class="callout">
    <strong>Phases 0 through 19 are complete and verified.</strong> <code>scripts/verify_all.ps1</code> exits <code>0</code> (Ruff 0 errors, Pytest <strong>45/45 passed</strong>, Frontend Vite build <code>1.79s</code>). Phase 13 (<code>0e05bf5</code>) remains the verified production baseline.
  </div>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Project Handover</span>
    <span>Page 1 of 5</span>
  </div>
</div>

<!-- PAGE 2 -->
<div class="page">
  <div class="page-header">
    <h2>System Architecture &amp; ML Pipeline</h2>
    <span>Page 2 — Technical Audit</span>
  </div>

  <div class="two-col">
    <div class="card">
      <strong>Backend (<code>backend/src/aegis/</code>)</strong>
      <ul>
        <li><strong>API:</strong> FastAPI REST (<code>api/routes.py</code>) + Pydantic schemas (<code>schemas/__init__.py</code>).</li>
        <li><strong>Security:</strong> <code>ensure_within_root()</code> path confinement, <code>sanitize_filename()</code>, SHA-256 verification before pickle load.</li>
        <li><strong>Engines:</strong> <code>ingestion.py</code>, <code>quality.py</code>, <code>preprocessing.py</code>, <code>features.py</code>, <code>anomaly.py</code>, <code>spatial.py</code>, <code>evaluation.py</code>, <code>datasets.py</code>, plus experimental <code>structural.py</code> &amp; <code>novelty.py</code>.</li>
      </ul>
    </div>
    <div class="card">
      <strong>Frontend (<code>frontend/src/</code>)</strong>
      <ul>
        <li><strong>Stack:</strong> React 19 + TypeScript + Vite (<code>1.79s</code> prod build).</li>
        <li><strong>7-Tab UI:</strong> Inspect, Batch (<code>BatchTab.tsx</code>), Datasets (<code>DatasetsTab.tsx</code>), Models, Benchmarks (<code>BenchmarksTab.tsx</code>), History, System.</li>
        <li><strong>Inspection UX:</strong> Zoom, original/overlay compare, region highlight, human review form, Phase 18 novelty badge panel, JSON/CSV/ZIP exports.</li>
      </ul>
    </div>
  </div>

  <h3>1. ML Anomaly Detection &amp; Localisation Pipeline</h3>
  <ul>
    <li><strong>Preprocessing:</strong> Aspect-preserving letterbox resize (<code>letterbox_v1</code>) with exact inverse coordinate mapping (<code>inverse_map_score_map()</code>) and Hann-weighted overlap tiling (<code>tile_image()</code> / <code>stitch_tile_scores()</code>).</li>
    <li><strong>Feature Extraction:</strong> Handcrafted <code>multiscale_texture_v1</code> (20-dim) and CPU-safe lazy neural <code>mobilenet_v3_small_v1</code> (cached <code>9.83 MB</code>). <code>resnet18_v1</code> deferred until free RAM &gt; <code>2.0 GB</code>.</li>
    <li><strong>Detectors:</strong> <code>padim_lite</code> (per-patch Mahalanobis with ridge shrinkage) and <code>patchcore_lite</code> (L2-normalized memory bank with deterministic coreset subsampling up to <code>max_memory_patches</code>).</li>
    <li><strong>Calibration:</strong> Strictly validation-only (<code>youden</code>, <code>f1</code>, <code>recall_at_min</code>, <code>precision_at_min</code>, <code>pixel_dice_max</code>). Held-out <code>test</code> splits are never tuned against.</li>
    <li><strong>Complementary Novelty Warning (Phase 18):</strong> <code>NoveltyCalibrationRecord</code> with SHA-256 <code>compatibility_fingerprint</code> reuses extracted features without altering primary PatchCore-Lite decisions.</li>
  </ul>

  <h3>2. Database, Dataset &amp; Ops</h3>
  <ul>
    <li><strong>SQLite (<code>data/db/aegis.db</code>):</strong> WAL mode, foreign keys ON, safe additive column migrations (<code>_apply_safe_column_migrations()</code>) across <code>reference_models</code>, <code>inspections</code>, <code>datasets</code>, <code>benchmark_runs</code>, <code>batch_jobs</code>, <code>batch_items</code>.</li>
    <li><strong>VisA PCB1 Dataset:</strong> <code>VisA_20220922.tar</code> (<code>1.93 GB</code>, CC BY 4.0, SHA-256 verified); leak-free split in <code>data/datasets/visa_pcb1/</code> (<code>40</code> train normal, <code>20+20</code> val, <code>30+30</code> test, <code>50</code> pixel masks, <code>0</code> duplicates/leakage).</li>
    <li><strong>Automation:</strong> <code>env.ps1</code>, <code>doctor.ps1</code>, <code>start_dev.ps1</code>, <code>verify_all.ps1</code>, <code>backup.ps1</code>, <code>restore.ps1</code>.</li>
  </ul>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Project Handover</span>
    <span>Page 2 of 5</span>
  </div>
</div>

<!-- PAGE 3 -->
<div class="page">
  <div class="page-header">
    <h2>Engineering History &amp; Benchmark Results</h2>
    <span>Page 3 — Phases 0 – 19</span>
  </div>

  <h3>1. Phase-by-Phase Development Summary</h3>
  <table>
    <thead>
      <tr><th style="width:17%;">Phase</th><th style="width:10%;">Commit</th><th style="width:45%;">Deliverables</th><th style="width:28%;">Verified Outcome</th></tr>
    </thead>
    <tbody>
      <tr><td>Phases 0–4b</td><td><code>39e310e..2b7e95d</code></td><td>Full-stack platform, APIs, lifecycle, 7-tab E2E, pixel metrics, exports, backup/restore, <code>doctor.ps1</code></td><td>Pytest 19/19, doctor 10/10</td></tr>
      <tr><td>Phases 5–8</td><td><code>8f19f79..a1e4756</code></td><td>AU-PRO, Pixel-AP, experimental <code>structural.py</code> &amp; <code>novelty.py</code>, dataset licensing, RSS tracking</td><td>Pytest 27/27, build 1.30s</td></tr>
      <tr><td>Phases 9–10B</td><td><code>73427cf..93cd674</code></td><td>VisA PCB1 (CC BY 4.0), <code>512px/g32</code>, <code>recall_at_min</code>, <code>bank=4096</code> scaling</td><td>Image AUROC 0.9978, Pytest 33/33</td></tr>
      <tr><td>Phases 11–12</td><td><code>5d1ffa0..2730672</code></td><td><code>select_pixel_validation_threshold()</code> + CLI <code>--calibrate-pixel</code></td><td>IoU +17.2%, Dice +20.9%, 36/36</td></tr>
      <tr class="highlight"><td>Phase 13</td><td><code>0e05bf5</code></td><td>Root-cause diagnostics + <code>--pixel-smooth-sigma 8.0</code> <span class="badge b-ok">Baseline</span></td><td>AP 0.1328, AU-PRO 0.6903, 37/37</td></tr>
      <tr><td>Phase 14</td><td><code>05f50e3</code></td><td><code>val</code>-only overlap tiling (<code>512t/0.25o</code>) <span class="badge b-rej">Rejected</span></td><td>Val AUROC 0.8275, FPR 0.55</td></tr>
      <tr><td>Phases 15–16</td><td><code>2c6ce2d..8026707</code></td><td>Hybrid two-stage + <code>zscore_blend_50</code> alignment <span class="badge b-warn">Not Promoted</span></td><td>PX AUROC 0.9194, AP 0.1184</td></tr>
      <tr><td>Phase 17</td><td><code>e9b9546</code></td><td>Validated <code>structural.py</code> (FPR 0.50) &amp; <code>novelty.py</code> (<code>val</code> 1.2279)</td><td>Novelty test F1 0.9375, 42/42</td></tr>
      <tr><td>Phases 18–19</td><td><code>0342a5d..d439086</code></td><td>Compatibility-scoped novelty UI/DB/API + 4-state Edge E2E &amp; release audit</td><td>45/45 Pytest, E2E 4/4 PASS</td></tr>
    </tbody>
  </table>

  <h3>2. Held-Out VisA PCB1 Benchmark Comparison (<code>test</code>, <code>n=60</code>, <code>30</code> masks)</h3>
  <table>
    <thead>
      <tr><th>Config (MobileNetV3-Small + PatchCore-Lite)</th><th class="num">Img AUROC</th><th class="num">PX AUROC</th><th class="num">PX AP</th><th class="num">AU-PRO</th><th class="num">IoU / Dice</th><th class="num">Latency</th></tr>
    </thead>
    <tbody>
      <tr><td>Phase 10B: <code>512px/g32/b4096/recall</code></td><td class="num">0.9978</td><td class="num">0.9150</td><td class="num">0.1280</td><td class="num">0.6876</td><td class="num">0.0238 / 0.0392</td><td class="num">108.4 ms</td></tr>
      <tr><td>Phase 12: <code>+ --calibrate-pixel</code></td><td class="num">0.9978</td><td class="num">0.9150</td><td class="num">0.1280</td><td class="num">0.6876</td><td class="num"><strong>0.0279</strong> / 0.0474</td><td class="num">90.3 ms</td></tr>
      <tr class="highlight"><td>Phase 13: <code>+ sigma=8.0</code> (Production Baseline)</td><td class="num">0.9978</td><td class="num">0.9160</td><td class="num"><strong>0.1328</strong></td><td class="num">0.6903</td><td class="num"><strong>0.0279 / 0.0475</strong></td><td class="num">105.6 ms</td></tr>
      <tr><td>Phase 15: Hybrid (single pixel thr)</td><td class="num">0.9978</td><td class="num">0.9146</td><td class="num">0.0935</td><td class="num"><strong>0.7306</strong></td><td class="num">0.0095 / 0.0180</td><td class="num">258.0 ms</td></tr>
      <tr><td>Phase 16: Hybrid <code>zscore_blend_50</code></td><td class="num">0.9978</td><td class="num"><strong>0.9194</strong></td><td class="num">0.1184</td><td class="num">0.7244</td><td class="num">0.0213 / 0.0373</td><td class="num">476.1 ms</td></tr>
    </tbody>
  </table>
  <p style="font-size:7.6pt;color:#475569;"><strong>Key Lesson:</strong> Phase 13 remains baseline because PCB1 defects average <code>0.2129%</code> area (~500:1 imbalance); tiling/hybrid increased AU-PRO but regressed Pixel AP/IoU/Dice and added <code>2.4–4.5×</code> latency.</p>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Project Handover</span>
    <span>Page 3 of 5</span>
  </div>
</div>

<!-- PAGE 4 -->
<div class="page">
  <div class="page-header">
    <h2>Current State, Defects &amp; Constraints</h2>
    <span>Page 4 — Live Repository State</span>
  </div>

  <h3>1. Git &amp; Working-Tree State</h3>
  <ul>
    <li><strong>Branch / HEAD:</strong> <code>master</code> at <code>d439086</code> (22 local commits ahead of <code>origin/master</code>, <strong>not pushed</strong>).</li>
    <li><strong>Remote Discrepancy:</strong> <code>origin</code> points to <code>https://github.com/rakshithhreddy/aegis-spatial-intelligence.git</code> (target requested: <code>AEGIS.git</code>).</li>
    <li><strong>Working Tree:</strong> Clean of tracked modifications. Untracked user PDF files preserved: <code>docs/handovers/AEGIS_HANDOVER_SUMMARY.pdf</code>, <code>scripts/generate_handover_pdf.py</code>.</li>
  </ul>

  <h3>2. Open Defect Register (0 Critical / High)</h3>
  <table>
    <thead>
      <tr><th style="width:12%;">ID</th><th style="width:26%;">Area</th><th style="width:12%;">Severity</th><th style="width:50%;">Status / Description</th></tr>
    </thead>
    <tbody>
      <tr><td><code>DEF-010</code></td><td><code>engines/features.py</code></td><td>Open</td><td><code>resnet18_v1</code> deferred until host free RAM exceeds <code>2.0 GB</code>.</td></tr>
      <tr><td><code>DEF-012</code></td><td><code>backend/.venv</code></td><td>Info</td><td>Non-blocking Starlette <code>httpx</code> deprecation warning in <code>TestClient</code>.</td></tr>
      <tr><td><code>DEF-015</code></td><td><code>engines/novelty.py</code></td><td>Medium</td><td>Hardcoded <code>2.0</code> ratio missed 93.3% of PCB1 anomalies; always calibrate on <code>val</code>.</td></tr>
      <tr><td><code>DEF-016</code></td><td><code>engines/structural.py</code></td><td>Low</td><td>Global Otsu thresholding gave 50% FPR on PCB1; keep <code>EXPERIMENTAL</code>.</td></tr>
      <tr><td><code>DEF-017</code></td><td><code>api/routes.py</code></td><td>Low</td><td>Cold <code>GET /api/v1/models/extractors</code> takes <code>12.9s</code> due to eager <code>torch</code> import.</td></tr>
    </tbody>
  </table>

  <h3>3. Host Hardware &amp; Verification Status</h3>
  <ul>
    <li><strong>Hardware:</strong> i7-10750H, <code>7.83 GB</code> RAM (<code>1.39 GB</code> free), GTX 1650 Max-Q (<code>cuda=False</code>), <code>178.78 GB</code> free on <code>F:</code>.</li>
    <li><strong>Runtime:</strong> <code>Python 3.12.2</code>, <code>torch 2.16.0+cpu</code>, <code>node v24.21.0</code>, <code>npm 12.2.2</code>, Edge + Playwright OK.</li>
    <li><strong>Checks:</strong> <code>doctor.ps1</code> 10/10 PASS (exit <code>0</code>); <code>verify_all.ps1</code> EXIT <code>0</code> (45/45 Pytest, build <code>1.79s</code>); <code>verify_phase19_e2e.py</code> EXIT <code>0</code> (4/4 novelty UI states).</li>
  </ul>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Project Handover</span>
    <span>Page 4 of 5</span>
  </div>
</div>

<!-- PAGE 5 -->
<div class="page">
  <div class="page-header">
    <h2>Next Steps &amp; New-Session Continuation</h2>
    <span>Page 5 — Phase 20 Plan</span>
  </div>

  <h3>1. Exact Next Engineering Milestone (Phase 20)</h3>
  <ol>
    <li><strong>Resolve <code>DEF-017</code>:</strong> Update <code>list_extractors()</code> / <code>GET /api/v1/models/extractors</code> to probe cached weight files on disk without importing <code>torch</code>/<code>torchvision</code>, eliminating the <code>12.9s</code> cold-start UI delay.</li>
    <li><strong>Add regression test:</strong> Verify <code>list_extractors()</code> does not import <code>torch</code> and responds in &lt;<code>100 ms</code>.</li>
    <li><strong>Verify:</strong> Run <code>scripts/doctor.ps1</code> and <code>scripts/verify_all.ps1</code> (Ruff + Pytest + Vite build), update handovers, and commit locally.</li>
    <li><strong>Deferred:</strong> Verify <code>resnet18_v1</code> (<code>AEGIS-REQ-07</code>, <code>DEF-010</code>) only when free RAM exceeds <code>2.0 GB</code>.</li>
  </ol>

  <h3>2. Essential Verification &amp; Git Safety Rules</h3>
  <div class="code-box"># Environment &amp; Verification
powershell -ExecutionPolicy Bypass -File "F:\ENGINEERING PROJECTS\AEGIS\scripts\doctor.ps1"
powershell -ExecutionPolicy Bypass -File "F:\ENGINEERING PROJECTS\AEGIS\scripts\verify_all.ps1"

# Git Safety: Never run git reset --hard, git clean -fd, or force push. Never push without explicit approval.</div>

  <h3>3. Ready-to-Copy Continuation Prompt</h3>
  <div class="code-box">Resume AEGIS — Spatial Intelligence at `F:\ENGINEERING PROJECTS\AEGIS` (`master`, HEAD `d439086`, NOT pushed). Read `AGENTS.md`, `docs/handovers/LIVE_PROGRESS.md`, `docs/research/PHASE_19_E2E_AND_RELEASE_AUDIT.md`, and `docs/quality/DEFECT_REGISTER.md`. Run `scripts/doctor.ps1`. Preserve Phase 13 (`0e05bf5`) as the production baseline and preserve `resnet18_v1` deferral until free RAM exceeds 2.0 GB. Next task (Phase 20): fix `DEF-017` so `GET /api/v1/models/extractors` probes cached weight files without importing `torch`/`torchvision`, add a regression test, run `scripts/verify_all.ps1`, update handovers, and commit locally without pushing.</div>

  <div class="footer">
    <span>AEGIS — Spatial Intelligence | Complete Project Handover</span>
    <span>Page 5 of 5</span>
  </div>
</div>

</body>
</html>
"""


def main() -> int:
    root = Path(r"F:\ENGINEERING PROJECTS\AEGIS")
    out_pdf = root / "docs" / "handovers" / "AEGIS_COMPLETE_PROJECT_HANDOVER.pdf"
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
