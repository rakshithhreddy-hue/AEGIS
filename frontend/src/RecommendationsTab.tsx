import React, { useEffect, useState } from "react";

export interface DatasetItem {
  name: string;
  train_normal?: number;
  val_normal?: number;
  val_anomaly?: number;
}

export interface ExtractorItem {
  name: string;
  label?: string;
  available?: boolean;
  weights_cached?: boolean;
}

interface CandidateEval {
  extractor: string;
  status: string;
  accepted: boolean;
  rejection_reasons: string[];
  metrics: Record<string, number | null>;
  mean_latency_ms?: number | null;
  p95_latency_ms?: number | null;
  fit_time_s?: number | null;
}

export interface RecommendationRunOut {
  id: string;
  dataset_id: string;
  dataset_fingerprint: string;
  policy: string;
  candidates: string[];
  status: string;
  current_candidate: string;
  completed_candidates: number;
  total_candidates: number;
  recommendation_status: string;
  recommended_extractor: string | null;
  result: {
    candidates?: CandidateEval[];
    limitations?: string[];
    rejection_reasons?: string[];
  };
  review_state: string;
  review_notes: string;
  draft_model_id: string | null;
  is_stale: boolean;
  error_message: string;
  created_at: string | null;
}

interface Props {
  apiBase: string;
  datasets: DatasetItem[];
  extractors: ExtractorItem[];
  onRefreshModels: () => void;
}

const POLICY_DESCRIPTIONS: Record<string, string> = {
  balanced: "Balanced AUROC, recall (>=0.75), and false-positive rate (<=0.35).",
  defect_sensitive: "Prioritises high defect recall (>=0.85) with relaxed FPR (<=0.50).",
  false_alarm_sensitive: "Minimises false alarms (FPR <=0.15) with recall >=0.60.",
  resource_efficient: "Prioritises lowest inference latency while meeting baseline AUROC/recall.",
};

function fmt(val: number | null | undefined, digits = 4): string {
  if (val === null || val === undefined || Number.isNaN(val)) return "N/A";
  return val.toFixed(digits);
}

