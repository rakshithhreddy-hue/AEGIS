import { useRef, useState, type DragEvent, type FormEvent } from "react";
import { api } from "./api";
import type { BatchJobItem } from "./types";

interface Props {
  batches: BatchJobItem[];
  systemReady: boolean;
  onRefresh: () => Promise<void>;
  onOpenInspection: (inspectionId: string) => Promise<void>;
}

const IMAGE_ACCEPT = "image/jpeg,image/png,image/bmp,image/tiff,image/webp";

export function BatchTab({ batches, systemReady, onRefresh, onOpenInspection }: Props) {
  const [name, setName] = useState("Inspection Batch");
  const [files, setFiles] = useState<File[]>([]);
  const [blockOnQuality, setBlockOnQuality] = useState(true);
  const [dragging, setDragging] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [selectedBatchId, setSelectedBatchId] = useState<string>("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  const activeBatch = batches.find((b) => b.id === selectedBatchId) ?? batches[0] ?? null;

  const addFiles = (list: FileList | null) => {
    if (!list) return;
    const incoming = Array.from(list).slice(0, 50);
    setFiles(incoming);
    setError(null);
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragging(false);
    addFiles(e.dataTransfer.files);
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (files.length === 0) {
      setError("Select or drop one or more images to inspect.");
      return;
    }
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const form = new FormData();
      form.append("name", name.trim() || "Inspection Batch");
      form.append("block_on_quality_fail", String(blockOnQuality));
      form.append("run_sync", "true");
      files.forEach((f) => form.append("files", f));
      const job = await api.createBatch(form);
      setSelectedBatchId(job.id);
      setSuccess(
        `Completed "${job.name}": ${job.succeeded_items} processed, ${job.anomaly_count} flagged, ${job.failed_items} failed.`
      );
      setFiles([]);
      if (inputRef.current) inputRef.current.value = "";
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleCancel = async (id: string) => {
    try {
      await api.cancelBatch(id);
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const statusBadge = (status: string) => {
    if (status === "completed" || status === "succeeded") return "badge-normal";
    if (status === "running" || status === "pending") return "badge-info";
    if (status === "completed_with_errors" || status === "cancelled" || status === "interrupted")
      return "badge-warn";
    return "badge-anomaly";
  };

  const itemVerdict = (state: string | null, detected: boolean | null) => {
    if (state === "unusable_image") return <span className="badge badge-warn">Unusable</span>;
    if (state === "uncertain") return <span className="badge badge-warn">Review</span>;
    if (state === "anomalous" || detected) return <span className="badge badge-anomaly">Defect</span>;
    if (state === "normal") return <span className="badge badge-normal">Pass</span>;
    return <span className="badge badge-info">{state || "—"}</span>;
  };

  return (
    <div className="inspect-layout">
      <section className="card">
        <h2 className="card-title">Batch Inspection</h2>
        <p className="card-sub">
          Upload up to 50 static images for sequential, memory-safe anomaly inspection.
        </p>

        {error && <div className="banner banner-err">{error}</div>}
        {success && <div className="banner banner-ok">{success}</div>}

        <form onSubmit={handleSubmit}>
          <div
            className={`dropzone ${dragging ? "dragging" : ""}`}
            style={{ minHeight: 170 }}
            onClick={() => inputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
          >
            <input
              ref={inputRef}
              id="batch-files"
              type="file"
              multiple
              accept={IMAGE_ACCEPT}
              style={{ display: "none" }}
              onChange={(e) => addFiles(e.target.files)}
            />
            <div className="dropzone-icon" aria-hidden="true">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
                <polyline points="17 8 12 3 7 8" />
                <line x1="12" y1="3" x2="12" y2="15" />
              </svg>
            </div>
            <div className="dropzone-title">
              {files.length > 0
                ? `${files.length} image${files.length === 1 ? "" : "s"} selected`
                : "Drop images here or click to browse"}
            </div>
            <div className="dropzone-hint">JPEG, PNG, BMP, TIFF, WebP · up to 50 images</div>
          </div>

          {files.length > 0 && (
            <div className="file-chip">
              <span className="file-chip-name">
                {files.length === 1 ? files[0].name : `${files[0].name} + ${files.length - 1} more`}
              </span>
              <button
                type="button"
                className="btn btn-sm btn-ghost"
                onClick={() => {
                  setFiles([]);
                  if (inputRef.current) inputRef.current.value = "";
                }}
              >
                Clear
              </button>
            </div>
          )}

          <div className="field">
            <label htmlFor="batch-name">Batch Label</label>
            <input
              id="batch-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Morning Lot #14"
            />
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={blockOnQuality}
              onChange={(e) => setBlockOnQuality(e.target.checked)}
            />
            Skip images that fail quality checks
          </label>

          <button className="btn btn-primary" type="submit" disabled={loading || !systemReady}>
            {loading ? (
              <>
                <span className="spinner" /> Processing {files.length} Image
                {files.length === 1 ? "" : "s"}...
              </>
            ) : (
              "Run Batch Inspection"
            )}
          </button>
        </form>
      </section>

      <section className="stack">
        <div className="card">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <div>
              <h2 className="card-title">Recent Batches</h2>
              <p className="card-sub" style={{ marginBottom: 0 }}>
                {batches.length} batch run{batches.length === 1 ? "" : "s"} saved locally
              </p>
            </div>
            <button className="btn btn-sm" onClick={() => void onRefresh()}>
              Refresh
            </button>
          </div>

          {batches.length === 0 ? (
            <div className="empty-state">
              <div className="muted">No batch inspections yet. Upload multiple images on the left to start.</div>
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Batch</th>
                    <th>Status</th>
                    <th>Processed</th>
                    <th>Defects</th>
                    <th>Export</th>
                  </tr>
                </thead>
                <tbody>
                  {batches.map((b) => (
                    <tr
                      key={b.id}
                      className={activeBatch?.id === b.id ? "row-selected" : undefined}
                      style={{ cursor: "pointer" }}
                      onClick={() => setSelectedBatchId(b.id)}
                    >
                      <td>
                        <strong>{b.name}</strong>
                        <div className="muted" style={{ fontSize: 11 }}>
                          {new Date(b.created_at).toLocaleString()}
                        </div>
                      </td>
                      <td>
                        <span className={`badge ${statusBadge(b.status)}`}>
                          {b.status.replace(/_/g, " ")}
                        </span>
                      </td>
                      <td className="mono">
                        {b.succeeded_items}/{b.total_items}
                        {b.failed_items > 0 ? ` (${b.failed_items} err)` : ""}
                      </td>
                      <td className="mono">{b.anomaly_count}</td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <div className="row-actions">
                          <a
                            className="btn btn-sm"
                            href={api.batchExportUrl(b.id, "csv")}
                            target="_blank"
                            rel="noreferrer"
                          >
                            CSV
                          </a>
                          <a
                            className="btn btn-sm"
                            href={api.batchExportUrl(b.id, "json")}
                            target="_blank"
                            rel="noreferrer"
                          >
                            JSON
                          </a>
                          {(b.status === "pending" || b.status === "running") && (
                            <button
                              className="btn btn-sm btn-danger"
                              onClick={() => void handleCancel(b.id)}
                            >
                              Cancel
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {activeBatch && (
          <div className="card">
            <div className="row-between">
              <div>
                <h3 className="card-title">{activeBatch.name}</h3>
                <p className="card-sub" style={{ marginBottom: 0 }}>
                  {activeBatch.processed_items} of {activeBatch.total_items} images processed ·{" "}
                  {activeBatch.anomaly_count} flagged
                </p>
              </div>
              <span className={`badge ${statusBadge(activeBatch.status)}`}>
                {activeBatch.status.replace(/_/g, " ")}
              </span>
            </div>

            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${
                    activeBatch.total_items > 0
                      ? Math.round((activeBatch.processed_items / activeBatch.total_items) * 100)
                      : 0
                  }%`,
                }}
              />
            </div>

            <div className="kpi-grid">
              <div className="kpi">
                <div className="kpi-label">Total</div>
                <div className="kpi-val">{activeBatch.total_items}</div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Succeeded</div>
                <div className="kpi-val" style={{ color: "var(--green)" }}>
                  {activeBatch.succeeded_items}
                </div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Defects</div>
                <div className="kpi-val" style={{ color: "var(--red)" }}>
                  {activeBatch.anomaly_count}
                </div>
              </div>
              <div className="kpi">
                <div className="kpi-label">Failed</div>
                <div className="kpi-val" style={{ color: "var(--amber)" }}>
                  {activeBatch.failed_items}
                </div>
              </div>
            </div>

            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Image</th>
                    <th>Result</th>
                    <th>Anomaly Index</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {activeBatch.items.map((it) => (
                    <tr key={it.id}>
                      <td style={{ fontWeight: 500 }}>{it.filename}</td>
                      <td>
                        {it.status === "failed" ? (
                          <span className="badge badge-anomaly">Error</span>
                        ) : (
                          itemVerdict(it.reliability_state, it.anomaly_detected)
                        )}
                      </td>
                      <td className="mono">
                        {it.anomaly_score !== null ? it.anomaly_score.toFixed(3) : "—"}
                      </td>
                      <td>
                        {it.inspection_id ? (
                          <button
                            className="btn btn-sm"
                            onClick={() => void onOpenInspection(it.inspection_id!)}
                          >
                            View Result
                          </button>
                        ) : (
                          <span style={{ color: "var(--red)", fontSize: 12 }}>
                            {it.error_message || "—"}
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
