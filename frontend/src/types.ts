export interface ExtractorInfo {
  name: string;
  display_name: string;
  kind: "handcrafted" | "neural";
  available: boolean;
  feature_dim: number;
  device: string;
  weights_cached: boolean;
  notes: string;
}

export interface ModelItem {
  id: string;
  name: string;
  description: string;
  algorithm: string;
  feature_extractor: string;
  image_size: number;
  status: string;
  is_active: boolean;
  artifact_sha256: string;
  reference_count: number;
  threshold: number;
  score_mean: number;
  score_std: number;
  score_max: number;
  score_is_calibrated: boolean;
  metrics: Record<string, unknown>;
  config: Record<string, unknown>;
  error_message: string;
  created_at: string;
  updated_at: string;
}

export interface RegionItem {
  region_id: number;
  x: number;
  y: number;
  width: number;
  height: number;
  area_px: number;
  relative_area: number;
  peak_score: number;
  mean_score: number;
}

export interface QualityInfo {
  passed: boolean;
  metrics: Record<string, number>;
  warnings: string[];
  rejection_reasons: string[];
  recommendations: string[];
}

export type ReliabilityState =
  | "normal"
  | "anomalous"
  | "uncertain"
  | "unusable_image"
  | "processing_failed";

export interface InspectionItem {
  id: string;
  model_id: string | null;
  original_filename: string;
  image_hash: string;
  is_duplicate: boolean;
  content_type: string;
  width: number;
  height: number;
  file_size_bytes: number;
  quality_passed: boolean;
  quality: QualityInfo;
  status: "completed" | "abstained" | "quality_only" | "error";
  reliability_state: ReliabilityState;
  abstained: boolean;
  abstention_reason: string;
  review_required: boolean;
  human_decision: string;
  review_notes: string;
  anomaly_detected: boolean | null;
  anomaly_score: number | null;
  threshold_used: number | null;
  score_is_calibrated: boolean;
  inference_ms: number | null;
  region_count: number;
  anomalous_area_ratio: number;
  regions: RegionItem[];
  provenance: Record<string, unknown>;
  novelty_status?: "unavailable" | "normal_range" | "warning" | "error";
  novelty_score?: number | null;
  novelty_threshold?: number | null;
  novelty_calibration_id?: string;
  novelty_calibration_scope?: Record<string, unknown>;
  novelty_experimental?: boolean;
  novelty_warning_reason?: string;
  primary_novelty_disagreement?: boolean;
  human_review_recommended?: boolean;
  artifacts: {
    original: string | null;
    marked?: string | null;
    heatmap: string | null;
    overlay: string | null;
    mask: string | null;
    report: string | null;
  };
  created_at: string;
}

export interface HardwareInfo {
  os: string;
  python: string;
  cpu_count_physical: number;
  cpu_count_logical: number;
  ram_total_gb: number;
  ram_available_gb: number;
  ram_percent_used: number;
  disk_free_gb: number;
  disk_total_gb: number;
  gpu: {
    available: boolean;
    device: string;
    name: string | null;
    vram_mb: number | null;
  };
  recommended_device: string;
  low_memory_mode: boolean;
  aegis_root: string;
  cache?: {
    loaded_model_id?: string | null;
    loaded_backbone?: string | null;
    device?: string;
  };
}

export interface DatasetItem {
  id: string;
  name: string;
  version: string;
  license_name: string;
  root_rel_path: string;
  manifest_rel_path: string;
  total_items: number;
  duplicate_count: number;
  leakage_hash_count: number;
  created_at: string;
}

export interface DatasetManifest {
  name: string;
  version: string;
  license_name: string;
  total_items: number;
  duplicate_count: number;
  leakage_hash_count: number;
  items: Array<{
    rel_path: string;
    split: string;
    label: string;
    sha256: string;
    file_size_bytes: number;
  }>;
  duplicates: Array<[string, string]>;
  split_leakage: string[];
}

export interface BenchmarkRunItem {
  id: string;
  name: string;
  model_id: string | null;
  dataset_id: string | null;
  threshold_used: number;
  calibration_method: string;
  auroc: number | null;
  average_precision: number | null;
  precision: number;
  recall: number;
  f1: number;
  fpr: number;
  fnr: number;
  sample_count: number;
  mean_latency_ms: number | null;
  metrics: Record<string, unknown>;
  created_at: string;
}

export interface BatchItem {
  id: string;
  batch_id: string;
  filename: string;
  inspection_id: string | null;
  status: string;
  reliability_state: string;
  anomaly_detected: boolean | null;
  anomaly_score: number | null;
  error_message: string;
  created_at: string;
}

export interface BatchJobItem {
  id: string;
  name: string;
  model_id: string | null;
  status: string;
  total_items: number;
  processed_items: number;
  succeeded_items: number;
  failed_items: number;
  anomaly_count: number;
  cancel_requested: boolean;
  error_message: string;
  items: BatchItem[];
  created_at: string;
  updated_at: string;
}
