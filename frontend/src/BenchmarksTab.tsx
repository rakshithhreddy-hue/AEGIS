import { useState, type FormEvent } from "react";
import { api } from "./api";
import type { BenchmarkRunItem, DatasetItem, ModelItem } from "./types";

interface Props {
  benchmarks: BenchmarkRunItem[];
  readyModels: ModelItem[];
  datasets: DatasetItem[];
  onRefresh: () => Promise<void>;
}

export function BenchmarksTab({ benchmarks, readyModels, datasets, onRefresh }: Props) {
  const [runName, setRunName] = useState("Dataset Evaluation");
  const [modelId, setModelId] = useState(readyModels[0]?.id ?? "");
  const [datasetId, setDatasetId] = useState(datasets[0]?.id ?? "");
  const [split, setSplit] = useState<"val" | "test">("test");
  const [calMethod, setCalMethod] = useState<"" | "youden" | "f1">("");

  // Custom scores fallback form
  const [customName, setCustomName] = useState("Manual Score Evaluation");
  const [labelsText, setLabelsText] = useState("0,0,0,1,1,1");
  const [scoresText, setScoresText] = useState("0.2,0.35,0.4,1.2,1.5,1.9");
  const [customCal, setCustomCal] = useState<"" | "youden" | "f1">("youden");
  const [customThreshold, setCustomThreshold] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const handleRunDataset = async (e: FormEvent) => {
    e.preventDefault();
    const chosenModel = modelId || readyModels[0]?.id;
    const chosenDataset = datasetId || datasets[0]?.id;
    if (!chosenModel || !chosenDataset) {
      setError("Select both a ready reference model and a registered dataset.");
      return;
    }
    setError(null);
    setSuccess(null);
    setLoading(true);
    try {
      const res = await api.runDatasetBenchmark({
        name: runName.trim() || "Dataset Evaluation",
        model_id: chosenModel,
        dataset_id: chosenDataset,
        split,
        calibration_method: split === "val" && calMethod ? calMethod : null,
      });
      setSuccess(
        `Benchmark "${res.name}" complete (n=${res.sample_count}, AUROC=${res.auroc ?? "n/a"}, F1=${res.f1}).`
      );
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleCustomEval = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      const labels = labelsText
        .split(",")
        .map((s) => Number(s.trim()))
        .filter((n) => !Number.isNaN(n));
      const scores = scoresText
        .split(",")
        .map((s) => Number(s.trim()))
        .filter((n) => !Number.isNaN(n));
      if (labels.length === 0 || labels.length !== scores.length) {
        setError("Provide comma-separated labels (0/1) and scores of equal length.");
        return;
      }
      setLoading(true);
      const res = await api.evaluateBenchmark({
        name: customName.trim() || "Manual Evaluation",
        labels,
        scores,
        threshold: customThreshold ? Number(customThreshold) : null,
        calibration_method: customCal || null,
      });
      setSuccess(
        `Evaluation "${res.name}" saved (threshold=${res.threshold_used.toFixed(3)}, F1=${res.f1}).`
      );
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const handleDelete = async (id: string) => {
    await api.deleteBenchmark(id);
    await onRefresh();
  };

  const handleApplyThreshold = async (id: string) => {
    setError(null);
    setSuccess(null);
    try {
      const m = await api.applyBenchmarkThreshold(id);
      setSuccess(
        `Applied validation threshold ${m.threshold.toFixed(3)} to model "${m.name}" (still uncalibrated distance score).`
      );
      await onRefresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="grid-2">
      <section className="stack">
        <div className="card">
          <h2 className="card-title">Run Model on Dataset</h2>
          {error && <div className="banner banner-err">{error}</div>}
          {success && <div className="banner banner-ok">{success}</div>}
          <form onSubmit={handleRunDataset}>
            <div className="field">
              <label htmlFor="bm-name">Benchmark Name</label>
              <input
                id="bm-name"
                className="input"
                value={runName}
                onChange={(e) => setRunName(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="bm-model">Ready Model</label>
              <select
                id="bm-model"
                className="select"
                value={modelId || readyModels[0]?.id || ""}
                onChange={(e) => setModelId(e.target.value)}
              >
                {readyModels.length === 0 && <option value="">No ready models</option>}
                {readyModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.algorithm}, {m.feature_extractor})
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label htmlFor="bm-dataset">Registered Dataset</label>
              <select
                id="bm-dataset"
                className="select"
                value={datasetId || datasets[0]?.id || ""}
                onChange={(e) => setDatasetId(e.target.value)}
              >
                {datasets.length === 0 && <option value="">No datasets registered</option>}
                {datasets.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name} ({d.total_items} items)
                  </option>
                ))}
              </select>
            </div>
            <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field">
                <label htmlFor="bm-split">Split</label>
                <select
                  id="bm-split"
                  className="select"
                  value={split}
                  onChange={(e) => setSplit(e.target.value as "val" | "test")}
                >
                  <option value="val">val (calibration allowed)</option>
                  <option value="test">test (held-out only)</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="bm-cal">Threshold Tuning</label>
                <select
                  id="bm-cal"
                  className="select"
                  disabled={split !== "val"}
                  value={split === "val" ? calMethod : ""}
                  onChange={(e) => setCalMethod(e.target.value as "" | "youden" | "f1")}
                >
                  <option value="">Use model threshold</option>
                  <option value="youden">Youden J (val only)</option>
                  <option value="f1">F1-max (val only)</option>
                </select>
              </div>
            </div>
            <button
              className="btn btn-primary"
              type="submit"
              disabled={loading || readyModels.length === 0 || datasets.length === 0}
            >
              {loading ? "Running Inference..." : "Run Real Dataset Benchmark"}
            </button>
          </form>
        </div>

        <div className="card">
          <h2 className="card-title">Evaluate Custom Scores</h2>
          <form onSubmit={handleCustomEval}>
            <div className="field">
              <label htmlFor="ce-name">Run Name</label>
              <input
                id="ce-name"
                className="input"
                value={customName}
                onChange={(e) => setCustomName(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="ce-labels">Labels (0=normal, 1=anomaly)</label>
              <input
                id="ce-labels"
                className="input"
                value={labelsText}
                onChange={(e) => setLabelsText(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="ce-scores">Scores (comma-separated)</label>
              <input
                id="ce-scores"
                className="input"
                value={scoresText}
                onChange={(e) => setScoresText(e.target.value)}
              />
            </div>
            <div className="grid-2" style={{ gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field">
                <label htmlFor="ce-cal">Method</label>
                <select
                  id="ce-cal"
                  className="select"
                  value={customCal}
                  onChange={(e) => setCustomCal(e.target.value as "" | "youden" | "f1")}
                >
                  <option value="youden">Youden J</option>
                  <option value="f1">F1-max</option>
                  <option value="">Fixed threshold</option>
                </select>
              </div>
              <div className="field">
                <label htmlFor="ce-thr">Threshold (if fixed)</label>
                <input
                  id="ce-thr"
                  className="input"
                  value={customThreshold}
                  onChange={(e) => setCustomThreshold(e.target.value)}
                  placeholder="e.g. 0.85"
                />
              </div>
            </div>
            <button className="btn" style={{ width: "100%" }} type="submit" disabled={loading}>
              Evaluate & Save Benchmark
            </button>
          </form>
        </div>
      </section>

      <section className="card">
        <h2 className="card-title">Benchmark Runs ({benchmarks.length})</h2>
        {benchmarks.length === 0 ? (
          <div className="empty-state">No benchmark runs recorded yet.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Name</th>
                  <th>Samples</th>
                  <th>Thr / Method</th>
                  <th>AUROC</th>
                  <th>AP</th>
                  <th>P / R / F1</th>
                  <th>FPR / FNR</th>
                  <th>Latency</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {benchmarks.map((b) => (
                  <tr key={b.id}>
                    <td>
                      <strong>{b.name}</strong>
                    </td>
                    <td className="mono">{b.sample_count}</td>
                    <td className="mono">
                      {b.threshold_used.toFixed(3)} ({b.calibration_method})
                    </td>
                    <td className="mono">{b.auroc !== null ? b.auroc.toFixed(3) : "—"}</td>
                    <td className="mono">
                      {b.average_precision !== null ? b.average_precision.toFixed(3) : "—"}
                    </td>
                    <td className="mono">
                      {b.precision.toFixed(2)}/{b.recall.toFixed(2)}/{b.f1.toFixed(2)}
                    </td>
                    <td className="mono">
                      {b.fpr.toFixed(2)}/{b.fnr.toFixed(2)}
                    </td>
                    <td className="mono">
                      {b.mean_latency_ms !== null ? `${b.mean_latency_ms.toFixed(1)}ms` : "—"}
                    </td>
                    <td>
                      <div className="row-actions">
                        {b.model_id && b.calibration_method !== "none" && b.metrics.split !== "test" && (
                          <button
                            className="btn btn-sm"
                            onClick={() => void handleApplyThreshold(b.id)}
                          >
                            Apply Thr
                          </button>
                        )}
                        <button
                          className="btn btn-sm btn-danger"
                          onClick={() => void handleDelete(b.id)}
                        >
                          Del
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="disclaimer">
          <strong>Important:</strong> Youden J / F1-max threshold selection is{" "}
          <strong>not</strong> probability calibration. Never tune thresholds on a held-out test
          split.
        </div>
      </section>
    </div>
  );
}
