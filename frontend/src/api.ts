import type {
  BatchJobItem,
  BenchmarkRunItem,
  DatasetItem,
  DatasetManifest,
  ExtractorInfo,
  HardwareInfo,
  InspectionItem,
  ModelItem,
} from "./types";

export const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, "") || "/api/v1";
const BASE = API_BASE;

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

  listExtractors: () => fetch(`${BASE}/models/extractors`).then(parseJson<ExtractorInfo[]>),
  listModels: () => fetch(`${BASE}/models`).then(parseJson<ModelItem[]>),
  createDraftModel: (body: {
    name: string;
    description: string;
    algorithm: string;
    feature_extractor: string;
    image_size: number;
    grid_size: number;
  }) =>
    fetch(`${BASE}/models`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(parseJson<ModelItem>),
  fitModel: (id: string, form: FormData) =>
    fetch(`${BASE}/models/${id}/fit`, { method: "POST", body: form }).then(parseJson<ModelItem>),
  trainModel: (form: FormData) =>
    fetch(`${BASE}/models/train`, { method: "POST", body: form }).then(parseJson<ModelItem>),
  activateModel: (id: string) =>
    fetch(`${BASE}/models/${id}/activate`, { method: "POST" }).then(parseJson<ModelItem>),
  deactivateModel: (id: string) =>
    fetch(`${BASE}/models/${id}/deactivate`, { method: "POST" }).then(parseJson<ModelItem>),
  verifyModel: (id: string) =>
    fetch(`${BASE}/models/${id}/verify`).then(
      parseJson<{
        model_id: string;
        name: string;
        status: string;
        integrity_ok: boolean;
        reason: string;
        expected_sha256: string;
        actual_sha256: string;
      }>
    ),
  updateThreshold: (id: string, threshold: number) =>
    fetch(`${BASE}/models/${id}/threshold`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ threshold }),
    }).then(parseJson<ModelItem>),
  deleteModel: (id: string) =>
    fetch(`${BASE}/models/${id}`, { method: "DELETE" }).then(parseJson<{ status: string }>),

  listInspections: (limit = 50, reliabilityState?: string) => {
    const q = new URLSearchParams({ limit: String(limit) });
    if (reliabilityState) q.set("reliability_state", reliabilityState);
    return fetch(`${BASE}/inspections?${q.toString()}`).then(parseJson<InspectionItem[]>);
  },
  getInspection: (id: string) =>
    fetch(`${BASE}/inspections/${id}`).then(parseJson<InspectionItem>),
  createInspection: (form: FormData) =>
    fetch(`${BASE}/inspections`, { method: "POST", body: form }).then(parseJson<InspectionItem>),
  saveReview: (id: string, body: { human_decision: string; review_notes: string }) =>
    fetch(`${BASE}/inspections/${id}/review`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(parseJson<InspectionItem>),
  inspectionExportUrl: (id: string, fmt: "csv" | "bundle") =>
    `${BASE}/inspections/${id}/export/${fmt}`,

  listBatches: () => fetch(`${BASE}/batches`).then(parseJson<BatchJobItem[]>),
  getBatch: (id: string) => fetch(`${BASE}/batches/${id}`).then(parseJson<BatchJobItem>),
  createBatch: (form: FormData) =>
    fetch(`${BASE}/batches`, { method: "POST", body: form }).then(parseJson<BatchJobItem>),
  cancelBatch: (id: string) =>
    fetch(`${BASE}/batches/${id}/cancel`, { method: "POST" }).then(parseJson<BatchJobItem>),
  batchExportUrl: (id: string, fmt: "json" | "csv") => `${BASE}/batches/${id}/export/${fmt}`,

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
  getDatasetManifest: (id: string) =>
    fetch(`${BASE}/datasets/${id}/manifest`).then(parseJson<DatasetManifest>),
  deleteDataset: (id: string) =>
    fetch(`${BASE}/datasets/${id}`, { method: "DELETE" }).then(parseJson<{ status: string }>),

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
  runDatasetBenchmark: (body: {
    name: string;
    model_id: string;
    dataset_id: string;
    split: "val" | "test";
    calibration_method?: "youden" | "f1" | null;
  }) =>
    fetch(`${BASE}/benchmarks/run-dataset`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(parseJson<BenchmarkRunItem>),
  deleteBenchmark: (id: string) =>
    fetch(`${BASE}/benchmarks/${id}`, { method: "DELETE" }).then(parseJson<{ status: string }>),
  applyBenchmarkThreshold: (id: string) =>
    fetch(`${BASE}/benchmarks/${id}/apply-threshold`, { method: "POST" }).then(
      parseJson<ModelItem>
    ),

  getHistoryRegister: () =>
    fetch(`${BASE}/history/register`).then(
      parseJson<{
        generated_at?: string;
        git_head?: string;
        records: Array<{
          image_id: string;
          title: string;
          original_filename: string;
          sha256: string;
          resolution: string;
          verification_status: string;
          verification_reason: string;
          false_positive_analysis: string;
          false_negative_analysis: string;
          human_reference: { status: string; defect_description: string };
          original_baseline: {
            model_version: string;
            anomaly_score: number | null;
            threshold: number | null;
            affected_area_pct: number | null;
            region_count: number | null;
            defect_classification: string;
          };
          is_duplicate_of_hist04?: boolean;
          corrected_v2: {
            model_version: string;
            image_defect_probability: number;
            defect_prob_threshold: number;
            primary_category: string;
            affected_area_pct: number;
            region_count: number;
            markup_detected: boolean;
            regions: Array<Record<string, unknown>>;
          };
          v3_remediation?: {
            model_version: string;
            checkpoint_sha256: string;
            image_defect_probability: number;
            affected_area_pct: number;
            markup_detected: boolean;
            status_label?: string;
            composite_check?: {
              is_composite: boolean;
              composite_type: string;
              status_label: string;
              reason: string;
              left_right_correlation: number;
            };
            pin_inspection?: {
              inspector_version: string;
              experimental: boolean;
              defects_found: number;
              findings: Array<Record<string, unknown>>;
            } | null;
            regions: Array<Record<string, unknown>>;
          };
          assets: Record<string, string | null>;
        }>;
      }>
    ),
  historyExportUrl: (imageId?: string) =>
    imageId ? `${BASE}/history/export?image_id=${encodeURIComponent(imageId)}` : `${BASE}/history/export`,
  historyAssetUrl: (imageId: string, kind: string) =>
    `${BASE}/history/assets/${encodeURIComponent(imageId)}/${encodeURIComponent(kind)}`,
};