export const RecommendationsTab: React.FC<Props> = ({
  apiBase,
  datasets,
  extractors,
  onRefreshModels,
}) => {
  const [datasetId, setDatasetId] = useState<string>(datasets[0]?.name || "");
  const [policy, setPolicy] = useState<string>("balanced");
  const [selectedCands, setSelectedCands] = useState<string[]>([
    "mobilenet_v3_small_v1",
    "multiscale_texture_v1",
  ]);
  const [runs, setRuns] = useState<RecommendationRunOut[]>([]);
  const [activeRun, setActiveRun] = useState<RecommendationRunOut | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string>("");
  const [reviewNotes, setReviewNotes] = useState<string>("");

  const fetchRuns = async () => {
    try {
      const res = await fetch(`${apiBase}/recommendations`);
      if (!res.ok) return;
      const data: RecommendationRunOut[] = await res.json();
      setRuns(data);
      if (data.length > 0 && !activeRun) {
        setActiveRun(data[0]);
      } else if (activeRun) {
        const updated = data.find((r) => r.id === activeRun.id);
        if (updated) setActiveRun(updated);
      }
    } catch {
      // ignore transient poll errors
    }
  };

  useEffect(() => {
    fetchRuns();
    const timer = window.setInterval(fetchRuns, 2500);
    return () => window.clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBase]);

  useEffect(() => {
    if (!datasetId && datasets.length > 0) {
      setDatasetId(datasets[0].name);
    }
  }, [datasets, datasetId]);

  const toggleCand = (name: string) => {
    setSelectedCands((prev) =>
      prev.includes(name) ? prev.filter((c) => c !== name) : [...prev, name]
    );
  };

  const handleStart = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!datasetId || selectedCands.length === 0) {
      setError("Select a dataset and at least one candidate extractor.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const res = await fetch(`${apiBase}/recommendations`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dataset_id: datasetId,
          policy,
          candidates: selectedCands,
        }),
      });
      const body = await res.json();
      if (!res.ok) {
        setError(body.detail || "Failed to start recommendation run.");
      } else {
        setActiveRun(body);
        await fetchRuns();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Network error");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCancel = async (id: string) => {
    await fetch(`${apiBase}/recommendations/${id}/cancel`, { method: "POST" });
    await fetchRuns();
  };

  const handleApprove = async (id: string) => {
    setError("");
    const res = await fetch(`${apiBase}/recommendations/${id}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notes: reviewNotes }),
    });
    const body = await res.json();
    if (!res.ok) {
      setError(body.detail || "Approval failed.");
    } else {
      setActiveRun(body);
      onRefreshModels();
      await fetchRuns();
    }
  };

  const handleReject = async (id: string) => {
    setError("");
    const res = await fetch(`${apiBase}/recommendations/${id}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notes: reviewNotes }),
    });
    const body = await res.json();
    if (!res.ok) {
      setError(body.detail || "Rejection failed.");
    } else {
      setActiveRun(body);
      await fetchRuns();
    }
  };

  const candRows = activeRun?.result?.candidates || [];

  return (
    <section className="panel" aria-label="Adaptive Model Recommendations">
      <h2>Adaptive Feature-Extractor Recommendations</h2>
      <p className="muted">
        Validation-only evaluation (<code>train/normal</code> + <code>val</code>). Never touches{" "}
        <code>test</code> data or auto-activates models.
      </p>

      {error && (
        <div className="alert error" role="alert">
          {error}
        </div>
      )}

      <form onSubmit={handleStart} className="grid-form">
        <label>
          Dataset
          <select value={datasetId} onChange={(e) => setDatasetId(e.target.value)}>
            {datasets.map((d) => (
              <option key={d.name} value={d.name}>
                {d.name}
              </option>
            ))}
          </select>
        </label>

        <label>
          Inspection Policy
          <select value={policy} onChange={(e) => setPolicy(e.target.value)}>
            {Object.keys(POLICY_DESCRIPTIONS).map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>

        <div>
          <span>Candidate Extractors</span>
          <div className="checkbox-row">
            {(extractors.length > 0
              ? extractors
              : [
                  { name: "mobilenet_v3_small_v1" },
                  { name: "multiscale_texture_v1" },
                ]
            ).map((ext) => (
              <label key={ext.name} className="inline-check">
                <input
                  type="checkbox"
                  checked={selectedCands.includes(ext.name)}
                  onChange={() => toggleCand(ext.name)}
                />
                {ext.name}
              </label>
            ))}
          </div>
        </div>

        <div className="actions">
          <button type="submit" disabled={submitting || !datasetId}>
            {submitting ? "Starting..." : "Run Validation Selection"}
          </button>
        </div>
      </form>
      <p className="muted">{POLICY_DESCRIPTIONS[policy]}</p>

      {activeRun && (
        <div className="card" style={{ marginTop: "1rem" }}>
          <h3>
            Run {activeRun.id} — Status: <strong>{activeRun.status}</strong>
            {activeRun.is_stale && <span className="badge warn">STALE</span>}
          </h3>
          <p>
            Dataset: <code>{activeRun.dataset_id}</code> | Policy:{" "}
            <code>{activeRun.policy}</code> | Progress:{" "}
            {activeRun.completed_candidates}/{activeRun.total_candidates}
            {activeRun.current_candidate ? ` (${activeRun.current_candidate})` : ""}
          </p>

          {(activeRun.status === "queued" || activeRun.status === "running") && (
            <button type="button" onClick={() => handleCancel(activeRun.id)}>
              Cancel Evaluation
            </button>
          )}

          {activeRun.status === "completed" && (
            <>
              <p>
                Outcome: <strong>{activeRun.recommendation_status}</strong> | Recommended:{" "}
                <strong>{activeRun.recommended_extractor || "None"}</strong> | Review:{" "}
                <strong>{activeRun.review_state}</strong>
                {activeRun.draft_model_id && (
                  <>
                    {" "}
                    | Draft Model: <code>{activeRun.draft_model_id}</code>
                  </>
                )}
              </p>

              {candRows.length > 0 && (
                <table>
                  <thead>
                    <tr>
                      <th>Extractor</th>
                      <th>Status</th>
                      <th>Accepted</th>
                      <th>AUROC</th>
                      <th>AP</th>
                      <th>F1</th>
                      <th>Recall</th>
                      <th>FPR</th>
                      <th>Pixel AP</th>
                      <th>AU-PRO</th>
                      <th>Latency (ms)</th>
                      <th>Rejection Reasons</th>
                    </tr>
                  </thead>
                  <tbody>
                    {candRows.map((c) => (
                      <tr key={c.extractor}>
                        <td>{c.extractor}</td>
                        <td>{c.status}</td>
                        <td>{c.accepted ? "Yes" : "No"}</td>
                        <td>{fmt(c.metrics?.auroc)}</td>
                        <td>{fmt(c.metrics?.average_precision)}</td>
                        <td>{fmt(c.metrics?.f1)}</td>
                        <td>{fmt(c.metrics?.recall)}</td>
                        <td>{fmt(c.metrics?.fpr)}</td>
                        <td>{fmt(c.metrics?.pixel_ap)}</td>
                        <td>{fmt(c.metrics?.au_pro)}</td>
                        <td>{fmt(c.mean_latency_ms, 1)}</td>
                        <td>{c.rejection_reasons?.join("; ") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              <div className="actions" style={{ marginTop: "0.75rem" }}>
                <input
                  type="text"
                  placeholder="Review notes (optional)"
                  value={reviewNotes}
                  onChange={(e) => setReviewNotes(e.target.value)}
                />
                {activeRun.review_state === "pending" &&
                  activeRun.recommendation_status === "recommended" &&
                  !activeRun.is_stale && (
                    <button type="button" onClick={() => handleApprove(activeRun.id)}>
                      Approve & Create Draft Model
                    </button>
                  )}
                {activeRun.review_state === "pending" && (
                  <button type="button" onClick={() => handleReject(activeRun.id)}>
                    Reject
                  </button>
                )}
                <a
                  href={`${apiBase}/recommendations/${activeRun.id}/export`}
                  target="_blank"
                  rel="noreferrer"
                >
                  Export JSON
                </a>
              </div>
            </>
          )}
        </div>
      )}

      {runs.length > 0 && (
        <div style={{ marginTop: "1rem" }}>
          <h3>Previous Recommendation Runs</h3>
          <ul>
            {runs.map((r) => (
              <li key={r.id}>
                <button type="button" onClick={() => setActiveRun(r)}>
                  {r.id} — {r.dataset_id} ({r.policy}) [{r.status}]{" "}
                  {r.recommended_extractor ? `-> ${r.recommended_extractor}` : ""}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
};
