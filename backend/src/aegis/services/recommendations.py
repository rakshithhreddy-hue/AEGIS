"""Persistent recommendation service and bounded background execution for AEGIS."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root
from aegis.db.models import RecommendationRun, ReferenceModelRecord
from aegis.db.session import get_session_factory
from aegis.engines.compatibility import check_model_dataset_compatibility
from aegis.engines.features import list_extractors
from aegis.engines.model_selection import (
    DEFAULT_CANDIDATES,
    POLICY_PRESETS,
    SUPPORTED_POLICIES,
    CandidateConfig,
    compute_config_fingerprint,
    compute_dataset_fingerprint,
    select_best_extractor,
)
from aegis.services.audit import record_audit_event

_RECOMMENDATION_SEMAPHORE = threading.Semaphore(1)


def _resolve_dataset_dir(settings: Settings, dataset_id: str) -> Path:
    safe_name = dataset_id.strip()
    if not safe_name or "/" in safe_name or "\\" in safe_name or ".." in safe_name:
        raise ValueError(f"Invalid dataset_id: {dataset_id!r}")
    datasets_root = settings.data_dir / "datasets"
    ds_dir = ensure_within_root(datasets_root / safe_name, root=datasets_root)
    if not ds_dir.is_dir():
        raise FileNotFoundError(f"Dataset not found: {safe_name}")
    return ds_dir


def _current_fingerprints(
    ds_dir: Path,
    candidates: list[str],
    policy_name: str,
    seed: int,
    image_size: int,
    grid_size: int,
    max_memory_patches: int,
) -> tuple[str, str]:
    train_paths = sorted((ds_dir / "train" / "normal").glob("*.*"))
    val_paths = sorted((ds_dir / "val" / "normal").glob("*.*")) + sorted(
        (ds_dir / "val" / "anomaly").glob("*.*")
    )
    ds_fp = compute_dataset_fingerprint(train_paths, val_paths)
    cand_cfgs = [
        CandidateConfig(
            extractor=c,
            image_size=image_size,
            grid_size=grid_size,
            max_memory_patches=max_memory_patches,
        )
        for c in candidates
    ]
    cfg_fp = compute_config_fingerprint(cand_cfgs, POLICY_PRESETS[policy_name], seed)
    return ds_fp, cfg_fp


def create_recommendation_run(
    db: Session,
    settings: Settings,
    *,
    dataset_id: str,
    policy: str = "balanced",
    candidates: list[str] | None = None,
    seed: int = 42,
    image_size: int = 512,
    grid_size: int = 32,
    max_memory_patches: int = 4096,
) -> RecommendationRun:
    if policy not in SUPPORTED_POLICIES:
        raise ValueError(f"Unsupported policy {policy!r}; choose from {SUPPORTED_POLICIES}")

    ds_dir = _resolve_dataset_dir(settings, dataset_id)
    avail = {e["name"] for e in list_extractors()}
    cand_list = list(candidates) if candidates else [c.extractor for c in DEFAULT_CANDIDATES]
    for c in cand_list:
        if c not in avail:
            raise ValueError(f"Unknown or unallowlisted extractor: {c!r}")

    ds_fp, cfg_fp = _current_fingerprints(
        ds_dir, cand_list, policy, seed, image_size, grid_size, max_memory_patches
    )

    # Prevent duplicate active submission for same dataset + config
    existing_active = (
        db.query(RecommendationRun)
        .filter(
            RecommendationRun.dataset_id == dataset_id,
            RecommendationRun.config_fingerprint == cfg_fp,
            RecommendationRun.status.in_(["queued", "running"]),
        )
        .first()
    )
    if existing_active is not None:
        raise RuntimeError(
            f"An active recommendation run ({existing_active.id}) is already queued/running for this configuration."
        )

    rec = RecommendationRun(
        dataset_id=dataset_id,
        dataset_fingerprint=ds_fp,
        policy=policy,
        candidates_json=json.dumps(cand_list),
        config_json=json.dumps(
            {
                "seed": seed,
                "image_size": image_size,
                "grid_size": grid_size,
                "max_memory_patches": max_memory_patches,
            }
        ),
        config_fingerprint=cfg_fp,
        status="queued",
        total_candidates=len(cand_list),
        completed_candidates=0,
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return rec


def execute_recommendation_run(run_id: str, settings: Settings) -> None:
    """Execute a queued recommendation run sequentially in a background thread."""
    factory = get_session_factory()
    with _RECOMMENDATION_SEMAPHORE:
        db = factory()
        try:
            rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
            if rec is None or rec.status == "cancelled" or rec.cancel_requested:
                if rec is not None and rec.status != "cancelled":
                    rec.status = "cancelled"
                    db.commit()
                return

            rec.status = "running"
            rec.current_candidate = "initializing"
            db.commit()

            ds_dir = _resolve_dataset_dir(settings, rec.dataset_id)
            cand_names: list[str] = json.loads(rec.candidates_json or "[]")
            cfg = json.loads(rec.config_json or "{}")
            cand_cfgs = [
                CandidateConfig(
                    extractor=name,
                    image_size=int(cfg.get("image_size", 512)),
                    grid_size=int(cfg.get("grid_size", 32)),
                    max_memory_patches=int(cfg.get("max_memory_patches", 4096)),
                )
                for name in cand_names
            ]

            rec.current_candidate = cand_names[0] if cand_names else ""
            db.commit()

            result = select_best_extractor(
                ds_dir,
                candidates=cand_cfgs,
                policy_name=rec.policy,
                seed=int(cfg.get("seed", 42)),
                split="val",
            )

            db.refresh(rec)
            if rec.cancel_requested:
                rec.status = "cancelled"
                rec.current_candidate = ""
                rec.completed_at = datetime.now(UTC)
                db.commit()
                return

            rec.status = "completed"
            rec.current_candidate = ""
            rec.completed_candidates = len(result.candidates)
            rec.recommendation_status = result.status
            rec.recommended_extractor = result.recommended_extractor
            rec.result_json = json.dumps(result.to_dict())
            rec.completed_at = datetime.now(UTC)
            db.commit()
        except Exception as exc:  # noqa: BLE001
            rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
            if rec is not None:
                rec.status = "failed"
                rec.current_candidate = ""
                rec.error_message = f"{type(exc).__name__}: {str(exc)[:300]}"
                rec.completed_at = datetime.now(UTC)
                db.commit()
        finally:
            db.close()


def start_recommendation_background(run_id: str, settings: Settings) -> None:
    t = threading.Thread(target=execute_recommendation_run, args=(run_id, settings), daemon=True)
    t.start()


def mark_interrupted_recommendation_runs(db: Session) -> int:
    rows = (
        db.query(RecommendationRun)
        .filter(RecommendationRun.status.in_(["queued", "running"]))
        .all()
    )
    for r in rows:
        r.status = "interrupted"
        r.error_message = "Interrupted by server restart before completion."
    if rows:
        db.commit()
    return len(rows)


def is_recommendation_stale(rec: RecommendationRun, settings: Settings) -> bool:
    try:
        ds_dir = _resolve_dataset_dir(settings, rec.dataset_id)
        cands = json.loads(rec.candidates_json or "[]")
        cfg = json.loads(rec.config_json or "{}")
        ds_fp, cfg_fp = _current_fingerprints(
            ds_dir,
            cands,
            rec.policy,
            int(cfg.get("seed", 42)),
            int(cfg.get("image_size", 512)),
            int(cfg.get("grid_size", 32)),
            int(cfg.get("max_memory_patches", 4096)),
        )
        return rec.dataset_fingerprint != ds_fp or rec.config_fingerprint != cfg_fp
    except (FileNotFoundError, ValueError):
        return True


def cancel_recommendation_run(db: Session, run_id: str) -> RecommendationRun:
    rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
    if rec is None:
        raise FileNotFoundError("Recommendation run not found.")
    if rec.status in ("completed", "failed", "cancelled"):
        raise RuntimeError(f"Cannot cancel recommendation in state {rec.status!r}.")
    rec.cancel_requested = True
    if rec.status == "queued":
        rec.status = "cancelled"
        rec.completed_at = datetime.now(UTC)
    db.commit()
    db.refresh(rec)
    return rec


def approve_recommendation_run(
    db: Session, settings: Settings, run_id: str, notes: str = ""
) -> RecommendationRun:
    rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
    if rec is None:
        raise FileNotFoundError("Recommendation run not found.")
    if rec.status != "completed":
        raise RuntimeError(f"Cannot approve recommendation in state {rec.status!r}.")
    if rec.recommendation_status != "recommended" or not rec.recommended_extractor:
        raise RuntimeError("Cannot approve: no candidate was recommended.")
    if rec.review_state != "pending":
        raise RuntimeError(f"Recommendation already reviewed ({rec.review_state!r}).")
    if is_recommendation_stale(rec, settings):
        raise RuntimeError("Cannot approve stale recommendation; dataset or configuration changed.")

    cfg = json.loads(rec.config_json or "{}")
    draft_cfg = {
        "source_recommendation_id": rec.id,
        "dataset_id": rec.dataset_id,
        "category": rec.dataset_id,
        "dataset_fingerprint": rec.dataset_fingerprint,
        "feature_extractor": rec.recommended_extractor,
        "qualification_status": "RECOMMENDED_CANDIDATE",
        "score_is_calibrated": False,
        "policy": rec.policy,
        "grid_size": int(cfg.get("grid_size", 32)),
        "max_memory_patches": int(cfg.get("max_memory_patches", 4096)),
    }
    compat = check_model_dataset_compatibility(
        draft_cfg,
        target_category=rec.dataset_id,
        target_dataset_fingerprint=rec.dataset_fingerprint,
    )
    if not compat["compatible"]:
        raise RuntimeError(f"Compatibility check failed: {compat['reason']}")
    draft = ReferenceModelRecord(
        name=f"{rec.dataset_id}_{rec.recommended_extractor}_draft",
        algorithm="patchcore_lite",
        feature_extractor=rec.recommended_extractor,
        image_size=int(cfg.get("image_size", 512)),
        status="draft",
        is_active=False,
        config_json=json.dumps(draft_cfg),
    )
    db.add(draft)
    db.flush()
    rec.review_state = "approved"
    rec.review_notes = notes
    rec.draft_model_id = draft.id
    record_audit_event(
        db,
        event_type="recommendation_approved",
        record_id=rec.id,
        outcome="approved",
        details={
            "dataset_id": rec.dataset_id,
            "recommended_extractor": rec.recommended_extractor,
            "draft_model_id": draft.id,
        },
    )
    db.commit()
    db.refresh(rec)
    return rec


def reject_recommendation_run(
    db: Session, run_id: str, notes: str = ""
) -> RecommendationRun:
    rec = db.query(RecommendationRun).filter(RecommendationRun.id == run_id).first()
    if rec is None:
        raise FileNotFoundError("Recommendation run not found.")
    if rec.review_state != "pending":
        raise RuntimeError(f"Recommendation already reviewed ({rec.review_state!r}).")
    rec.review_state = "rejected"
    rec.review_notes = notes
    record_audit_event(
        db,
        event_type="recommendation_rejected",
        record_id=rec.id,
        outcome="rejected",
        details={"dataset_id": rec.dataset_id},
    )
    db.commit()
    db.refresh(rec)
    return rec


def serialize_recommendation_run(rec: RecommendationRun, settings: Settings) -> dict[str, Any]:
    return {
        "id": rec.id,
        "dataset_id": rec.dataset_id,
        "dataset_fingerprint": rec.dataset_fingerprint,
        "policy": rec.policy,
        "candidates": json.loads(rec.candidates_json or "[]"),
        "config": json.loads(rec.config_json or "{}"),
        "config_fingerprint": rec.config_fingerprint,
        "status": rec.status,
        "current_candidate": rec.current_candidate,
        "completed_candidates": rec.completed_candidates,
        "total_candidates": rec.total_candidates,
        "cancel_requested": rec.cancel_requested,
        "recommendation_status": rec.recommendation_status,
        "recommended_extractor": rec.recommended_extractor,
        "result": json.loads(rec.result_json or "{}"),
        "review_state": rec.review_state,
        "review_notes": rec.review_notes,
        "draft_model_id": rec.draft_model_id,
        "is_stale": is_recommendation_stale(rec, settings),
        "error_message": rec.error_message,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
        "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
    }
