import { useState, type FormEvent } from "react";
import { api } from "./api";
import type { BatchJobItem, ModelItem } from "./types";

interface Props {
  batches: BatchJobItem[];
  readyModels: ModelItem[];
  defaultModelId: string;
  onRefresh: () => Promise<void>;
  onOpenInspection: (inspectionId: string) => Promise<void>;
}

export function BatchTab({ batches, readyModels, defaultModelId, onRefresh, onOpenInspection }: Props) {
  const [name, setName] = useState("Local Batch Inspection");
  const [modelId, setModelId] = useState(defaultModelId);
  const [files, setFiles] = useState<FileList | null>(null);
  const [blockOnQuality, setBlockOnQuality] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [selectedBatchId, setSelectedBatchId] = useState<string>("");

  const activeBatch = batches.find((b) => b.id === selectedBatchId) ?? batches[0] ?? null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!files || files.length === 0) {
      setError("Select one or more static images for batch processing.");
      return;
    }
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const form = new FormData();
      form.append("name", name.trim() || "Local Batch Inspection");
      if (modelId || defaultModelId) form.append("model_id", modelId || defaultModelId);
      form.append("block_on_quality_fail", String(blockOnQuality));
      form.append("run_sync", "true");
      Array.from(files).forEach((f) => form.append("files", f));
      const job = await api.createBatch(form);
      setSelectedBatchId(job.id);
      setSuccess(
        `Batch "${job.name}" finished (${job.status}): ${job.succeeded_items} succeeded, ${job.failed_items} failed.`
      );
      setFiles(null);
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

  return (
    <div className="grid-2">
      <section className="card">
        <h2 className="card-title">Run Bounded Batch</h2>
        {error && <div className="banner banner-err">{error}</div>}
        {success && <div className="banner banner-ok">{success}</div>}
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="batch-name">Batch Name</label>
            <input
              id="batch-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="batch-model">Reference Model</label>
            <select
              id="batch-model"
              className="select"
              value={modelId || defaultModelId}
              onChange={(e) => setModelId(e.target.value)}
            >
              <option value="">Quality-Only Check (no model)</option>
              {readyModels.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name} ({m.algorithm})
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="batch-files">Images (max 50, sequential low-RAM execution)</label>
            <input
              id="batch-files"
              className="input"
              type="file"
              multiple
              accept="image/jpeg,image/png,image/bmp,image/tiff,image/webp"
              onChange={(e) => setFiles(e.target.files)}
            />
          </div>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={blockOnQuality}
              onChange={(e) => setBlockOnQuality(e.target.checked)}
            />
            Abstain images failing quality gate
          </label>
          <button className="btn btn-primary" type="submit" disabled={loading}>
            {loading ? "Processing Batch..." : "Start Batch Inspection"}
          </button>
        </form>
      </section>

      <section className="stack">
        <div className="card">
          <div className="row-between" style={{ marginBottom: 12 }}>
            <h2 className="card-title" style={{ margin: 0 }}>
              Batch Jobs ({batches.length})
            </h2>
            <button className="btn btn-sm" onClick={() => void onRefresh()}>
              Refresh
            </button>
          </div>
          {batches.length === 0 ? (
            <div className="empty-state">No batch jobs recorded yet.</div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Status</th>
                    <th>Progress</th>
                    <th>OK / Fail</th>
                    <th>Anomalies</th>
                    <th>Export</th>
                  </tr>
                </thead>
                <tbody>
                  {batches.map((b) => (
                    <tr
                      key={b.id}
                      style={{
                        background:
                          activeBatch?.id === b.id ? "rgba(34,211,238,0.06)" : undefined,
                      }}
                    >
                      <td>
                        <button
                          className="btn btn-sm"
                          onClick={() => setSelectedBatchId(b.id)}
                        >
                          {b.name}
                        </button>
                      </td>
                      <td>
                        <span className={`badge ${statusBadge(b.status)}`}>{b.status}</span>
                      </td>
                      <td className="mono">
                        {b.processed_items}/{b.total_items}
                      </td>
                      <td className="mono">
                        {b.succeeded_items} / {b.failed_items}
                      </td>
                      <td className="mono">{b.anomaly_count}</td>
                      <td>
                        <div className="row-actions">
                          <a
                            className="btn btn-sm"
                            href={api.batchExportUrl(b.id, "json")}
                            target="_blank"
                            rel="noreferrer"
                          >
                            JSON
                          </a>
                          <a
                            className="btn btn-sm"
                            href={api.batchExportUrl(b.id, "csv")}
                            target="_blank"
                            rel="noreferrer"
                          >
                            CSV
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
              <h3 className="card-title" style={{ margin: 0 }}>
                Per-Image Results — {activeBatch.name}
              </h3>
              <span className="mono" style={{ fontSize: 11, color: "var(--muted)" }}>
                ID: {activeBatch.id}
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
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>File</th>
                    <th>Status</th>
                    <th>Reliability</th>
                    <th>Score (raw)</th>
                    <th>Error / Action</th>
                  </tr>
                </thead>
                <tbody>
                  {activeBatch.items.map((it) => (
                    <tr key={it.id}>
                      <td>{it.filename}</td>
                      <td>
                        <span className={`badge ${statusBadge(it.status)}`}>{it.status}</span>
                      </td>
                      <td className="mono">{it.reliability_state || "—"}</td>
                      <td className="mono">
                        {it.anomaly_score !== null ? it.anomaly_score.toFixed(3) : "—"}
                      </td>
                      <td>
                        {it.inspection_id ? (
                          <button
                            className="btn btn-sm"
                            onClick={() => void onOpenInspection(it.inspection_id!)}
                          >
                            Investigate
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
