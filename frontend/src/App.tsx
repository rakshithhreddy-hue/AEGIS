import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import type { HardwareInfo, InspectionItem, ModelItem } from "./types";

type Tab = "inspect" | "models" | "history" | "system";
type ArtifactView = "overlay" | "heatmap" | "mask" | "original";

export default function App() {
  const [tab, setTab] = useState<Tab>("inspect");
  const [apiOk, setApiOk] = useState<boolean | null>(null);
  const [models, setModels] = useState<ModelItem[]>([]);
  const [inspections, setInspections] = useState<InspectionItem[]>([]);
  const [hardware, setHardware] = useState<HardwareInfo | null>(null);
  const [activeInspection, setActiveInspection] = useState<InspectionItem | null>(null);
  const [artifactView, setArtifactView] = useState<ArtifactView>("overlay");

  // Inspect form state
  const [inspectFile, setInspectFile] = useState<File | null>(null);
  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [overlayOpacity, setOverlayOpacity] = useState<number>(0.45);
  const [blockOnQualityFail, setBlockOnQualityFail] = useState<boolean>(true);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [inspectError, setInspectError] = useState<string | null>(null);

  // Train form state
  const [modelName, setModelName] = useState("");
  const [modelDesc, setModelDesc] = useState("");
  const [algorithm, setAlgorithm] = useState("padim_lite");
  const [imageSize, setImageSize] = useState(256);
  const [gridSize, setGridSize] = useState(16);
  const [refFiles, setRefFiles] = useState<FileList | null>(null);
  const [trainLoading, setTrainLoading] = useState(false);
  const [trainError, setTrainError] = useState<string | null>(null);
  const [trainSuccess, setTrainSuccess] = useState<string | null>(null);

  const refreshAll = async () => {
    try {
      await api.health();
      setApiOk(true);
      const [m, h, hw] = await Promise.all([
        api.listModels(),
        api.listInspections(50),
        api.hardware(),
      ]);
      setModels(m);
      setInspections(h);
      setHardware(hw);
      if (!selectedModelId && m.length > 0) {
        const ready = m.find((x) => x.status === "ready");
        if (ready) setSelectedModelId(ready.id);
      }
    } catch {
      setApiOk(false);
    }
  };

  useEffect(() => {
    void refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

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

  const handleTrainSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!modelName.trim()) {
      setTrainError("Enter a model name.");
      return;
    }
    if (!refFiles || refFiles.length === 0) {
      setTrainError("Upload normal reference images.");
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
    } catch (err) {
      setTrainError(err instanceof Error ? err.message : String(err));
    } finally {
      setTrainLoading(false);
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

  const renderBadge = (item: InspectionItem) => {
    if (item.abstained) return <span className="badge badge-warn">ABSTAINED</span>;
    if (item.status === "quality_only") return <span className="badge badge-info">QUALITY ONLY</span>;
    if (item.anomaly_detected) return <span className="badge badge-anomaly">ANOMALY</span>;
    return <span className="badge badge-normal">NORMAL</span>;
  };

  const readyModels = models.filter((m) => m.status === "ready");
  const currentArtifactUrl = activeInspection
    ? activeInspection.artifacts[artifactView] || activeInspection.artifacts.original
    : null;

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
        <nav className="nav-tabs">
          {(["inspect", "models", "history", "system"] as Tab[]).map((t) => (
            <button
              key={t}
              className={`nav-btn ${tab === t ? "active" : ""}`}
              onClick={() => setTab(t)}
            >
              {t.charAt(0).toUpperCase() + t.slice(1)}
            </button>
          ))}
        </nav>
        <div className={`status-pill ${apiOk === true ? "ok" : apiOk === false ? "err" : ""}`}>
          {apiOk === true ? "API ONLINE" : apiOk === false ? "API OFFLINE" : "CONNECTING..."}
        </div>
      </header>

      <main className="main">
        {tab === "inspect" && (
          <div className="grid-2">
            <section className="card">
              <h2 className="card-title">Run Inspection</h2>
              {inspectError && <div className="banner banner-err">{inspectError}</div>}
              <form onSubmit={handleInspectSubmit}>
                <div className="field">
                  <label>Static Image (JPEG / PNG / BMP / TIFF / WebP)</label>
                  <input
                    className="input"
                    type="file"
                    accept="image/jpeg,image/png,image/bmp,image/tiff,image/webp"
                    onChange={(e) => setInspectFile(e.target.files?.[0] ?? null)}
                  />
                </div>

                <div className="field">
                  <label>Reference Model</label>
                  <select
                    className="select"
                    value={selectedModelId}
                    onChange={(e) => setSelectedModelId(e.target.value)}
                  >
                    <option value="">Quality-Only Check (no model)</option>
                    {readyModels.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name} ({m.algorithm}, {m.reference_count} refs)
                      </option>
                    ))}
                  </select>
                </div>

                <div className="field">
                  <label>Overlay Opacity: {Math.round(overlayOpacity * 100)}%</label>
                  <input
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

                <button className="btn btn-primary" type="submit" disabled={inspectLoading}>
                  {inspectLoading ? "Analyzing..." : "Inspect Image"}
                </button>
              </form>

              {readyModels.length === 0 && (
                <div className="banner banner-warn" style={{ marginTop: 14 }}>
                  No trained reference models yet. Open the <strong>Models</strong> tab to fit a{" "}
                  <code>padim_lite</code> or <code>patchcore_lite</code> baseline on normal images.
                </div>
              )}
            </section>

            <section className="stack">
              {!activeInspection ? (
                <div className="card empty-state">
                  Upload a static image to run quality gating, anomaly scoring, and spatial
                  localisation.
                </div>
              ) : (
                <>
                  <div className="card">
                    <div className="row-between" style={{ marginBottom: 14 }}>
                      <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                        {renderBadge(activeInspection)}
                        <strong>{activeInspection.original_filename}</strong>
                        {activeInspection.review_required && (
                          <span className="badge badge-warn">REVIEW REQUIRED</span>
                        )}
                      </div>
                      {activeInspection.artifacts.report && (
                        <a
                          className="btn btn-sm"
                          href={activeInspection.artifacts.report}
                          target="_blank"
                          rel="noreferrer"
                        >
                          Download JSON Report
                        </a>
                      )}
                    </div>

                    {activeInspection.abstained && (
                      <div className="banner banner-warn">
                        <strong>Abstained:</strong> {activeInspection.abstention_reason}
                      </div>
                    )}

                    <div className="kpi-grid">
                      <div className="kpi">
                        <div className="kpi-label">Anomaly Score</div>
                        <div className="kpi-val">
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
                      <div className="kpi">
                        <div className="kpi-label">Quality Gate</div>
                        <div className="kpi-val">
                          {activeInspection.quality_passed ? "PASS" : "FAIL"}
                        </div>
                      </div>
                    </div>

                    <div className="viewer-tabs">
                      {(["overlay", "heatmap", "mask", "original"] as ArtifactView[]).map((v) => {
                        const available = Boolean(activeInspection.artifacts[v]);
                        return (
                          <button
                            key={v}
                            className={`nav-btn ${artifactView === v ? "active" : ""}`}
                            disabled={!available}
                            onClick={() => setArtifactView(v)}
                          >
                            {v.charAt(0).toUpperCase() + v.slice(1)}
                          </button>
                        );
                      })}
                    </div>

                    <div className="viewer-box">
                      {currentArtifactUrl ? (
                        <img src={currentArtifactUrl} alt={artifactView} />
                      ) : (
                        <span style={{ color: "var(--muted)" }}>Artifact unavailable.</span>
                      )}
                    </div>

                    {!activeInspection.score_is_calibrated && activeInspection.anomaly_score !== null && (
                      <div className="disclaimer">
                        <strong>Uncalibrated Distance Score:</strong> Scores reflect distance from
                        the fitted normal reference distribution, not a calibrated defect
                        probability or proof of physical root cause.
                      </div>
                    )}
                  </div>

                  {activeInspection.regions.length > 0 && (
                    <div className="card">
                      <h3 className="card-title">Detected Regions ({activeInspection.regions.length})</h3>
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
                              <tr key={r.region_id}>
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

        {tab === "models" && (
          <div className="grid-2">
            <section className="card">
              <h2 className="card-title">Train Reference Model</h2>
              {trainError && <div className="banner banner-err">{trainError}</div>}
              {trainSuccess && <div className="banner banner-ok">{trainSuccess}</div>}
              <form onSubmit={handleTrainSubmit}>
                <div className="field">
                  <label>Model Name</label>
                  <input
                    className="input"
                    value={modelName}
                    onChange={(e) => setModelName(e.target.value)}
                    placeholder="e.g. Brushed Steel Surface v1"
                  />
                </div>
                <div className="field">
                  <label>Description</label>
                  <input
                    className="input"
                    value={modelDesc}
                    onChange={(e) => setModelDesc(e.target.value)}
                    placeholder="Optional inspection notes"
                  />
                </div>
                <div className="field">
                  <label>Algorithm</label>
                  <select
                    className="select"
                    value={algorithm}
                    onChange={(e) => setAlgorithm(e.target.value)}
                  >
                    <option value="padim_lite">PaDiM-lite (Mahalanobis Gaussian, ≥2 refs)</option>
                    <option value="patchcore_lite">PatchCore-lite (Memory Bank k-NN, ≥1 ref)</option>
                  </select>
                </div>
                <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
                  <div className="field">
                    <label>Image Size</label>
                    <input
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
                    <label>Patch Grid</label>
                    <input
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
                  <label>Normal Reference Images (select multiple)</label>
                  <input
                    className="input"
                    type="file"
                    multiple
                    accept="image/jpeg,image/png,image/bmp,image/tiff,image/webp"
                    onChange={(e) => setRefFiles(e.target.files)}
                  />
                </div>
                <button className="btn btn-primary" type="submit" disabled={trainLoading}>
                  {trainLoading ? "Fitting Model..." : "Fit Normal Reference Model"}
                </button>
              </form>
            </section>

            <section className="card">
              <h2 className="card-title">Registered Models ({models.length})</h2>
              {models.length === 0 ? (
                <div className="empty-state">No reference models trained yet.</div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Name</th>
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
                            <strong>{m.name}</strong>
                            <div style={{ fontSize: 11, color: "var(--muted)" }}>
                              {m.feature_extractor} · {m.image_size}px
                            </div>
                          </td>
                          <td className="mono">{m.algorithm}</td>
                          <td>
                            <span
                              className={`badge ${
                                m.status === "ready" ? "badge-normal" : "badge-anomaly"
                              }`}
                            >
                              {m.status}
                            </span>
                          </td>
                          <td className="mono">{m.reference_count}</td>
                          <td className="mono">{m.threshold.toFixed(3)}</td>
                          <td>
                            <button
                              className="btn btn-sm btn-danger"
                              onClick={() => handleDeleteModel(m.id)}
                            >
                              Delete
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>
        )}

        {tab === "history" && (
          <section className="card">
            <div className="row-between" style={{ marginBottom: 12 }}>
              <h2 className="card-title" style={{ margin: 0 }}>
                Inspection History ({inspections.length})
              </h2>
              <button className="btn btn-sm" onClick={() => void refreshAll()}>
                Refresh
              </button>
            </div>
            {inspections.length === 0 ? (
              <div className="empty-state">No inspections recorded yet.</div>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Status</th>
                      <th>Score</th>
                      <th>Threshold</th>
                      <th>Regions</th>
                      <th>Latency</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {inspections.map((item) => (
                      <tr key={item.id}>
                        <td>{item.original_filename}</td>
                        <td>{renderBadge(item)}</td>
                        <td className="mono">
                          {item.anomaly_score !== null ? item.anomaly_score.toFixed(3) : "—"}
                        </td>
                        <td className="mono">
                          {item.threshold_used !== null ? item.threshold_used.toFixed(3) : "—"}
                        </td>
                        <td className="mono">{item.region_count}</td>
                        <td className="mono">
                          {item.inference_ms !== null ? `${item.inference_ms.toFixed(0)} ms` : "—"}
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
                            View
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
                <button className="btn btn-sm" onClick={handleUnload}>
                  Unload Cached Model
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
                      <div className="kpi-label">Active Device</div>
                      <div className="kpi-val">{hardware.recommended_device.toUpperCase()}</div>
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
