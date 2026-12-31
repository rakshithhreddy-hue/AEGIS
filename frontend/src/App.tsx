import { useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent } from "react";
import { api } from "./api";
import { BatchTab } from "./BatchTab";
import type { BatchJobItem, InspectionItem } from "./types";

type Tab = "inspect" | "batch" | "history";
type ArtifactView = "overlay" | "heatmap" | "mask" | "original";
type CompareMode = "single" | "slider" | "side_by_side";

const IMAGE_ACCEPT = "image/jpeg,image/png,image/bmp,image/tiff,image/webp";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function App() {
  const [tab, setTab] = useState<Tab>("inspect");
  const [apiState, setApiState] = useState<"connecting" | "ready" | "setup_needed" | "offline">(
    "connecting"
  );
  const [batches, setBatches] = useState<BatchJobItem[]>([]);
  const [inspections, setInspections] = useState<InspectionItem[]>([]);
  const [activeInspection, setActiveInspection] = useState<InspectionItem | null>(null);

  // Viewer controls
  const [artifactView, setArtifactView] = useState<ArtifactView>("overlay");
  const [compareMode, setCompareMode] = useState<CompareMode>("single");
  const [sliderPos, setSliderPos] = useState<number>(50);
  const [viewerZoom, setViewerZoom] = useState<number>(1);
  const [selectedRegionId, setSelectedRegionId] = useState<number | null>(null);

  // Review form
  const [humanDecision, setHumanDecision] = useState("");
  const [reviewNotes, setReviewNotes] = useState("");
  const [reviewMsg, setReviewMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [reviewSaving, setReviewSaving] = useState(false);

  // History controls
  const [historyFilter, setHistoryFilter] = useState("");
  const [historySearch, setHistorySearch] = useState("");

  // Inspect form
  const [inspectFile, setInspectFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [overlayOpacity, setOverlayOpacity] = useState<number>(0.48);
  const [blockOnQualityFail, setBlockOnQualityFail] = useState<boolean>(true);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [inspectError, setInspectError] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const refreshAll = async (filterOverride?: string) => {
    const activeFilter = filterOverride !== undefined ? filterOverride : historyFilter;
    try {
      const health = await api.health();
      const ready = Boolean((health as { inspection_ready?: boolean }).inspection_ready);
      setApiState(ready ? "ready" : "setup_needed");
      const [bt, h] = await Promise.all([
        api.listBatches(),
        api.listInspections(100, activeFilter || undefined),
      ]);
      setBatches(bt);
      setInspections(h);
    } catch {
      setApiState("offline");
    }
  };

  useEffect(() => {
    void refreshAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [historyFilter]);

  // Automatically reconnect if the backend is still booting when the page opens.
  useEffect(() => {
    if (apiState !== "offline" && apiState !== "connecting") return;
    const timer = window.setInterval(() => {
      void refreshAll();
    }, 2000);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiState, historyFilter]);

  // Manage local object URL preview for selected image.
  useEffect(() => {
    if (!inspectFile) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(inspectFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [inspectFile]);

  // Sync review inputs when switching inspections.
  useEffect(() => {
    if (!activeInspection) return;
    setHumanDecision(activeInspection.human_decision || "");
    setReviewNotes(activeInspection.review_notes || "");
    setReviewMsg(null);
    setViewerZoom(1);
    setSliderPos(50);
    setSelectedRegionId(null);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeInspection?.id]);

  const openInspectionById = async (id: string) => {
    try {
      const item = await api.getInspection(id);
      setActiveInspection(item);
      setArtifactView(item.artifacts.overlay ? "overlay" : "original");
      setCompareMode("single");
      setTab("inspect");
    } catch (err) {
      setInspectError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleSelectFile = (file: File | null) => {
    setInspectFile(file);
    setInspectError(null);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0] ?? null;
    if (f) handleSelectFile(f);
  };

  const handleInspectSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!inspectFile) {
      setInspectError("Please drop or select an image to inspect.");
      return;
    }
    setInspectError(null);
    setInspectLoading(true);
    try {
      const form = new FormData();
      form.append("file", inspectFile);
      form.append("overlay_opacity", String(overlayOpacity));
      form.append("block_on_quality_fail", String(blockOnQualityFail));
      const res = await api.createInspection(form);
      setActiveInspection(res);
      setArtifactView(res.artifacts.overlay ? "overlay" : "original");
      setCompareMode("single");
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
    setReviewSaving(true);
    setReviewMsg(null);
    try {
      const updated = await api.saveReview(activeInspection.id, {
        human_decision: humanDecision,
        review_notes: reviewNotes,
      });
      setActiveInspection(updated);
      setInspections((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      setReviewMsg({ kind: "ok", text: "Operator review saved." });
    } catch (err) {
      setReviewMsg({ kind: "err", text: err instanceof Error ? err.message : String(err) });
    } finally {
      setReviewSaving(false);
    }
  };

  const verdictInfo = (item: InspectionItem) => {
    if (item.abstained || item.reliability_state === "unusable_image") {
      return {
        tone: "verdict-warn",
        badge: "badge-warn",
        label: "UNUSABLE IMAGE",
        title: "Image Could Not Be Inspected",
        desc:
          item.abstention_reason ||
          "Image quality checks failed (blur, exposure, or contrast). Capture a clearer photo.",
      };
    }
    if (item.reliability_state === "uncertain") {
      return {
        tone: "verdict-warn",
        badge: "badge-warn",
        label: "REVIEW NEEDED",
        title: "Inconclusive — Manual Review Recommended",
        desc: "Result falls near the decision boundary or triggered a quality warning.",
      };
    }
    if (item.anomaly_detected || item.reliability_state === "anomalous") {
      return {
        tone: "verdict-anomaly",
        badge: "badge-anomaly",
        label: "DEFECT DETECTED",
        title: "Surface Anomaly Detected",
        desc: `${item.region_count} localized region${item.region_count === 1 ? "" : "s"} covering ${(
          item.anomalous_area_ratio * 100
        ).toFixed(2)}% of the image.`,
      };
    }
    return {
      tone: "verdict-normal",
      badge: "badge-normal",
      label: "PASS",
      title: "No Defect Detected",
      desc: "Image passed quality checks and matches the normal reference baseline.",
    };
  };

  const renderBadge = (item: InspectionItem) => {
    const v = verdictInfo(item);
    return <span className={`badge ${v.badge}`}>{v.label}</span>;
  };

  const filteredHistory = useMemo(() => {
    const q = historySearch.trim().toLowerCase();
    if (!q) return inspections;
    return inspections.filter((i) => i.original_filename.toLowerCase().includes(q));
  }, [inspections, historySearch]);

  const historyStats = useMemo(() => {
    const total = inspections.length;
    const defects = inspections.filter(
      (i) => i.anomaly_detected && i.reliability_state !== "unusable_image"
    ).length;
    const passed = inspections.filter((i) => i.reliability_state === "normal").length;
    const review = inspections.filter(
      (i) => i.review_required || i.reliability_state === "uncertain"
    ).length;
    return { total, defects, passed, review };
  }, [inspections]);

  const currentArtifactUrl = activeInspection
    ? activeInspection.artifacts[artifactView] || activeInspection.artifacts.original
    : null;

  const originalUrl = activeInspection?.artifacts.original || null;

  const statusMeta =
    apiState === "ready"
      ? { cls: "ok", text: "SYSTEM READY" }
      : apiState === "setup_needed"
      ? { cls: "warn", text: "BASELINE PENDING" }
      : apiState === "connecting"
      ? { cls: "", text: "CONNECTING..." }
      : { cls: "err", text: "OFFLINE" };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">AE</div>
          <div>
            <div className="brand-title">AEGIS — Spatial Intelligence</div>
            <div className="brand-sub">Automated Visual Defect Inspection</div>
          </div>
        </div>

        <nav className="nav-tabs" aria-label="Primary navigation">
          {(
            [
              { id: "inspect", label: "Inspect" },
              { id: "batch", label: "Batch" },
              { id: "history", label: "History" },
            ] as const
          ).map((n) => (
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

        <div data-testid="api-status" className={`status-pill ${statusMeta.cls}`}>
          <span className="status-dot" />
          {statusMeta.text}
        </div>
      </header>

      <main className="main">
        {apiState === "offline" && (
          <div className="banner banner-err">
            <span>Unable to reach the inspection engine. Retrying automatically...</span>
            <button className="btn btn-sm" onClick={() => void refreshAll()}>
              Retry Now
            </button>
          </div>
        )}

        {apiState === "setup_needed" && (
          <div className="banner banner-warn">
            <span>
              Inspection baseline is not loaded yet. Quality checks still run, and anomaly scoring
              will activate automatically once setup finishes.
            </span>
          </div>
        )}

        {tab === "inspect" && (
          <div className="inspect-layout">
            <section className="card">
              <h2 className="card-title">Inspect Image</h2>
              <p className="card-sub">
                Drop a static photo to detect and highlight surface defects automatically.
              </p>

              {inspectError && (
                <div className="banner banner-err" data-testid="inspect-error">
                  {inspectError}
                </div>
              )}

              <form onSubmit={handleInspectSubmit}>
                <div
                  className={`dropzone ${dragging ? "dragging" : ""}`}
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={handleDrop}
                >
                  <input
                    ref={fileInputRef}
                    id="inspect-file"
                    type="file"
                    accept={IMAGE_ACCEPT}
                    style={{ display: "none" }}
                    onChange={(e) => handleSelectFile(e.target.files?.[0] ?? null)}
                  />
                  {previewUrl ? (
                    <img src={previewUrl} alt="Selected preview" className="dropzone-preview" />
                  ) : (
                    <>
                      <div className="dropzone-icon" aria-hidden="true">
                        <svg
                          width="22"
                          height="22"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                        >
                          <rect x="3" y="3" width="18" height="18" rx="2" />
                          <circle cx="8.5" cy="8.5" r="1.5" />
                          <polyline points="21 15 16 10 5 21" />
                        </svg>
                      </div>
                      <div className="dropzone-title">Drop image here or click to upload</div>
                      <div className="dropzone-hint">JPEG, PNG, BMP, TIFF, WebP · up to 25 MB</div>
                    </>
                  )}
                </div>

                {inspectFile && (
                  <div className="file-chip">
                    <div style={{ minWidth: 0 }}>
                      <div className="file-chip-name">{inspectFile.name}</div>
                      <div className="file-chip-meta">{formatBytes(inspectFile.size)}</div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm btn-ghost"
                      onClick={() => {
                        handleSelectFile(null);
                        if (fileInputRef.current) fileInputRef.current.value = "";
                      }}
                    >
                      Remove
                    </button>
                  </div>
                )}

                <div className="field">
                  <div className="field-label-row">
                    <label htmlFor="inspect-opacity">Heatmap Overlay Strength</label>
                    <span className="mono muted" style={{ fontSize: 12 }}>
                      {Math.round(overlayOpacity * 100)}%
                    </span>
                  </div>
                  <input
                    id="inspect-opacity"
                    className="range-input"
                    type="range"
                    min="0.15"
                    max="0.85"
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
                  Automatically flag blurry or poorly lit images
                </label>

                <button
                  className="btn btn-primary"
                  type="submit"
                  disabled={inspectLoading || !inspectFile || apiState === "offline"}
                  data-testid="inspect-submit"
                >
                  {inspectLoading ? (
                    <>
                      <span className="spinner" /> Analyzing Image...
                    </>
                  ) : (
                    "Inspect Image"
                  )}
                </button>
              </form>
            </section>

            <section className="stack">
              {!activeInspection ? (
                <div className="card empty-state" style={{ minHeight: 420, justifyContent: "center" }}>
                  <div className="empty-icon" aria-hidden="true">
                    <svg
                      width="24"
                      height="24"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                    >
                      <circle cx="11" cy="11" r="8" />
                      <line x1="21" y1="21" x2="16.65" y2="16.65" />
                    </svg>
                  </div>
                  <div style={{ fontSize: 16, fontWeight: 700, color: "var(--text)" }}>
                    Ready to Inspect
                  </div>
                  <div style={{ maxWidth: 380, fontSize: 13 }}>
                    Upload a static image on the left to run automated quality gating, anomaly
                    detection, and visual defect localisation.
                  </div>
                </div>
              ) : (
                <>
                  <div className="card" data-testid="inspection-result">
                    {(() => {
                      const v = verdictInfo(activeInspection);
                      return (
                        <div className={`verdict-card ${v.tone}`}>
                          <div>
                            <div className="row-actions" style={{ marginBottom: 4 }}>
                              <span className={`badge ${v.badge}`}>{v.label}</span>
                              <span className="muted" style={{ fontSize: 12.5 }}>
                                {activeInspection.original_filename}
                              </span>
                            </div>
                            <div className="verdict-title">{v.title}</div>
                            <div className="verdict-desc">{v.desc}</div>
                          </div>

                          <div className="row-actions">
                            <a
                              className="btn btn-sm"
                              href={api.inspectionExportUrl(activeInspection.id, "bundle")}
                              target="_blank"
                              rel="noreferrer"
                            >
                              Evidence ZIP
                            </a>
                            <a
                              className="btn btn-sm"
                              href={api.inspectionExportUrl(activeInspection.id, "csv")}
                              target="_blank"
                              rel="noreferrer"
                            >
                              CSV
                            </a>
                            {activeInspection.artifacts.report && (
                              <a
                                className="btn btn-sm"
                                href={activeInspection.artifacts.report}
                                target="_blank"
                                rel="noreferrer"
                              >
                                JSON
                              </a>
                            )}
                          </div>
                        </div>
                      );
                    })()}

                    <div className="kpi-grid">
                      <div className="kpi">
                        <div className="kpi-label">Defect Regions</div>
                        <div className="kpi-val">{activeInspection.region_count}</div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Affected Area</div>
                        <div className="kpi-val">
                          {(activeInspection.anomalous_area_ratio * 100).toFixed(2)}%
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Anomaly Index</div>
                        <div className="kpi-val" data-testid="anomaly-score">
                          {activeInspection.anomaly_score !== null
                            ? activeInspection.anomaly_score.toFixed(3)
                            : "—"}
                        </div>
                        <div className="kpi-sub">
                          Threshold:{" "}
                          {activeInspection.threshold_used !== null
                            ? activeInspection.threshold_used.toFixed(3)
                            : "—"}{" "}
                          (raw distance)
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Quality Check</div>
                        <div
                          className="kpi-val"
                          style={{
                            fontSize: 15,
                            color: activeInspection.quality_passed ? "var(--green)" : "var(--amber)",
                          }}
                        >
                          {activeInspection.quality_passed ? "PASSED" : "FAILED"}
                        </div>
                        <div className="kpi-sub">
                          {activeInspection.width} × {activeInspection.height} px
                        </div>
                      </div>
                      <div className="kpi">
                        <div className="kpi-label">Process Time</div>
                        <div className="kpi-val">
                          {activeInspection.inference_ms !== null
                            ? `${activeInspection.inference_ms.toFixed(0)} ms`
                            : "—"}
                        </div>
                      </div>
                    </div>

                    <div className="viewer-toolbar">
                      <div className="segmented" role="tablist" aria-label="Image overlay view">
                        {(
                          [
                            { id: "overlay", label: "Overlay" },
                            { id: "heatmap", label: "Heatmap" },
                            { id: "mask", label: "Mask" },
                            { id: "original", label: "Original" },
                          ] as const
                        ).map((v) => (
                          <button
                            key={v.id}
                            className={`nav-btn ${artifactView === v.id ? "active" : ""}`}
                            style={{ padding: "5px 12px", fontSize: 12 }}
                            disabled={!activeInspection.artifacts[v.id]}
                            onClick={() => {
                              setArtifactView(v.id);
                              if (v.id === "original") setCompareMode("single");
                            }}
                          >
                            {v.label}
                          </button>
                        ))}
                      </div>

                      <div className="row-actions">
                        <div className="segmented">
                          <button
                            type="button"
                            className={`nav-btn ${compareMode === "single" ? "active" : ""}`}
                            style={{ padding: "5px 10px", fontSize: 12 }}
                            onClick={() => setCompareMode("single")}
                          >
                            Single
                          </button>
                          <button
                            type="button"
                            className={`nav-btn ${compareMode === "slider" ? "active" : ""}`}
                            style={{ padding: "5px 10px", fontSize: 12 }}
                            disabled={!originalUrl || artifactView === "original"}
                            onClick={() => setCompareMode("slider")}
                          >
                            Slider
                          </button>
                          <button
                            type="button"
                            className={`nav-btn ${compareMode === "side_by_side" ? "active" : ""}`}
                            style={{ padding: "5px 10px", fontSize: 12 }}
                            disabled={!originalUrl || artifactView === "original"}
                            onClick={() => setCompareMode("side_by_side")}
                          >
                            Split
                          </button>
                        </div>

                        {compareMode === "single" && (
                          <div className="row-actions" style={{ gap: 4 }}>
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => setViewerZoom((z) => Math.max(1, Number((z - 0.5).toFixed(1))))}
                              disabled={viewerZoom <= 1}
                            >
                              −
                            </button>
                            <span className="mono muted" style={{ fontSize: 11.5, minWidth: 34, textAlign: "center" }}>
                              {viewerZoom.toFixed(1)}×
                            </span>
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => setViewerZoom((z) => Math.min(3, Number((z + 0.5).toFixed(1))))}
                              disabled={viewerZoom >= 3}
                            >
                              +
                            </button>
                          </div>
                        )}
                      </div>
                    </div>

                    {compareMode === "slider" && originalUrl && currentArtifactUrl ? (
                      <div className="slider-wrap">
                        <img src={originalUrl} alt="Original" className="slider-base" />
                        <img
                          src={currentArtifactUrl}
                          alt={artifactView}
                          className="slider-overlay"
                          style={{ clipPath: `inset(0 ${100 - sliderPos}% 0 0)` }}
                        />
                        <div className="slider-divider" style={{ left: `${sliderPos}%` }} />
                        <input
                          type="range"
                          min="0"
                          max="100"
                          value={sliderPos}
                          aria-label="Compare original and overlay"
                          className="slider-control"
                          onChange={(e) => setSliderPos(Number(e.target.value))}
                        />
                      </div>
                    ) : compareMode === "side_by_side" && originalUrl && currentArtifactUrl ? (
                      <div className="compare-grid">
                        <div>
                          <div className="compare-pane-label">Original Image</div>
                          <div className="viewer-frame" style={{ minHeight: 280 }}>
                            <img src={originalUrl} alt="Original" />
                          </div>
                        </div>
                        <div>
                          <div className="compare-pane-label">{artifactView} View</div>
                          <div className="viewer-frame" style={{ minHeight: 280 }}>
                            <img src={currentArtifactUrl} alt={artifactView} />
                          </div>
                        </div>
                      </div>
                    ) : (
                      <div className="viewer-frame">
                        {currentArtifactUrl ? (
                          <img
                            src={currentArtifactUrl}
                            alt={`Inspection ${artifactView}`}
                            style={{ width: viewerZoom > 1 ? `${viewerZoom * 100}%` : undefined }}
                          />
                        ) : (
                          <div className="muted">No image preview available.</div>
                        )}
                      </div>
                    )}

                    {activeInspection.regions.length > 0 && (
                      <div style={{ marginTop: 18 }}>
                        <h3 className="card-title" style={{ fontSize: 14, marginBottom: 8 }}>
                          Localized Defect Regions ({activeInspection.regions.length})
                        </h3>
                        <div className="table-wrap">
                          <table>
                            <thead>
                              <tr>
                                <th>#</th>
                                <th>Location (x, y)</th>
                                <th>Size (w × h)</th>
                                <th>Area</th>
                                <th>Peak Score</th>
                              </tr>
                            </thead>
                            <tbody>
                              {activeInspection.regions.map((reg) => (
                                <tr
                                  key={reg.region_id}
                                  className={
                                    selectedRegionId === reg.region_id ? "row-selected" : undefined
                                  }
                                  style={{ cursor: "pointer" }}
                                  onClick={() =>
                                    setSelectedRegionId((prev) =>
                                      prev === reg.region_id ? null : reg.region_id
                                    )
                                  }
                                >
                                  <td className="mono">{reg.region_id}</td>
                                  <td className="mono">
                                    ({reg.x}, {reg.y})
                                  </td>
                                  <td className="mono">
                                    {reg.width} × {reg.height} px
                                  </td>
                                  <td className="mono">{reg.area_px} px²</td>
                                  <td className="mono">{reg.peak_score.toFixed(3)}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    )}
                  </div>

                  <div className="card card-tight">
                    <h3 className="card-title" style={{ fontSize: 14, marginBottom: 10 }}>
                      Operator Review
                    </h3>
                    {reviewMsg && (
                      <div
                        className={`banner ${reviewMsg.kind === "ok" ? "banner-ok" : "banner-err"}`}
                        style={{ marginBottom: 12 }}
                      >
                        {reviewMsg.text}
                      </div>
                    )}
                    <form onSubmit={handleSaveReview} className="review-grid">
                      <div>
                        <label
                          htmlFor="review-decision"
                          style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6, color: "var(--text-soft)" }}
                        >
                          Decision
                        </label>
                        <select
                          id="review-decision"
                          className="select"
                          value={humanDecision}
                          onChange={(e) => setHumanDecision(e.target.value)}
                        >
                          <option value="">Not reviewed yet</option>
                          <option value="confirmed_anomaly">Confirmed Defect</option>
                          <option value="false_positive">False Alarm (Normal)</option>
                          <option value="approved_normal">Approved Normal</option>
                          <option value="needs_escalation">Needs Escalation</option>
                        </select>
                      </div>
                      <div>
                        <label
                          htmlFor="review-notes"
                          style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 6, color: "var(--text-soft)" }}
                        >
                          Notes
                        </label>
                        <input
                          id="review-notes"
                          className="input"
                          value={reviewNotes}
                          onChange={(e) => setReviewNotes(e.target.value)}
                          placeholder="Optional observation or lot note..."
                        />
                      </div>
                      <button className="btn" type="submit" disabled={reviewSaving}>
                        {reviewSaving ? "Saving..." : "Save Review"}
                      </button>
                    </form>
                  </div>
                </>
              )}
            </section>
          </div>
        )}

        {tab === "batch" && (
          <BatchTab
            batches={batches}
            systemReady={apiState !== "offline"}
            onRefresh={() => refreshAll()}
            onOpenInspection={openInspectionById}
          />
        )}

        {tab === "history" && (
          <div className="stack">
            <div className="kpi-grid">
              <div className="kpi">
                <div className="kpi-label">Total Inspections</div>
                <div className="kpi-val">{historyStats.total}</div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Passed</div>
                <div className="kpi-val" style={{ color: "var(--green)" }}>
                  {historyStats.passed}
                </div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Defects Flagged</div>
                <div className="kpi-val" style={{ color: "var(--red)" }}>
                  {historyStats.defects}
                </div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Review / Unusable</div>
                <div className="kpi-val" style={{ color: "var(--amber)" }}>
                  {historyStats.review}
                </div>
              </div>
            </div>

            <div className="card">
              <div className="filter-bar">
                <div className="pill-row">
                  {(
                    [
                      { id: "", label: "All" },
                      { id: "anomalous", label: "Defects" },
                      { id: "normal", label: "Passed" },
                      { id: "uncertain", label: "Review Needed" },
                      { id: "unusable_image", label: "Unusable" },
                    ] as const
                  ).map((f) => (
                    <button
                      key={f.id || "all"}
                      className={`btn btn-sm ${historyFilter === f.id ? "btn-active" : ""}`}
                      onClick={() => setHistoryFilter(f.id)}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>

                <div className="row-actions">
                  <input
                    className="input"
                    style={{ width: 220, padding: "6px 11px" }}
                    placeholder="Search filename..."
                    value={historySearch}
                    onChange={(e) => setHistorySearch(e.target.value)}
                  />
                  <button className="btn btn-sm" onClick={() => void refreshAll()}>
                    Refresh
                  </button>
                </div>
              </div>

              {filteredHistory.length === 0 ? (
                <div className="empty-state">
                  <div className="muted">No matching inspection records found.</div>
                </div>
              ) : (
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Image</th>
                        <th>Result</th>
                        <th>Anomaly Index</th>
                        <th>Regions</th>
                        <th>Time</th>
                        <th>Review</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredHistory.map((item) => (
                        <tr key={item.id}>
                          <td>
                            <div style={{ fontWeight: 600 }}>{item.original_filename}</div>
                            <div className="muted" style={{ fontSize: 11 }}>
                              {new Date(item.created_at).toLocaleString()}
                            </div>
                          </td>
                          <td>{renderBadge(item)}</td>
                          <td className="mono">
                            {item.anomaly_score !== null ? item.anomaly_score.toFixed(3) : "—"}
                          </td>
                          <td className="mono">{item.region_count}</td>
                          <td className="mono">
                            {item.inference_ms !== null ? `${item.inference_ms.toFixed(0)} ms` : "—"}
                          </td>
                          <td className="muted" style={{ fontSize: 12 }}>
                            {item.human_decision ? item.human_decision.replace(/_/g, " ") : "—"}
                          </td>
                          <td>
                            <button
                              className="btn btn-sm"
                              onClick={() => void openInspectionById(item.id)}
                            >
                              Open
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}
      </main>

      <footer className="footer">
        AEGIS — Spatial Intelligence · Local-first static-image defect inspection · All processing
        stays on this device
      </footer>
    </div>
  );
}
