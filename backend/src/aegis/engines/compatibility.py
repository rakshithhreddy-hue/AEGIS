"""Category-aware model/dataset compatibility and qualification contract."""

from __future__ import annotations

from typing import Any

QUALIFICATION_STATUSES = (
    "RECOMMENDED_CANDIDATE",
    "VALIDATION_QUALIFIED",
    "INSUFFICIENT_PERFORMANCE",
    "INSUFFICIENT_EVIDENCE",
    "CATEGORY_INCOMPATIBLE",
    "RESOURCE_EXCLUDED",
    "LEGACY_UNVERIFIED",
)


def _norm(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().lower()
    return cleaned if cleaned else None


def extract_model_category_info(config: dict[str, Any] | None) -> dict[str, Any]:
    """Extract backward-compatible category and provenance metadata from model config_json."""
    cfg = config if isinstance(config, dict) else {}
    category = _norm(cfg.get("category") or cfg.get("dataset_id"))
    dataset_fp = _norm(cfg.get("dataset_fingerprint"))
    qual = _norm(cfg.get("qualification_status"))
    return {
        "category": category,
        "dataset_fingerprint": dataset_fp,
        "qualification_status": qual.upper() if qual else None,
        "feature_extractor": cfg.get("feature_extractor"),
        "grid_size": cfg.get("grid_size"),
        "image_size": cfg.get("image_size"),
        "pixel_smooth_sigma": cfg.get("pixel_smooth_sigma"),
        "calibration_method": cfg.get("calibration_method"),
        "score_is_calibrated": bool(cfg.get("score_is_calibrated", False)),
    }


def check_model_dataset_compatibility(
    model_config: dict[str, Any] | None,
    target_category: str | None,
    target_dataset_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Verify whether a model's recorded category and provenance match a target dataset.

    Never silently falls back across incompatible industrial categories or stale fingerprints.
    """
    info = extract_model_category_info(model_config)
    m_cat = info["category"]
    t_cat = _norm(target_category)
    t_fp = _norm(target_dataset_fingerprint)
    qual = info["qualification_status"]

    if m_cat is None:
        return {
            "compatible": False,
            "status": "LEGACY_UNVERIFIED",
            "review_required": True,
            "reason": "Model record lacks category/dataset provenance metadata.",
            "model_category": None,
            "target_category": t_cat,
        }

    if t_cat is not None and m_cat != t_cat:
        return {
            "compatible": False,
            "status": "CATEGORY_INCOMPATIBLE",
            "review_required": True,
            "reason": (
                f"Model is associated with category '{m_cat}' "
                f"and cannot be silently reused for '{t_cat}'."
            ),
            "model_category": m_cat,
            "target_category": t_cat,
        }

    if qual in ("INSUFFICIENT_PERFORMANCE", "INSUFFICIENT_EVIDENCE", "RESOURCE_EXCLUDED"):
        return {
            "compatible": False,
            "status": qual,
            "review_required": True,
            "reason": f"Model qualification status is '{qual}'; explicit review required.",
            "model_category": m_cat,
            "target_category": t_cat,
        }

    if (
        t_fp is not None
        and info["dataset_fingerprint"] is not None
        and info["dataset_fingerprint"] != t_fp
    ):
        return {
            "compatible": False,
            "status": "LEGACY_UNVERIFIED",
            "review_required": True,
            "reason": (
                "Model dataset fingerprint does not match target dataset fingerprint "
                "(stale provenance)."
            ),
            "model_category": m_cat,
            "target_category": t_cat,
        }

    effective_status = qual if qual in QUALIFICATION_STATUSES else "VALIDATION_QUALIFIED"
    return {
        "compatible": True,
        "status": effective_status,
        "review_required": False,
        "reason": f"Model matches category '{m_cat}' with status '{effective_status}'.",
        "model_category": m_cat,
        "target_category": t_cat,
    }
