"""Pydantic schemas for API requests and responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExtractorInfoOut(BaseModel):
    name: str
    display_name: str
    kind: str  # handcrafted | neural
    available: bool
    feature_dim: int
    device: str
    weights_cached: bool
    notes: str = ""


class ModelCreateDraftIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""
    algorithm: str = Field("padim_lite")
    feature_extractor: str = Field("multiscale_texture_v1")
    image_size: int = Field(256, ge=64, le=512)
    grid_size: int = Field(16, ge=4, le=32)


class ModelOut(BaseModel):
    id: str
    name: str
    description: str
    algorithm: str
    feature_extractor: str
    image_size: int
    status: str
    is_active: bool = False
    artifact_sha256: str = ""
    reference_count: int
    threshold: float
    score_mean: float
    score_std: float
    score_max: float
    score_is_calibrated: bool
    metrics: dict[str, Any] = Field(default_factory=dict)
    config: dict[str, Any] = Field(default_factory=dict)
    error_message: str = ""
    created_at: datetime
    updated_at: datetime


class RegionOut(BaseModel):
    model_config = ConfigDict(extra="allow")

    region_id: int
    x: int
    y: int
    width: int
    height: int
    area_px: int
    relative_area: float
    peak_score: float
    mean_score: float
    region_code: str | None = None
    category_key: str | None = None
    defect_category: str | None = None
    short_label: str | None = None
    evidence_tier: str | None = None
    detection_confidence: float | None = None
    classification_confidence: float | None = None
    affected_area_pct: float | None = None
    severity: str | None = None
    color_hex: str | None = None


class InspectionOut(BaseModel):
    id: str
    model_id: str | None
    original_filename: str
    image_hash: str
    is_duplicate: bool
    content_type: str
    width: int
    height: int
    file_size_bytes: int
    quality_passed: bool
    quality: dict[str, Any]
    status: str
    reliability_state: str = "normal"
    abstained: bool
    abstention_reason: str
    review_required: bool
    human_decision: str = ""
    review_notes: str = ""
    anomaly_detected: bool | None
    anomaly_score: float | None
    threshold_used: float | None
    score_is_calibrated: bool
    inference_ms: float | None
    region_count: int
    anomalous_area_ratio: float
    regions: list[RegionOut] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)
    novelty_status: str = "unavailable"
    novelty_score: float | None = None
    novelty_threshold: float | None = None
    novelty_calibration_id: str = ""
    novelty_calibration_scope: dict[str, Any] = Field(default_factory=dict)
    novelty_experimental: bool = True
    novelty_warning_reason: str = ""
    primary_novelty_disagreement: bool = False
    human_review_recommended: bool = False
    artifacts: dict[str, str | None] = Field(default_factory=dict)
    created_at: datetime


class InspectionReviewIn(BaseModel):
    human_decision: str = Field(
        ..., pattern="^(|approved_normal|confirmed_anomaly|needs_reimage)$"
    )
    review_notes: str = Field("", max_length=2000)


class ThresholdUpdateIn(BaseModel):
    threshold: float = Field(..., gt=0.0, description="New uncalibrated decision threshold.")


class DatasetRegisterIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    version: str = Field("1.0.0", max_length=32)
    license_name: str = Field("custom", max_length=80)
    rel_path: str = Field(..., description="Relative path inside AEGIS data/datasets directory.")


class DatasetOut(BaseModel):
    id: str
    name: str
    version: str
    license_name: str
    root_rel_path: str
    manifest_rel_path: str
    total_items: int
    duplicate_count: int
    leakage_hash_count: int
    created_at: datetime


class BenchmarkEvaluateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    model_id: str | None = None
    dataset_id: str | None = None
    labels: list[int] = Field(..., min_length=1)
    scores: list[float] = Field(..., min_length=1)
    threshold: float | None = None
    calibration_method: str | None = Field(
        None, description="Optional: 'youden' or 'f1' (validation only)."
    )
    latencies_ms: list[float] | None = None


class BenchmarkRunDatasetIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    model_id: str
    dataset_id: str
    split: str = Field("test", pattern="^(val|test)$")
    calibration_method: str | None = Field(None, pattern="^(youden|f1)$")


class BenchmarkRunOut(BaseModel):
    id: str
    name: str
    model_id: str | None
    dataset_id: str | None
    threshold_used: float
    calibration_method: str
    auroc: float | None
    average_precision: float | None
    precision: float
    recall: float
    f1: float
    fpr: float
    fnr: float
    sample_count: int
    mean_latency_ms: float | None
    metrics: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class BatchItemOut(BaseModel):
    id: str
    batch_id: str
    filename: str
    inspection_id: str | None
    status: str
    reliability_state: str
    anomaly_detected: bool | None
    anomaly_score: float | None
    error_message: str
    created_at: datetime


class BatchJobOut(BaseModel):
    id: str
    name: str
    model_id: str | None
    status: str
    total_items: int
    processed_items: int
    succeeded_items: int
    failed_items: int
    anomaly_count: int
    cancel_requested: bool
    error_message: str
    items: list[BatchItemOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
