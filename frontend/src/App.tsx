import { useEffect, useState, type FormEvent } from "react";
import { API_BASE, api } from "./api";
import { BatchTab } from "./BatchTab";
import { BenchmarksTab } from "./BenchmarksTab";
import { AuditTab } from "./AuditTab";
import { RecommendationsTab } from "./RecommendationsTab";
import { DatasetsTab } from "./DatasetsTab";
import type {
  BatchJobItem,
  BenchmarkRunItem,
  DatasetItem,
  ExtractorInfo,
  HardwareInfo,
  InspectionItem,
  ModelItem,
} from "./types";

type Tab = "inspect" | "batch" | "datasets" | "models" | "recommendations" | "benchmarks" | "history" | "audit" | "system";
type ArtifactView = "overlay" | "heatmap" | "mask" | "original";

export default function App() {
  const [tab, setTab] = useState<Tab>("inspect");
  const [apiOk, setApiOk] = useState<boolean | null>(null);
  const [models, setModels] = useState<ModelItem[]>([]);
  const [extractors, setExtractors] = useState<ExtractorInfo[]>([]);
  const [datasets, setDatasets] = useState<DatasetItem[]>([]);
  const [benchmarks, setBenchmarks] = useState<BenchmarkRunItem[]>([]);
  const [batches, setBatches] = useState<BatchJobItem[]>([]);
  const [inspections, setInspections] = useState<InspectionItem[]>([]);
  const [hardware, setHardware] = useState<HardwareInfo | null>(null);
  const [activeInspection, setActiveInspection] = useState<InspectionItem | null>(null);
  const [artifactView, setArtifactView] = useState<ArtifactView>("overlay");
  const [viewerZoom, setViewerZoom] = useState<number>(1);
  const [compareMode, setCompareMode] = useState<boolean>(false);
  const [selectedRegionId, setSelectedRegionId] = useState<number | null>(null);

  // Review state for Investigation
  const [humanDecision, setHumanDecision] = useState("");
  const [reviewNotes, setReviewNotes] = useState("");
  const [reviewMsg, setReviewMsg] = useState<string | null>(null);

  // History filter
  const [historyFilter, setHistoryFilter] = useState("");

  // Inspect form state
  const [inspectFile, setInspectFile] = useState<File | null>(null);
  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [overlayOpacity, setOverlayOpacity] = useState<number>(0.45);
  const [blockOnQualityFail, setBlockOnQualityFail] = useState<boolean>(true);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [inspectError, setInspectError] = useState<string | null>(null);

  // Train / Draft model form state
  const [modelName, setModelName] = useState("");
  const [modelDesc, setModelDesc] = useState("");
  const [algorithm, setAlgorithm] = useState("padim_lite");
  const [featureExtractor, setFeatureExtractor] = useState("multiscale_texture_v1");
  const [imageSize, setImageSize] = useState(256);
  const [gridSize, setGridSize] = useState(16);
  const [refFiles, setRefFiles] = useState<FileList | null>(null);
  const [trainLoading, setTrainLoading] = useState(false);
  const [trainError, setTrainError] = useState<string | null>(null);
  const [trainSuccess, setTrainSuccess] = useState<string | null>(null);
  const [thrDrafts, setThrDrafts] = useState<Record<string, string>>({});

  const refreshAll = async () => {
    try {
      await api.health();
      setApiOk(true);
      const [m, ex, ds, bm, bt, h, hw] = await Promise.all([
        api.listModels(),
        api.listExtractors(),
        api.listDatasets(),
        api.listBenchmarks(),
        api.listBatches(),
        api.listInspections(50, historyFilter || undefined),
        api.hardware(),
      ]);
      setModels(m);
      setExtractors(ex);
      setDatasets(ds);
      setBenchmarks(bm);
      setBatches(bt);
      setInspections(h);
      setHardware(hw);
      if (!selectedModelId && m.length > 0) {
        const active = m.find((x) => x.status === "ready" && x.is_active);
        const ready = active ?? m.find((x) => x.status === "ready");
        if (ready) setSelectedModelId(ready.id);
      }
    } catch {
      setApiOk(false);
    }
  };

  useEffect(() => {
    void refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [historyFilter]);

  useEffect(() => {
    if (activeInspection) {
      setHumanDecision(activeInspection.human_decision || "");
      setReviewNotes(activeInspection.review_notes || "");
      setReviewMsg(null);
      setViewerZoom(1);
      setSelectedRegionId(null);
    }
    // Reset review banner only when switching to a different inspection record.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeInspection?.id]);

  const openInspectionById = async (id: string) => {
    try {
      const item = await api.getInspection(id);
      setActiveInspection(item);
      setArtifactView(item.artifacts.overlay ? "overlay" : "original");
      setTab("inspect");
    } catch (err) {
      setInspectError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleInspectSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!inspectFile) {
      setInspectError("Select a static image to inspect.");
      return;
    }
    setInspectError(null);
    setInspectLoading(true);
    try {
      const form = new FormData();
      form.append("file", inspectFile);
      if (selectedModelId) form.append("model_id", selectedModelId);
      form.append("overlay_opacity", String(overlayOpacity));
      form.append("block_on_quality_fail", String(blockOnQualityFail));
      const res = await api.createInspection(form);
      setActiveInspection(res);
      setArtifactView(res.artifacts.overlay ? "overlay" : "original");
      setInspections((prev) => [res, ...prev.filter((i) => i.id !== res.id)]);
    } catch (err) {
      setInspectError(err instanceof Error ? err.message : String(err));
    } finally {
      setInspectLoading(false);
    }
  };

  const handleSaveReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeInspection) return;
    try {
      const updated = await api.saveReview(activeInspection.id, {
        human_decision: humanDecision,
        review_notes: reviewNotes,
      });
      setActiveInspection(updated);
      setInspections((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      setReviewMsg("Review saved.");
    } catch (err) {
      setReviewMsg(err instanceof Error ? err.message : String(err));
    }
  };

  const handleTrainSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!modelName.trim()) {
      setTrainError("Enter a model name.");
      return;
    }
    if (!refFiles || refFiles.length === 0) {
      setTrainError("Upload normal reference images to fit, or use Register Draft.");
      return;
    }
    setTrainError(null);
    setTrainSuccess(null);
    setTrainLoading(true);
    try {
      const form = new FormData();
      form.append("name", modelName.trim());
      form.append("description", modelDesc.trim());
      form.append("algorithm", algorithm);
      form.append("feature_extractor", featureExtractor);
      form.append("image_size", String(imageSize));
      form.append("grid_size", String(gridSize));
      Array.from(refFiles).forEach((f) => form.append("files", f));
      const created = await api.trainModel(form);
      setModels((prev) => [created, ...prev]);
      setSelectedModelId(created.id);
      setTrainSuccess(
        `Model "${created.name}" ready (${created.reference_count} refs, threshold ${created.threshold.toFixed(3)}).`
      );
      setModelName("");
      setModelDesc("");
      setRefFiles(null);
      await refreshAll();
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    } finally {
      setTrainLoading(false);
    }
  };

  const handleCreateDraft = async () => {
    if (!modelName.trim()) {
      setTrainError("Enter a model name to register a draft.");
      return;
    }
    setTrainError(null);
    setTrainSuccess(null);
    setTrainLoading(true);
    try {
      const created = await api.createDraftModel({
        name: modelName.trim(),
        description: modelDesc.trim(),
        algorithm,
        feature_extractor: featureExtractor,
        image_size: imageSize,
        grid_size: gridSize,
      });
      setModels((prev) => [created, ...prev]);
      setTrainSuccess(`Draft model "${created.name}" registered (status: untrained).`);
      setModelName("");
      setModelDesc("");
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    } finally {
      setTrainLoading(false);
    }
  };

  const handleActivateModel = async (id: string) => {
    setTrainError(null);
    try {
      await api.activateModel(id);
      setSelectedModelId(id);
      await refreshAll();
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDeactivateModel = async (id: string) => {
    setTrainError(null);
    try {
      await api.deactivateModel(id);
      await refreshAll();
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleVerifyModel = async (id: string) => {
    setTrainError(null);
    setTrainSuccess(null);
    try {
      const res = await api.verifyModel(id);
      if (res.integrity_ok) {
        setTrainSuccess(`Model "${res.name}" SHA-256 verified (${res.actual_sha256.slice(0, 12)}…).`);
      } else {
        setTrainError(`Model "${res.name}" integrity check FAILED: ${res.reason}`);
      }
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleThresholdSave = async (id: string) => {
    const val = Number(thrDrafts[id]);
    if (Number.isNaN(val) || val <= 0) {
      setTrainError("Threshold must be a positive number.");
      return;
    }
    setTrainError(null);
    try {
      await api.updateThreshold(id, val);
      setTrainSuccess(`Updated threshold to ${val.toFixed(3)} (uncalibrated).`);
      await refreshAll();
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleDeleteModel = async (id: string) => {
    try {
      await api.deleteModel(id);
      setModels((prev) => prev.filter((m) => m.id !== id));
      if (selectedModelId === id) setSelectedModelId("");
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleUnload = async () => {
    await api.unloadModel();
    await refreshAll();
  };

  const renderReliabilityBadge = (item: InspectionItem) => {
    const rs = item.reliability_state;
    if (rs === "unusable_image" || item.abstained)
      return <span className="badge badge-warn">UNUSABLE IMAGE</span>;
    if (rs === "processing_failed")
      return <span className="badge badge-anomaly">PROCESSING FAILED</span>;
    if (rs === "uncertain") return <span className="badge badge-warn">UNCERTAIN</span>;
    if (rs === "anomalous" || item.anomaly_detected)
      return <span className="badge badge-anomaly">ANOMALOUS</span>;
    if (item.status === "quality_only")
      return <span className="badge badge-info">QUALITY ONLY</span>;
    return <span className="badge badge-normal">NORMAL</span>;
  };

  const readyModels = models.filter((m) => m.status === "ready");
  const currentArtifactUrl = activeInspection
    ? activeInspection.artifacts[artifactView] || activeInspection.artifacts.original
    : null;

  const navItems: Array<{ id: Tab; label: string }> = [
    { id: "inspect", label: "Inspect" },
    { id: "batch", label: "Batch" },
    { id: "datasets", label: "Datasets" },
    { id: "models", label: "Models" },
    { id: "recommendations", label: "Recommendations" },
    { id: "audit", label: "Audit" },
    { id: "benchmarks", label: "Benchmarks" },
    { id: "history", label: "History" },
    { id: "system", label: "System" },
  ];

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">AE</div>
          <div>
            <div className="brand-title">AEGIS — Spatial Intelligence</div>
            <div className="brand-sub">Static-Image Industrial Anomaly Inspection</div>
          </div>
        </div>
        <nav className="nav-tabs" aria-label="Primary navigation">
          {navItems.map((n) => (
            <button
              key={n.id}
              data-testid={`nav-${n.id}`}
              className={`nav-btn ${tab === n.id ? "active" : ""}`}
              onClick={() => setTab(n.id)}
            >
              {n.label}
            </button>
          ))}
        </nav>
        <div
          data-testid="api-status"
          className={`status-pill ${apiOk === true ? "ok" : apiOk === false ? "err" : ""}`}
        >
          {apiOk === true ? "API ONLINE" : apiOk === false ? "API OFFLINE" : "CONNECTING..."}
        </div>
      </header>

      <main className="main">
        {apiOk === false && (
          <div className="banner banner-err">
            Backend API is unreachable at <code>/api/v1</code>. Start the FastAPI server with{" "}
            <code>.\scripts\start_dev.ps1</code> and click Refresh.
          </div>
        )}

        {tab === "inspect" && (
          <div className="grid-2">
            <section className="card">
              <h2 className="card-title">Run Inspection</h2>
              {inspectError && (
                <div className="banner banner-err" data-testid="inspect-error">
                  {inspectError}
                </div>
              )}
              <form onSubmit={handleInspectSubmit}>
                <div className="field">
                  <label htmlFor="inspect-file">Static Image (JPEG / PNG / BMP / TIFF / WebP)</label>
                  <input
                    id="inspect-file"
                    className="input"
                    type="file"
                    accept="image/jpeg,image/png,image/bmp,image/tiff,image/webp"
                    onChange={(e) => setInspectFile(e.target.files?.[0] ?? null)}
                  />
                </div>

                <div className="field">
                  <label htmlFor="inspect-model">Reference Model</label>
                  <select
                    id="inspect-model"
                    className="select"
                    value={selectedModelId}
                    onChange={(e) => setSelectedModelId(e.target.value)}
                  >
                    <option value="">Quality-Only Check (no model)</option>
                    {readyModels.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.is_active ? "★ " : ""}
                        {m.name} ({m.algorithm}, {m.feature_extractor})
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label htmlFor="inspect-opacity">
                    Overlay Opacity: {Math.round(overlayOpacity * 100)}%
                  </label>
                  <input
                    id="inspect-opacity"
                    style={{ width: "100%" }}
                    type="range"
                    min="0.1"
                    max="0.9"
                    step="0.05"
                    value={overlayOpacity}
                    onChange={(e) => setOverlayOpacity(Number(e.target.value))}
                  />
                </div>

                <label className="checkbox-row">
                  <input
                    type="checkbox"
                    checked={blockOnQualityFail}
                    onChange={(e) => setBlockOnQualityFail(e.target.checked)}
                  />
                  Abstain if image fails quality gate
                </label>

                <button
                  className="btn btn-primary"
                  type="submit"
                  disabled={inspectLoading}
                  data-testid="inspect-submit"
                >
                  {inspectLoading ? "Analyzing..." : "Inspect Image"}
                </button>
              </form>

              {readyModels.length === 0 && (
                <div className="banner banner-warn" style={{ marginTop: 14 }}>
                  No ready reference models yet. Open the <strong>Models</strong> tab to fit a{" "}
                  <code>padim_lite</code> or <code>patchcore_lite</code> baseline on normal images.
                </div>
              )}
            </section>

            <section className="stack">
              {!activeInspection ? (
                <div className="card empty-state">
                  Upload a static image to run quality gating, anomaly scoring, reliability
                  assessment, and spatial localisation.
                </div>
              ) : (
                <>
                  <div className="card" data-testid="inspection-result">
                    <div className="row-between" style={{ marginBottom: 14 }}>
                      <div className="row-actions">
                        {renderReliabilityBadge(activeInspection)}
                        <strong>{activeInspection.original_filename}</strong>
                        {activeInspection.review_required && (
                          <span className="badge badge-warn">HUMAN REVIEW REQUIRED</span>
                        )}
                      </div>
                      <div className="row-actions">
                        {activeInspection.artifacts.report && (
                          <a
                            className="btn btn-sm"
                            href={activeInspection.artifacts.report}
                            target="_blank"
                            rel="noreferrer"
                          >
                            JSON Report
                          </a>
                        )}
                        <a
                          className="btn btn-sm"
                          href={api.inspectionExportUrl(activeInspection.id, "csv")}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Regions CSV
                        </a>
                        <a
                          className="btn btn-sm"
                          href={api.inspectionExportUrl(activeInspection.id, "bundle")}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Evidence ZIP
                        </a>
                      </div>
                    </div>

                    <div
                      style={{
                        fontSize: 11.5,
                        color: "var(--muted)",
                        marginBottom: 12,
                        fontFamily: "var(--mono)",
                      }}
                    >
                      ID: {activeInspection.id} · Model:{" "}
                      {String(activeInspection.provenance.model_name || "quality-only")} · Extractor:{" "}
                      {String(activeInspection.provenance.feature_extractor || "none")} (
                      {String(activeInspection.provenance.extractor_device || "cpu")})
                    </div>

                    {activeInspection.abstained && (
                      <div className="banner banner-warn">
                        <strong>Abstained:</strong> {activeInspection.abstention_reason}
                      </div>
                    )}

                    <div
                      className="row-actions"
                      style={{ marginBottom: 12, flexWrap: "wrap" }}
                      data-testid="novelty-panel"
                    >
                      {activeInspection.novelty_status === "warning" ? (
                        <span
                          className="badge badge-warn"
                          title="Secondary experimental signal — does not alter primary decision."
                        >
                          EXPERIMENTAL NOVELTY WARNING
                        </span>
                      ) : activeInspection.novelty_status === "error" ? (
                        <span className="badge badge-anomaly">NOVELTY CHECK ERROR</span>
                      ) : activeInspection.novelty_status === "normal_range" ? (
                        <span className="badge badge-info">NOVELTY: NORMAL RANGE (EXP.)</span>
                      ) : (
                        <span className="badge" style={{ opacity: 0.75 }}>
                          NOVELTY: UNAVAILABLE
                        </span>
                      )}
                      {activeInspection.primary_novelty_disagreement && (
                        <span className="badge badge-warn">MODEL DISAGREEMENT</span>
                      )}
                      {activeInspection.novelty_score !== null &&
                        activeInspection.novelty_score !== undefined && (
                          <span className="mono" style={{ fontSize: 11.5, color: "var(--muted)" }}>
                            Ratio: {activeInspection.novelty_score.toFixed(3)} / Thr:{" "}
                            {activeInspection.novelty_threshold !== null &&
                            activeInspection.novelty_threshold !== undefined
                              ? activeInspection.novelty_threshold.toFixed(3)
                              : "—"}{" "}
                            (distance ratio, not probability)
                          </span>
                        )}
                      {activeInspection.novelty_warning_reason && (
                        <span style={{ fontSize: 11.5, color: "var(--muted)" }}>
                          {activeInspection.novelty_warning_reason}
                        </span>
                      )}
                    </div>

                    <div className="kpi-grid">
                      <div className="kpi">
                        <div className="kpi-label">Raw Score (Uncal.)</div>
                        <div className="kpi-val" data-testid="anomaly-score">
                          {activeInspection.anomaly_score !== null
                            ? activeInspection.anomaly_score.toFixed(3)
                            : "—"}
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Threshold</div>
                        <div className="kpi-val">
                          {activeInspection.threshold_used !== null
                            ? activeInspection.threshold_used.toFixed(3)
                            : "—"}
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Reliability State</div>
                        <div className="kpi-val" style={{ fontSize: 13 }}>
                          {activeInspection.reliability_state}
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Regions</div>
                        <div className="kpi-val">{activeInspection.region_count}</div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Anomalous Area</div>
                        <div className="kpi-val">
                          {(activeInspection.anomalous_area_ratio * 100).toFixed(2)}%
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Latency</div>
                        <div className="kpi-val">
                          {activeInspection.inference_ms !== null
                            ? `${activeInspection.inference_ms.toFixed(0)} ms`
                            : "—"}
                        </div>
                      </div>
                    </div>

                    <div className="row-between" style={{ marginBottom: 10 }}>
                      <div className="viewer-tabs" style={{ marginBottom: 0 }}>
                        {(["overlay", "heatmap", "mask", "original"] as ArtifactView[]).map((v) => (
                          <button
                            key={v}
                            className={`nav-btn ${artifactView === v ? "active" : ""}`}
                            disabled={!activeInspection.artifacts[v]}
                            onClick={() => setArtifactView(v)}
                          >
                            {v.charAt(0).toUpperCase() + v.slice(1)}
                          </button>
                        ))}
                      </div>
                      <div className="row-actions">
                        <button
                          className={`btn btn-sm ${compareMode ? "active" : ""}`}
                          type="button"
                          onClick={() => setCompareMode((c) => !c)}
                          disabled={!activeInspection.artifacts.original || artifactView === "original"}
                        >
                          {compareMode ? "Single View" : "Compare Original"}
                        </button>
                        <button
                          className="btn btn-sm"
                          type="button"
                          onClick={() => setViewerZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
                          disabled={viewerZoom <= 1}
                        >
                          -
                        </button>
                        <span className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>
                          {viewerZoom.toFixed(1)}x
                        </span>
                        <button
                          className="btn btn-sm"
                          type="button"
                          onClick={() => setViewerZoom((z) => Math.min(3, Number((z + 0.5).toFixed(1))))}
                          disabled={viewerZoom >= 3}
                        >
                          +
                        </button>
                        {viewerZoom > 1 && (
                          <button className="btn btn-sm" type="button" onClick={() => setViewerZoom(1)}>
                            Reset
                          </button>
                        )}
                      </div>
                    </div>

                    {compareMode && activeInspection.artifacts.original && artifactView !== "original" ? (
                      <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                        <div className="viewer-box" style={{ overflow: "auto" }}>
                          <img
                            src={activeInspection.artifacts.original}
                            alt="original comparison"
                            style={{ transform: `scale(${viewerZoom})`, transformOrigin: "top left" }}
                          />
                        </div>
                        <div className="viewer-box" style={{ overflow: "auto" }}>
                          {currentArtifactUrl && (
                            <img
                              src={currentArtifactUrl}
                              alt={artifactView}
                              style={{ transform: `scale(${viewerZoom})`, transformOrigin: "top left" }}
                            />
                          )}
                        </div>
                      </div>
                    ) : (
                      <div className="viewer-box" style={{ overflow: "auto" }}>
                        {currentArtifactUrl ? (
                          <img
                            src={currentArtifactUrl}
                            alt={artifactView}
                            style={{ transform: `scale(${viewerZoom})`, transformOrigin: "top left" }}
                          />
                        ) : (
                          <span style={{ color: "var(--muted)" }}>Artifact unavailable.</span>
                        )}
                      </div>
                    )}

                    {!activeInspection.score_is_calibrated &&
                      activeInspection.anomaly_score !== null && (
                        <div className="disclaimer">
                          <strong>Uncalibrated Distance Score:</strong> This is NOT a confidence
                          percentage or calibrated defect probability. Scores measure distance from
                          the fitted normal reference set and do not establish physical root cause.
                        </div>
                      )}
                  </div>

                  {activeInspection.regions.length > 0 && (
                    <div className="card">
                      <h3 className="card-title">
                        Detected Regions ({activeInspection.regions.length})
                      </h3>
                      <div className="table-wrap">
                        <table>
                          <thead>
                            <tr>
                              <th>ID</th>
                              <th>BBox (x, y, w, h)</th>
                              <th>Area (px)</th>
                              <th>Relative %</th>
                              <th>Peak Score</th>
                              <th>Mean Score</th>
                            </tr>
                          </thead>
                          <tbody>
                            {activeInspection.regions.map((r) => (
                              <tr
                                key={r.region_id}
                                onClick={() =>
                                  setSelectedRegionId((prev) =>
                                    prev === r.region_id ? null : r.region_id
                                  )
                                }
                                style={{
                                  cursor: "pointer",
                                  background:
                                    selectedRegionId === r.region_id
                                      ? "rgba(34,211,238,0.12)"
                                      : undefined,
                                }}
                              >
                                <td className="mono">R{r.region_id}</td>
                                <td className="mono">
                                  ({r.x}, {r.y}, {r.width}, {r.height})
                                </td>
                                <td className="mono">{r.area_px}</td>
                                <td className="mono">{(r.relative_area * 100).toFixed(3)}%</td>
                                <td className="mono">{r.peak_score.toFixed(3)}</td>
                                <td className="mono">{r.mean_score.toFixed(3)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}

                  <div className="card">
                    <h3 className="card-title">Human Investigation Review</h3>
                    {reviewMsg && <div className="banner banner-ok">{reviewMsg}</div>}
                    <form onSubmit={handleSaveReview}>
                      <div className="grid-2" style={{ gridTemplateColumns: "220px 1fr", gap: 10 }}>
                        <div className="field">
                          <label htmlFor="review-decision">Decision</label>
                          <select
                            id="review-decision"
                            className="select"
                            value={humanDecision}
                            onChange={(e) => setHumanDecision(e.target.value)}
                          >
                            <option value="">Pending review</option>
                            <option value="approved_normal">Approved Normal</option>
                            <option value="confirmed_anomaly">Confirmed Anomaly</option>
                            <option value="needs_reimage">Needs Re-image</option>
                          </select>
                        </div>
                        <div className="field">
                          <label htmlFor="review-notes">Investigation Notes</label>
                          <input
                            id="review-notes"
                            className="input"
                            value={reviewNotes}
                            onChange={(e) => setReviewNotes(e.target.value)}
                            placeholder="Record visual verification notes..."
                          />
                        </div>
                      </div>
                      <button className="btn btn-sm" type="submit">
                        Save Review Decision
                      </button>
                    </form>
                  </div>

                  <div className="card">
                    <h3 className="card-title">Image Quality Measurements</h3>
                    <div className="kpi-grid">
                      {Object.entries(activeInspection.quality.metrics || {}).map(([k, v]) => (
                        <div className="kpi" key={k}>
                          <div className="kpi-label">{k.replace(/_/g, " ")}</div>
                          <div className="kpi-val" style={{ fontSize: 15 }}>
                            {typeof v === "number" ? v.toFixed(2) : String(v)}
                          </div>
                        </div>
                      ))}
                    </div>
                    {activeInspection.quality.warnings.length > 0 && (
                      <div className="banner banner-warn">
                        <strong>Warnings:</strong> {activeInspection.quality.warnings.join(" | ")}
                      </div>
                    )}
                    {activeInspection.quality.recommendations.length > 0 && (
                      <div className="banner">
                        <strong>Recommendations:</strong>{" "}
                        {activeInspection.quality.recommendations.join(" | ")}
                      </div>
                    )}
                  </div>
                </>
              )}
            </section>
          </div>
        )}

        {tab === "batch" && (
          <BatchTab
            batches={batches}
            readyModels={readyModels}
            defaultModelId={selectedModelId}
            onRefresh={refreshAll}
            onOpenInspection={openInspectionById}
          />
        )}

        {tab === "datasets" && <DatasetsTab datasets={datasets} onRefresh={refreshAll} />}
        {tab === "recommendations" && (
          <RecommendationsTab
            apiBase={API_BASE}
            datasets={datasets}
            extractors={extractors}
            onRefreshModels={refreshAll}
          />
        )}

        {tab === "audit" && <AuditTab />}

        {tab === "benchmarks" && (
          <BenchmarksTab
            benchmarks={benchmarks}
            readyModels={readyModels}
            datasets={datasets}
            onRefresh={refreshAll}
          />
        )}

        {tab === "models" && (
          <div className="grid-2">
            <section className="card">
              <h2 className="card-title">Create / Fit Reference Model</h2>
              {trainError && <div className="banner banner-err">{trainError}</div>}
              {trainSuccess && <div className="banner banner-ok">{trainSuccess}</div>}
              <form onSubmit={handleTrainSubmit}>
                <div className="field">
                  <label htmlFor="model-name">Model Name</label>
                  <input
                    id="model-name"
                    className="input"
                    value={modelName}
                    onChange={(e) => setModelName(e.target.value)}
                    placeholder="e.g. Brushed Steel Surface v1"
                  />
                </div>
                <div className="field">
                  <label htmlFor="model-desc">Description</label>
                  <input
                    id="model-desc"
                    className="input"
                    value={modelDesc}
                    onChange={(e) => setModelDesc(e.target.value)}
                    placeholder="Optional inspection notes"
                  />
                </div>
                <div className="field">
                  <label htmlFor="model-algo">Algorithm</label>
                  <select
                    id="model-algo"
                    className="select"
                    value={algorithm}
                    onChange={(e) => setAlgorithm(e.target.value)}
                  >
                    <option value="padim_lite">PaDiM-lite (Mahalanobis Gaussian, ≥2 refs)</option>
                    <option value="patchcore_lite">PatchCore-lite (Memory Bank k-NN, ≥1 ref)</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="model-ext">Feature Extractor</label>
                  <select
                    id="model-ext"
                    className="select"
                    value={featureExtractor}
                    onChange={(e) => setFeatureExtractor(e.target.value)}
                  >
                    {extractors.length === 0 && (
                      <option value="multiscale_texture_v1">multiscale_texture_v1</option>
                    )}
                    {extractors.map((ex) => (
                      <option key={ex.name} value={ex.name} disabled={!ex.available}>
                        {ex.display_name} [{ex.available ? ex.device : "unavailable"}]
                      </option>
                    ))}
                  </select>
                </div>
                <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                  <div className="field">
                    <label htmlFor="model-size">Image Size</label>
                    <input
                      id="model-size"
                      className="input"
                      type="number"
                      min={64}
                      max={512}
                      step={32}
                      value={imageSize}
                      onChange={(e) => setImageSize(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="model-grid">Patch Grid</label>
                    <input
                      id="model-grid"
                      className="input"
                      type="number"
                      min={4}
                      max={32}
                      value={gridSize}
                      onChange={(e) => setGridSize(Number(e.target.value))}
                    />
                  </div>
                </div>
                <div className="field">
                  <label htmlFor="model-refs">Normal Reference Images (select multiple)</label>
                  <input
                    id="model-refs"
                    className="input"
                    type="file"
                    multiple
                    accept="image/jpeg,image/png,image/bmp,image/tiff,image/webp"
                    onChange={(e) => setRefFiles(e.target.files)}
                  />
                </div>
                <div className="stack" style={{ gap: 8 }}>
                  <button className="btn btn-primary" type="submit" disabled={trainLoading}>
                    {trainLoading ? "Fitting Model..." : "Create & Fit Model"}
                  </button>
                  <button
                    className="btn"
                    type="button"
                    disabled={trainLoading}
                    onClick={() => void handleCreateDraft()}
                  >
                    Register Draft (Untrained)
                  </button>
                </div>
              </form>
            </section>

            <section className="stack">
              <div className="card">
                <h2 className="card-title">Registered Models ({models.length})</h2>
                {models.length === 0 ? (
                  <div className="empty-state">No reference models registered yet.</div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Name / Extractor</th>
                          <th>Algorithm</th>
                          <th>Status</th>
                          <th>Refs</th>
                          <th>Threshold</th>
                          <th>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {models.map((m) => (
                          <tr key={m.id}>
                            <td>
                              <strong>
                                {m.is_active ? "★ " : ""}
                                {m.name}
                              </strong>
                              <div style={{ fontSize: 11, color: "var(--muted)" }}>
                                {m.feature_extractor} · {m.image_size}px
                                {m.artifact_sha256
                                  ? ` · sha:${m.artifact_sha256.slice(0, 8)}`
                                  : ""}
                              </div>
                            </td>
                            <td className="mono">{m.algorithm}</td>
                            <td>
                              <span
                                className={`badge ${
                                  m.status === "ready"
                                    ? "badge-normal"
                                    : m.status === "untrained"
                                    ? "badge-warn"
                                    : "badge-anomaly"
                                }`}
                              >
                                {m.status}
                              </span>
                            </td>
                            <td className="mono">{m.reference_count}</td>
                            <td>
                              <div className="row-actions">
                                <input
                                  className="inline-input"
                                  value={thrDrafts[m.id] ?? m.threshold.toFixed(3)}
                                  onChange={(e) =>
                                    setThrDrafts((p) => ({ ...p, [m.id]: e.target.value }))
                                  }
                                />
                                <button
                                  className="btn btn-sm"
                                  onClick={() => void handleThresholdSave(m.id)}
                                >
                                  Set
                                </button>
                              </div>
                            </td>
                            <td>
                              <div className="row-actions">
                                {m.status === "ready" && !m.is_active && (
                                  <button
                                    className="btn btn-sm"
                                    onClick={() => void handleActivateModel(m.id)}
                                  >
                                    Activate
                                  </button>
                                )}
                                {m.is_active && (
                                  <button
                                    className="btn btn-sm"
                                    onClick={() => void handleDeactivateModel(m.id)}
                                  >
                                    Deactivate
                                  </button>
                                )}
                                {m.status === "ready" && (
                                  <button
                                    className="btn btn-sm"
                                    onClick={() => void handleVerifyModel(m.id)}
                                  >
                                    Verify
                                  </button>
                                )}
                                <button
                                  className="btn btn-sm btn-danger"
                                  onClick={() => void handleDeleteModel(m.id)}
                                >
                                  Delete
                                </button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div className="card">
                <h3 className="card-title">Available Feature Extractors</h3>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Kind</th>
                        <th>Dims</th>
                        <th>Device</th>
                        <th>Cached</th>
                      </tr>
                    </thead>
                    <tbody>
                      {extractors.map((ex) => (
                        <tr key={ex.name}>
                          <td>
                            <strong>{ex.display_name}</strong>
                            <div style={{ fontSize: 11, color: "var(--muted)" }}>{ex.notes}</div>
                          </td>
                          <td className="mono">{ex.kind}</td>
                          <td className="mono">{ex.feature_dim}</td>
                          <td className="mono">{ex.device}</td>
                          <td>
                            <span
                              className={`badge ${
                                ex.available
                                  ? ex.weights_cached
                                    ? "badge-normal"
                                    : "badge-info"
                                  : "badge-anomaly"
                              }`}
                            >
                              {!ex.available ? "missing" : ex.weights_cached ? "ready" : "lazy-dl"}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </section>
          </div>
        )}

        {tab === "history" && (
          <section className="card">
            <div className="row-between" style={{ marginBottom: 12 }}>
              <h2 className="card-title" style={{ margin: 0 }}>
                Inspection History ({inspections.length})
              </h2>
              <div className="row-actions">
                <select
                  className="select"
                  style={{ width: 180 }}
                  value={historyFilter}
                  onChange={(e) => setHistoryFilter(e.target.value)}
                >
                  <option value="">All reliability states</option>
                  <option value="normal">normal</option>
                  <option value="anomalous">anomalous</option>
                  <option value="uncertain">uncertain</option>
                  <option value="unusable_image">unusable_image</option>
                  <option value="processing_failed">processing_failed</option>
                </select>
                <button className="btn btn-sm" onClick={() => void refreshAll()}>
                  Refresh
                </button>
              </div>
            </div>
            {inspections.length === 0 ? (
              <div className="empty-state">No inspections recorded yet.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Reliability</th>
                      <th>Score (raw)</th>
                      <th>Threshold</th>
                      <th>Regions</th>
                      <th>Review</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {inspections.map((item) => (
                      <tr key={item.id}>
                        <td>{item.original_filename}</td>
                        <td>{renderReliabilityBadge(item)}</td>
                        <td className="mono">
                          {item.anomaly_score !== null ? item.anomaly_score.toFixed(3) : "—"}
                        </td>
                        <td className="mono">
                          {item.threshold_used !== null ? item.threshold_used.toFixed(3) : "—"}
                        </td>
                        <td className="mono">{item.region_count}</td>
                        <td className="mono">
                          {item.human_decision || (item.review_required ? "required" : "—")}
                        </td>
                        <td>
                          <button
                            className="btn btn-sm"
                            onClick={() => {
                              setActiveInspection(item);
                              setArtifactView(item.artifacts.overlay ? "overlay" : "original");
                              setTab("inspect");
                            }}
                          >
                            Investigate
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {tab === "system" && (
          <section className="stack">
            <div className="card">
              <div className="row-between" style={{ marginBottom: 12 }}>
                <h2 className="card-title" style={{ margin: 0 }}>
                  Hardware Telemetry & Resource Guard
                </h2>
                <button className="btn btn-sm" onClick={() => void handleUnload()}>
                  Unload Cached Models & Backbone
                </button>
              </div>
              {hardware ? (
                <>
                  {hardware.low_memory_mode && (
                    <div className="banner banner-warn">
                      Low available RAM detected ({hardware.ram_available_gb} GB free). AEGIS is
                      operating in memory-conscious single-model cache mode.
                    </div>
                  )}
                  <div className="kpi-grid">
                    <div className="kpi">
                      <div className="kpi-label">CPU Cores</div>
                      <div className="kpi-val">
                        {hardware.cpu_count_physical}C / {hardware.cpu_count_logical}T
                      </div>
                    </div>
                    <div className="kpi">
                      <div className="kpi-label">RAM Available</div>
                      <div className="kpi-val">
                        {hardware.ram_available_gb} / {hardware.ram_total_gb} GB
                      </div>
                    </div>
                    <div className="kpi">
                      <div className="kpi-label">Disk Free</div>
                      <div className="kpi-val">{hardware.disk_free_gb} GB</div>
                    </div>
                    <div className="kpi">
                      <div className="kpi-label">Recommended Device</div>
                      <div className="kpi-val">{hardware.recommended_device.toUpperCase()}</div>
                    </div>
                    <div className="kpi">
                      <div className="kpi-label">Loaded Detector</div>
                      <div className="kpi-val" style={{ fontSize: 12 }}>
                        {hardware.cache?.loaded_model_id
                          ? hardware.cache.loaded_model_id.slice(0, 10)
                          : "none"}
                      </div>
                    </div>
                    <div className="kpi">
                      <div className="kpi-label">Loaded Backbone</div>
                      <div className="kpi-val" style={{ fontSize: 12 }}>
                        {hardware.cache?.loaded_backbone || "none"}
                      </div>
                    </div>
                  </div>
                  <div className="disclaimer">
                    <strong>Authorised Project Root:</strong> <code>{hardware.aegis_root}</code> —
                    Static images only. Video analysis and VIGIL features are explicitly out of
                    scope.
                  </div>
                </>
              ) : (
                <div className="empty-state">Hardware telemetry unavailable.</div>
              )}
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
