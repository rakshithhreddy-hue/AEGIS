import type {
  BenchmarkRunItem,
  DatasetItem,
  HardwareInfo,
  InspectionItem,
  ModelItem,
} from "./types";

const BASE = "/api/v1";

async function parseJson<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err?.detail) message = String(err.detail);
    } catch {
      // keep default message
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => fetch(`${BASE}/health`).then(parseJson<Record<string, unknown>>),
  hardware: () => fetch(`${BASE}/system/hardware`).then(parseJson<HardwareInfo>),
  unloadModel: () =>
    fetch(`${BASE}/system/unload-model`, { method: "POST" }).then(parseJson<{ status: string }>),

  listModels: () => fetch(`${BASE}/models`).then(parseJson<ModelItem[]>),
  trainModel: (form: FormData) =>
    fetch(`${BASE}/models/train`, { method: "POST", body: form }).then(parseJson<ModelItem>),
  updateThreshold: (id: string, threshold: number) =>
    fetch(`${BASE}/models/${id}/threshold`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ threshold }),
    }).then(parseJson<ModelItem>),
  deleteModel: (id: string) =>
    fetch(`${BASE}/models/${id}`, { method: "DELETE" }).then(parseJson<{ status: string }>),

  listInspections: (limit = 50) =>
    fetch(`${BASE}/inspections?limit=${limit}`).then(parseJson<InspectionItem[]>),
  createInspection: (form: FormData) =>
    fetch(`${BASE}/inspections`, { method: "POST", body: form }).then(parseJson<InspectionItem>),

  listDatasets: () => fetch(`${BASE}/datasets`).then(parseJson<DatasetItem[]>),
  registerDataset: (body: {
    name: string;
    version: string;
    license_name: string;
    rel_path: string;
  }) =>
    fetch(`${BASE}/datasets/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(parseJson<DatasetItem>),

  listBenchmarks: () => fetch(`${BASE}/benchmarks`).then(parseJson<BenchmarkRunItem[]>),
  evaluateBenchmark: (body: {
    name: string;
    model_id?: string | null;
    dataset_id?: string | null;
    labels: number[];
    scores: number[];
    threshold?: number | null;
    calibration_method?: string | null;
  }) =>
    fetch(`${BASE}/benchmarks/evaluate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(parseJson<BenchmarkRunItem>),
};
