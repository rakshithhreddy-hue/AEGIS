"""Pydantic schemas for API requests and responses."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ModelOut(BaseModel):
    id: str
    name: str
    description: str
    algorithm: str
    feature_extractor: str
    image_size: int
    status: str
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
    region_id: int
    x: int
    y: int
    width: int
    height: int
    area_px: int
    relative_area: float
    peak_score: float
    mean_score: float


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
    abstained: bool
    abstention_reason: str
    review_required: bool
    anomaly_detected: bool | None
    anomaly_score: float | None
    threshold_used: float | None
    score_is_calibrated: bool
    inference_ms: float | None
    region_count: int
    anomalous_area_ratio: float
    regions: list[RegionOut] = Field(default_factory=list)
    provenance: dict[str, Any] = Field(default_factory=dict)
    artifacts: dict[str, str | None] = Field(default_factory=dict)
    created_at: datetime


class ThresholdUpdateIn(BaseModel):
    threshold: float = Field(..., gt=0.0, description="New uncalibrated decision threshold.")
