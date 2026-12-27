"""SQLAlchemy ORM models for AEGIS persistence."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class ReferenceModelRecord(Base):
    """Represents a trained/fitted normal-reference anomaly detection model."""

    __tablename__ = "reference_models"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    algorithm: Mapped[str] = mapped_column(String(40), nullable=False)  # padim_lite | patchcore_lite
    feature_extractor: Mapped[str] = mapped_column(String(40), nullable=False)
    image_size: Mapped[int] = mapped_column(Integer, default=256)
    status: Mapped[str] = mapped_column(String(24), default="untrained")  # untrained | ready | failed
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    artifact_path: Mapped[str] = mapped_column(Text, default="")
    artifact_sha256: Mapped[str] = mapped_column(String(64), default="")
    reference_count: Mapped[int] = mapped_column(Integer, default=0)
    threshold: Mapped[float] = mapped_column(Float, default=0.0)
    score_mean: Mapped[float] = mapped_column(Float, default=0.0)
    score_std: Mapped[float] = mapped_column(Float, default=0.0)
    score_max: Mapped[float] = mapped_column(Float, default=0.0)
    score_is_calibrated: Mapped[bool] = mapped_column(Boolean, default=False)
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class InspectionRecord(Base):
    """Stores a static-image inspection, quality report, anomaly score, and evidence paths."""

    __tablename__ = "inspections"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    model_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("reference_models.id", ondelete="SET NULL"), nullable=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    image_hash: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    # Quality gating
    quality_passed: Mapped[bool] = mapped_column(Boolean, default=True)
    quality_json: Mapped[str] = mapped_column(Text, default="{}")

    # Anomaly detection output & reliability
    status: Mapped[str] = mapped_column(
        String(32), default="completed"
    )  # completed | abstained | quality_only | error
    reliability_state: Mapped[str] = mapped_column(
        String(32), default="normal"
    )  # normal | anomalous | uncertain | unusable_image | processing_failed
    abstained: Mapped[bool] = mapped_column(Boolean, default=False)
    abstention_reason: Mapped[str] = mapped_column(Text, default="")
    review_required: Mapped[bool] = mapped_column(Boolean, default=False)
    human_decision: Mapped[str] = mapped_column(
        String(32), default=""
    )  # "" | approved_normal | confirmed_anomaly | needs_reimage
    review_notes: Mapped[str] = mapped_column(Text, default="")
    anomaly_detected: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_used: Mapped[float | None] = mapped_column(Float, nullable=True)
    score_is_calibrated: Mapped[bool] = mapped_column(Boolean, default=False)
    inference_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    region_count: Mapped[int] = mapped_column(Integer, default=0)
    anomalous_area_ratio: Mapped[float] = mapped_column(Float, default=0.0)
    regions_json: Mapped[str] = mapped_column(Text, default="[]")
    provenance_json: Mapped[str] = mapped_column(Text, default="{}")

    # Optional complementary experimental novelty warning (never overrides primary decision)
    novelty_status: Mapped[str] = mapped_column(String(24), default="unavailable")
    novelty_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    novelty_threshold: Mapped[float | None] = mapped_column(Float, nullable=True)
    novelty_calibration_id: Mapped[str] = mapped_column(String(64), default="")
    novelty_experimental: Mapped[bool] = mapped_column(Boolean, default=True)
    novelty_warning_reason: Mapped[str] = mapped_column(Text, default="")
    primary_novelty_disagreement: Mapped[bool] = mapped_column(Boolean, default=False)
    human_review_recommended: Mapped[bool] = mapped_column(Boolean, default=False)

    # Derived visual artifacts (relative paths under data/)
    original_rel_path: Mapped[str] = mapped_column(Text, default="")
    heatmap_rel_path: Mapped[str] = mapped_column(Text, default="")
    overlay_rel_path: Mapped[str] = mapped_column(Text, default="")
    mask_rel_path: Mapped[str] = mapped_column(Text, default="")
    report_rel_path: Mapped[str] = mapped_column(Text, default="")

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class DatasetRecord(Base):
    """Registered dataset with SHA-256 manifest, duplicate count, and leakage status."""

    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(32), default="1.0.0")
    license_name: Mapped[str] = mapped_column(String(80), default="custom")
    root_rel_path: Mapped[str] = mapped_column(Text, nullable=False)
    manifest_rel_path: Mapped[str] = mapped_column(Text, default="")
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    leakage_hash_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class BenchmarkRunRecord(Base):
    """Persisted model evaluation / benchmark run on labeled scores."""

    __tablename__ = "benchmark_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    model_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("reference_models.id", ondelete="SET NULL"), nullable=True
    )
    dataset_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("datasets.id", ondelete="SET NULL"), nullable=True
    )
    threshold_used: Mapped[float] = mapped_column(Float, nullable=False)
    calibration_method: Mapped[str] = mapped_column(String(32), default="none")
    auroc: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_precision: Mapped[float | None] = mapped_column(Float, nullable=True)
    precision: Mapped[float] = mapped_column(Float, default=0.0)
    recall: Mapped[float] = mapped_column(Float, default=0.0)
    f1: Mapped[float] = mapped_column(Float, default=0.0)
    fpr: Mapped[float] = mapped_column(Float, default=0.0)
    fnr: Mapped[float] = mapped_column(Float, default=0.0)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)
    mean_latency_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    metrics_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class BatchJobRecord(Base):
    """Persisted bounded local batch inspection job."""

    __tablename__ = "batch_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(120), default="Batch Inspection")
    model_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("reference_models.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), default="pending"
    )  # pending | running | completed | completed_with_errors | cancelled | interrupted | failed
    total_items: Mapped[int] = mapped_column(Integer, default=0)
    processed_items: Mapped[int] = mapped_column(Integer, default=0)
    succeeded_items: Mapped[int] = mapped_column(Integer, default=0)
    failed_items: Mapped[int] = mapped_column(Integer, default=0)
    anomaly_count: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class BatchItemRecord(Base):
    """Per-image outcome inside a batch inspection job."""

    __tablename__ = "batch_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    batch_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("batch_jobs.id", ondelete="CASCADE"), index=True, nullable=False
    )
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    inspection_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("inspections.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="pending")  # pending | succeeded | failed | cancelled
    reliability_state: Mapped[str] = mapped_column(String(32), default="")
    anomaly_detected: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    anomaly_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class RecommendationRun(Base):
    """Persistent adaptive feature-extractor recommendation run."""

    __tablename__ = "recommendation_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    dataset_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    dataset_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    policy: Mapped[str] = mapped_column(String(64), default="balanced")
    candidates_json: Mapped[str] = mapped_column(Text, default="[]")
    config_json: Mapped[str] = mapped_column(Text, default="{}")
    config_fingerprint: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(
        String(32), default="queued"
    )  # queued | running | completed | failed | cancelled | interrupted
    current_candidate: Mapped[str] = mapped_column(String(64), default="")
    completed_candidates: Mapped[int] = mapped_column(Integer, default=0)
    total_candidates: Mapped[int] = mapped_column(Integer, default=0)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    recommendation_status: Mapped[str] = mapped_column(String(64), default="")
    recommended_extractor: Mapped[str | None] = mapped_column(String(64), nullable=True)
    result_json: Mapped[str] = mapped_column(Text, default="{}")
    review_state: Mapped[str] = mapped_column(
        String(32), default="pending"
    )  # pending | approved | rejected
    review_notes: Mapped[str] = mapped_column(Text, default="")
    draft_model_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditEventRecord(Base):
    """Persistent tamper-evident hash-linked audit event."""

    __tablename__ = "audit_events"

    event_id: Mapped[str] = mapped_column(String(32), primary_key=True, default=_uuid)
    seq: Mapped[int] = mapped_column(Integer, unique=True, index=True, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    timestamp_utc: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    actor: Mapped[str] = mapped_column(String(64), nullable=False)
    record_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    details_json: Mapped[str] = mapped_column(Text, default="{}")
