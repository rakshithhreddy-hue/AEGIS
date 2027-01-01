"""Industrial inspection reliability, OOD gating, markup detection, and honest justification.

Provides:
1. Valid-content domain-shift / OOD detection (prevents silent cross-SKU or macro-view
   false alarms from being reported as verified defects).
2. Synthetic annotation / markup contamination detection (e.g., hand-drawn arrows,
   circles, or text overlays that bias feature extraction).
3. Objective per-region visual cue extraction & honest defect-type reporting
   (never fabricates a confirmed defect class without a validated supervised classifier).
4. Three-state operational verdict: PASS | FAIL | REVIEW_REQUIRED.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import cv2
import numpy as np

from aegis.engines.preprocessing import TransformMeta
from aegis.engines.spatial import AnomalyRegion, SpatialResult


@dataclass(frozen=True)
class DomainShiftAssessment:
    ood_detected: bool
    ood_reason: str
    valid_patch_median: float
    valid_patch_p90: float
    valid_patch_frac_above_thr: float
    median_to_threshold_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class MarkupAssessment:
    markup_detected: bool
    markup_area_ratio: float
    markup_region_count: int
    markup_regions: list[dict[str, int]] = field(default_factory=list)
    markup_warning: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CompositeImageAssessment:
    is_composite: bool
    composite_type: str
    status_label: str
    reason: str
    left_right_correlation: float
    top_bottom_correlation: float
    uniform_mid_vertical_cols: int
    uniform_mid_horizontal_rows: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def detect_composite_collage(rgb_array: np.ndarray) -> CompositeImageAssessment:
    """Detect side-by-side comparison collages, multi-panel splits, and annotated dual-board screenshots."""
    h, w = rgb_array.shape[:2]
    gray = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2GRAY).astype(np.float32)

    # Real digital collage gutters are nearly flat solid lines (std < 9.0);
    # smooth blurred PCB regions have soft gradients (std ~15-26).
    x0, x1 = int(w * 0.40), int(w * 0.60)
    col_std = np.std(gray[:, x0:x1], axis=0) if x1 > x0 else np.array([999.0])
    uniform_v_cols = int(np.sum(col_std < 26.0))
    solid_v_cols = int(np.sum(col_std < 9.0))

    y0, y1 = int(h * 0.40), int(h * 0.60)
    row_std = np.std(gray[y0:y1, :], axis=1) if y1 > y0 else np.array([999.0])
    uniform_h_rows = int(np.sum(row_std < 26.0))
    solid_h_rows = int(np.sum(row_std < 9.0))

    half_w = max(1, w // 2)
    left = cv2.resize(gray[:, :half_w], (160, 160), interpolation=cv2.INTER_AREA).ravel()
    right = cv2.resize(gray[:, w - half_w :], (160, 160), interpolation=cv2.INTER_AREA).ravel()
    lr_corr = float(np.corrcoef(left, right)[0, 1]) if (np.std(left) > 1e-3 and np.std(right) > 1e-3) else 0.0

    half_h = max(1, h // 2)
    top = cv2.resize(gray[:half_h, :], (160, 160), interpolation=cv2.INTER_AREA).ravel()
    bot = cv2.resize(gray[h - half_h :, :], (160, 160), interpolation=cv2.INTER_AREA).ravel()
    tb_corr = float(np.corrcoef(top, bot)[0, 1]) if (np.std(top) > 1e-3 and np.std(bot) > 1e-3) else 0.0

    min_div_v = max(8, int(w * 0.015))
    min_div_h = max(8, int(h * 0.015))

    def _seam_corr_drop(arr: np.ndarray, frac: float, tol: float = 0.05) -> float:
        cols = arr.shape[1]
        a, b = max(3, int(cols * (frac - tol))), min(cols - 3, int(cols * (frac + tol)))
        best = 0.0
        for idx in range(a, b):
            c0, c1, c2, c3 = arr[:, idx - 2], arr[:, idx - 1], arr[:, idx], arr[:, idx + 1]
            if np.std(c0) <= 1.0 or np.std(c1) <= 1.0 or np.std(c2) <= 1.0 or np.std(c3) <= 1.0:
                continue
            c_cross = float(np.corrcoef(c1, c2)[0, 1])
            c_left = float(np.corrcoef(c0, c1)[0, 1])
            c_right = float(np.corrcoef(c2, c3)[0, 1])
            drop = 0.5 * (c_left + c_right) - c_cross
            best = max(best, drop)
        return best

    cd_vx = _seam_corr_drop(gray, 0.50)
    cd_hy = _seam_corr_drop(gray.T, 0.50)
    cd_hy_13 = _seam_corr_drop(gray.T, 0.33)
    cd_hy_23 = _seam_corr_drop(gray.T, 0.67)

    # Row-band structural similarity (3-row contact sheet)
    h3 = max(1, h // 3)
    row_bands = [
        cv2.resize(gray[:h3, :], (128, 48), interpolation=cv2.INTER_AREA).ravel(),
        cv2.resize(gray[h3 : 2 * h3, :], (128, 48), interpolation=cv2.INTER_AREA).ravel(),
        cv2.resize(gray[h - h3 :, :], (128, 48), interpolation=cv2.INTER_AREA).ravel(),
    ]
    rc3_vals = [
        float(np.corrcoef(row_bands[i], row_bands[j])[0, 1])
        for i in range(3)
        for j in range(i + 1, 3)
        if np.std(row_bands[i]) > 2.0 and np.std(row_bands[j]) > 2.0
    ]
    mean_rc3 = float(np.mean(rc3_vals)) if rc3_vals else 0.0

    # RGB left-right correlation (handles subtle green-on-green solder contact sheets)
    left_rgb = cv2.resize(rgb_array[:, :half_w], (120, 120), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    right_rgb = cv2.resize(rgb_array[:, w - half_w :], (120, 120), interpolation=cv2.INTER_AREA).astype(np.float32).ravel()
    lr_rgb_corr = (
        float(np.corrcoef(left_rgb, right_rgb)[0, 1])
        if (np.std(left_rgb) > 2.0 and np.std(right_rgb) > 2.0)
        else 0.0
    )

    is_comp = False
    ctype = "single_board_candidate"
    reason = ""
    if (lr_corr >= 0.70 and uniform_v_cols >= min_div_v) or lr_corr >= 0.85:
        is_comp = True
        ctype = "side_by_side_comparison_collage"
        reason = (
            f"Left/right structural correlation is {lr_corr:.3f} with {uniform_v_cols} uniform "
            "center divider column(s), consistent with a side-by-side comparison collage or screenshot."
        )
    elif (tb_corr >= 0.70 and uniform_h_rows >= min_div_h) or tb_corr >= 0.85:
        is_comp = True
        ctype = "vertical_comparison_collage"
        reason = (
            f"Top/bottom structural correlation is {tb_corr:.3f} with {uniform_h_rows} uniform "
            "center divider row(s), consistent with a stacked multi-panel comparison image."
        )
    elif solid_v_cols >= max(10, int(w * 0.012)):
        is_comp = True
        ctype = "multi_panel_horizontal_split"
        reason = (
            f"Detected {solid_v_cols} solid flat-color vertical gutter columns near "
            "center, suggesting multiple panels in one frame."
        )
    elif solid_h_rows >= max(10, int(h * 0.012)):
        is_comp = True
        ctype = "multi_panel_vertical_split"
        reason = (
            f"Detected {solid_h_rows} solid flat-color horizontal gutter rows near "
            "center, suggesting multiple stacked panels in one frame."
        )
    elif cd_vx >= 0.25 and (
        (cd_hy_13 >= 0.20 and cd_hy_23 >= 0.20 and (mean_rc3 >= 0.40 or lr_rgb_corr >= 0.50))
        or (cd_hy >= 0.25 and (lr_rgb_corr >= 0.50 or tb_corr >= 0.50))
    ):
        is_comp = True
        ctype = "multi_panel_grid_collage"
        reason = (
            f"Detected abrupt multi-panel seam correlation drops (mid_v={cd_vx:.2f}, "
            f"mid_h={cd_hy:.2f}, h_1/3={cd_hy_13:.2f}, h_2/3={cd_hy_23:.2f}; "
            f"lr_rgb_corr={lr_rgb_corr:.2f}, row3_corr={mean_rc3:.2f}), consistent with a grid collage."
        )

    status = "UNSUPPORTED COMPOSITE IMAGE — REVIEW REQUIRED" if is_comp else "OK"
    return CompositeImageAssessment(
        is_composite=is_comp,
        composite_type=ctype,
        status_label=status,
        reason=reason,
        left_right_correlation=round(lr_corr, 4),
        top_bottom_correlation=round(tb_corr, 4),
        uniform_mid_vertical_cols=uniform_v_cols,
        uniform_mid_horizontal_rows=uniform_h_rows,
    )


def assess_domain_shift(
    patch_score_map: np.ndarray,
    tf_meta: TransformMeta,
    threshold: float,
    spatial: SpatialResult,
) -> DomainShiftAssessment:
    """Detect global domain/camera/lighting shift using valid non-padded patches."""
    gh, gw = patch_score_map.shape[:2]
    # Map valid letterbox content bounds onto patch grid so solid-gray padding
    # (which scores ~0.0) does not mask a global shift on the actual PCB.
    r0 = max(0, int(np.floor(tf_meta.pad_top / tf_meta.target_size * gh)))
    r1 = min(gh, max(r0 + 1, int(np.ceil((tf_meta.pad_top + tf_meta.resized_height) / tf_meta.target_size * gh))))
    c0 = max(0, int(np.floor(tf_meta.pad_left / tf_meta.target_size * gw)))
    c1 = min(gw, max(c0 + 1, int(np.ceil((tf_meta.pad_left + tf_meta.resized_width) / tf_meta.target_size * gw))))

    valid_patches = patch_score_map[r0:r1, c0:c1]
    med = float(np.median(valid_patches))
    p90 = float(np.percentile(valid_patches, 90))
    frac_above = float(np.mean(valid_patches >= float(threshold)))
    ratio = med / max(float(threshold), 1e-6)

    ood_detected = False
    ood_reason = ""
    if ratio >= 1.0 or frac_above >= 0.50:
        ood_detected = True
        ood_reason = (
            f"Global feature shift detected: {frac_above * 100.0:.1f}% of valid PCB patches "
            f"exceed threshold (median={med:.4f} vs thr={threshold:.4f}, {ratio:.2f}x). "
            "Likely camera magnification, lighting, or SKU domain mismatch."
        )
    elif spatial.mask_sanity_warning:
        ood_detected = True
        ood_reason = spatial.mask_sanity_reason

    return DomainShiftAssessment(
        ood_detected=ood_detected,
        ood_reason=ood_reason,
        valid_patch_median=round(med, 4),
        valid_patch_p90=round(p90, 4),
        valid_patch_frac_above_thr=round(frac_above, 4),
        median_to_threshold_ratio=round(ratio, 4),
    )


def detect_markup_contamination(rgb_array: np.ndarray) -> MarkupAssessment:
    """Detect likely synthetic digital annotations (arrows, circles, highlights)."""
    h, w = rgb_array.shape[:2]
    total_px = float(h * w)
    hsv = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2HSV)
    s_ch = hsv[:, :, 1]
    v_ch = hsv[:, :, 2]

    # Synthetic digital markup (e.g. yellow/red/cyan/lime brush strokes) has
    # extreme saturation, high brightness, and flat internal color variance.
    cand = ((s_ch >= 220) & (v_ch >= 180)).astype(np.uint8)
    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)

    min_area = max(350, int(total_px * 0.003))
    markup_regions: list[dict[str, int]] = []
    markup_px = 0

    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        comp_mask = labels == lbl
        # Digital paint strokes are thick (brush/arrow) and color-uniform;
        # thin 1-3px wires/scratches or textured parts must not trigger markup exclusion.
        comp_u8 = comp_mask.astype(np.uint8)
        max_half_width = float(cv2.distanceTransform(comp_u8, cv2.DIST_L2, 3).max())
        rgb_std = float(np.mean(np.std(rgb_array[comp_mask], axis=0)))
        if max_half_width >= 3.5 and rgb_std <= 20.0:
            markup_px += area
            markup_regions.append(
                {
                    "x": int(stats[lbl, cv2.CC_STAT_LEFT]),
                    "y": int(stats[lbl, cv2.CC_STAT_TOP]),
                    "width": int(stats[lbl, cv2.CC_STAT_WIDTH]),
                    "height": int(stats[lbl, cv2.CC_STAT_HEIGHT]),
                    "area_px": area,
                }
            )

    area_ratio = round(markup_px / total_px, 5)
    detected = len(markup_regions) > 0
    warning = (
        f"Possible digital annotation/markup detected ({len(markup_regions)} region(s), "
        f"{area_ratio * 100.0:.2f}% of frame). Overlay markup can bias anomaly features; "
        "re-inspect using clean original capture."
        if detected
        else ""
    )
    return MarkupAssessment(
        markup_detected=detected,
        markup_area_ratio=area_ratio,
        markup_region_count=len(markup_regions),
        markup_regions=markup_regions,
        markup_warning=warning,
    )


def build_markup_exclusion_mask(
    rgb_array: np.ndarray, markup: MarkupAssessment
) -> np.ndarray | None:
    """Return a binary mask of verified synthetic markup pixels (dilated to cover patch-grid bleed)."""
    if not markup.markup_detected or not markup.markup_regions:
        return None
    h, w = rgb_array.shape[:2]
    hsv = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2HSV)
    cand = ((hsv[:, :, 1] >= 220) & (hsv[:, :, 2] >= 180)).astype(np.uint8)
    mask = np.zeros((h, w), dtype=np.uint8)
    for r in markup.markup_regions:
        x0, y0 = max(0, r["x"]), max(0, r["y"])
        x1, y1 = min(w, r["x"] + r["width"]), min(h, r["y"] + r["height"])
        mask[y0:y1, x0:x1] = cand[y0:y1, x0:x1]
    pad = max(15, min(h, w) // 22)
    ksize = pad * 2 + 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (ksize, ksize))
    return cv2.dilate(mask, kernel, iterations=1)


def compute_burn_saliency_mask(rgb_array: np.ndarray) -> np.ndarray | None:
    """Detect co-located carbonised black char + warm copper/thermal halo (compact burn damage)."""
    h, w = rgb_array.shape[:2]
    total_px = float(h * w)
    r_ch = rgb_array[:, :, 0].astype(np.int16)
    g_ch = rgb_array[:, :, 1].astype(np.int16)
    b_ch = rgb_array[:, :, 2].astype(np.int16)

    # True achromatic soot/carbonised char (excludes dark green/blue solder mask shadows)
    dark_core = (
        (r_ch < 50)
        & (g_ch < 50)
        & (b_ch < 50)
        & (np.abs(r_ch - g_ch) <= 18)
        & (np.abs(g_ch - b_ch) <= 18)
    ).astype(np.uint8)
    warm_halo = (
        (r_ch - b_ch > 35) & (r_ch > 130) & (r_ch > g_ch + 18) & (g_ch < 185)
    ).astype(np.uint8)

    # Dilate warm halo/dark core to test physical adjacency of carbonised core & exposed/heated copper
    rad = max(12, min(h, w) // 45)
    k_halo = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rad * 2 + 1, rad * 2 + 1))
    warm_near = cv2.dilate(warm_halo, k_halo, iterations=1)
    dark_near = cv2.dilate(dark_core, k_halo, iterations=1)

    burn_cand = ((dark_core > 0) & (warm_near > 0)) | ((warm_halo > 0) & (dark_near > 0))
    burn_u8 = burn_cand.astype(np.uint8)
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
    burn_u8 = cv2.morphologyEx(burn_u8, cv2.MORPH_CLOSE, k_close)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(burn_u8, connectivity=8)
    out = np.zeros((h, w), dtype=np.uint8)
    min_area = max(300, int(total_px * 0.005))
    max_area = int(total_px * 0.25)
    kept = 0
    for lbl in range(1, num_labels):
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if min_area <= area <= max_area:
            comp = labels == lbl
            if float(np.mean(dark_core[comp])) >= 0.22 and float(np.mean(warm_halo[comp])) >= 0.08:
                out[comp] = 1
                kept += 1
    return out if kept > 0 else None


DEFECT_STYLE_LEGEND: dict[str, dict[str, Any]] = {
    "burn_damage": {
        "label": "Suspected burn / thermal damage",
        "short_label": "Burn",
        "color_hex": "#ef4444",
        "color_rgb": [239, 68, 68],
    },
    "soldering_defect": {
        "label": "Suspected soldering defect",
        "short_label": "Solder",
        "color_hex": "#f97316",
        "color_rgb": [249, 115, 22],
    },
    "missing_component": {
        "label": "Suspected missing component",
        "short_label": "Missing",
        "color_hex": "#eab308",
        "color_rgb": [234, 179, 8],
    },
    "corrosion_contamination": {
        "label": "Suspected corrosion / contamination",
        "short_label": "Corrosion/Contam",
        "color_hex": "#a855f7",
        "color_rgb": [168, 85, 247],
    },
    "crack_physical_damage": {
        "label": "Suspected crack / physical damage",
        "short_label": "Crack/Damage",
        "color_hex": "#22d3ee",
        "color_rgb": [34, 211, 238],
    },
    "unclassified": {
        "label": "UNCLASSIFIED ANOMALY — HUMAN REVIEW REQUIRED",
        "short_label": "Unclassified",
        "color_hex": "#f8fafc",
        "color_rgb": [248, 250, 252],
    },
}


def _classify_region_visual_evidence(
    crop_rgb: np.ndarray,
    crop_mask: np.ndarray | None,
) -> dict[str, Any]:
    """Classify visible defect cues conservatively; fall back to unclassified when uncertain."""
    if crop_rgb.size == 0:
        style = DEFECT_STYLE_LEGEND["unclassified"]
        return {
            "category_key": "unclassified",
            **style,
            "visual_cues": ["empty_region"],
            "visual_evidence": "Insufficient pixels inside region.",
            "potential_consequence": "Unknown; requires manual visual inspection.",
            "recommended_action": "Inspect original photograph under magnification.",
        }

    hsv = cv2.cvtColor(crop_rgb, cv2.COLOR_RGB2HSV)
    if crop_mask is not None and np.any(crop_mask):
        px_rgb = crop_rgb[crop_mask]
        px_hsv = hsv[crop_mask]
    else:
        px_rgb = crop_rgb.reshape(-1, 3)
        px_hsv = hsv.reshape(-1, 3)

    r_ch = px_rgb[:, 0].astype(np.float32)
    g_ch = px_rgb[:, 1].astype(np.float32)
    b_ch = px_rgb[:, 2].astype(np.float32)
    s_ch = px_hsv[:, 1].astype(np.float32)
    v_ch = px_hsv[:, 2].astype(np.float32)

    dark_char_frac = float(
        np.mean(
            (r_ch < 55)
            & (g_ch < 55)
            & (b_ch < 55)
            & (np.abs(r_ch - g_ch) <= 18)
            & (np.abs(g_ch - b_ch) <= 18)
        )
    )
    warm_copper_frac = float(
        np.mean((r_ch - b_ch > 35) & (r_ch > 130) & (r_ch > g_ch + 18) & (g_ch < 185))
    )
    metallic_solder_frac = float(np.mean((s_ch < 68) & (v_ch > 160)))
    specular_core_frac = float(np.mean((v_ch > 215) & (s_ch < 52)))

    cues: list[str] = []
    if dark_char_frac >= 0.15:
        cues.append(f"dark_carbonized_or_void_pixels ({dark_char_frac * 100:.0f}%)")
    if warm_copper_frac >= 0.08:
        cues.append(f"exposed_copper_or_thermal_discolouration ({warm_copper_frac * 100:.0f}%)")
    if metallic_solder_frac >= 0.20:
        cues.append(f"metallic_solder_surface ({metallic_solder_frac * 100:.0f}%)")
    if specular_core_frac >= 0.10:
        cues.append(f"bright_specular_reflection ({specular_core_frac * 100:.0f}%)")
    if not cues:
        cues.append("local_texture_or_gradient_deviation")

    # Conservative, evidence-gated rules:
    if dark_char_frac >= 0.20 and warm_copper_frac >= 0.08:
        key = "burn_damage"
        evidence = (
            "Darkened, charred/carbonised surface region accompanied by warm amber/copper "
            "discolouration or exposed substrate."
        )
        consequence = (
            "Potential thermal damage, delaminated solder mask, or damaged trace/pad; "
            "electrical failure cannot be confirmed from a photograph alone."
        )
        action = "Inspect component, surrounding pads, and board substrate for thermal damage."
    elif (metallic_solder_frac >= 0.35 and dark_char_frac >= 0.04) or (
        metallic_solder_frac >= 0.50 and specular_core_frac >= 0.12
    ):
        key = "soldering_defect"
        evidence = (
            "Metallic solder region showing irregular dome/specular geometry"
            + (" with an internal dark pinhole/void appearance." if dark_char_frac >= 0.04 else ".")
        )
        consequence = (
            "Potential solder-joint irregularity, surface void, or bridging risk; "
            "subsurface void depth and IPC-A-610 acceptability require X-ray or magnification."
        )
        action = "Perform manual microscopic / IPC-A-610 solder-joint verification."
    elif dark_char_frac >= 0.20 and metallic_solder_frac < 0.20 and warm_copper_frac < 0.08:
        key = "corrosion_contamination"
        evidence = "Localised dark residue, flux/oxidation discolouration, or surface contamination."
        consequence = "Potential surface contamination or oxidation that may affect insulation or solderability."
        action = "Inspect surface under magnification and check if cleaning/rework is required."
    else:
        key = "unclassified"
        evidence = (
            "Localised feature/texture deviation detected, but visual cues are insufficient to "
            "confirm a specific physical defect category."
        )
        consequence = "Uncertain physical impact; may reflect a subtle defect, component variation, or lighting/domain shift."
        action = "Human visual inspection required before disposition."

    style = DEFECT_STYLE_LEGEND[key]
    return {
        "category_key": key,
        **style,
        "visual_cues": cues,
        "visual_evidence": evidence,
        "potential_consequence": consequence,
        "recommended_action": action,
    }


def _quadrant_label(x: int, y: int, bw: int, bh: int, w: int, h: int) -> str:
    cx = (x + bw * 0.5) / max(w, 1)
    cy = (y + bh * 0.5) / max(h, 1)
    v_pos = "top" if cy < 0.33 else ("bottom" if cy > 0.66 else "center")
    h_pos = "left" if cx < 0.33 else ("right" if cx > 0.66 else "center")
    if v_pos == "center" and h_pos == "center":
        return "center"
    return f"{v_pos}-{h_pos}"


def build_inspection_justification(
    original_rgb: np.ndarray,
    regions: list[AnomalyRegion],
    anomaly_detected: bool,
    image_score: float,
    threshold: float,
    score_is_calibrated: bool,
    quality_passed: bool,
    quality_warnings: list[str],
    ood: DomainShiftAssessment,
    markup: MarkupAssessment,
    spatial: SpatialResult,
    borderline: bool,
    composite: CompositeImageAssessment | None = None,
) -> dict[str, Any]:
    """Build operational PASS/FAIL/REVIEW_REQUIRED verdict and honest physical justification."""
    h, w = original_rgb.shape[:2]
    labels = spatial.region_masks_labels
    lbl_ids = spatial.region_label_ids or []

    region_assessments: list[dict[str, Any]] = []
    for idx, reg in enumerate(regions[:10]):
        x1 = max(0, reg.x)
        y1 = max(0, reg.y)
        x2 = min(w, reg.x + reg.width)
        y2 = min(h, reg.y + reg.height)
        crop_rgb = original_rgb[y1:y2, x1:x2]
        crop_mask = None
        if labels is not None and idx < len(lbl_ids):
            crop_mask = labels[y1:y2, x1:x2] == lbl_ids[idx]

        cls = _classify_region_visual_evidence(crop_rgb, crop_mask)
        loc = _quadrant_label(reg.x, reg.y, reg.width, reg.height, w, h)
        code = f"R{reg.region_id:02d}"
        region_assessments.append(
            {
                "region_id": reg.region_id,
                "region_code": code,
                "category_key": cls["category_key"],
                "defect_category": cls["label"],
                "short_label": cls["short_label"],
                "color_hex": cls["color_hex"],
                "color_rgb": cls["color_rgb"],
                "location": f"{loc} (x={reg.x}, y={reg.y}, w={reg.width}, h={reg.height})",
                "bbox": {"x": reg.x, "y": reg.y, "width": reg.width, "height": reg.height},
                "area_px": reg.area_px,
                "area_pct": round(reg.relative_area * 100.0, 4),
                "peak_score": reg.peak_score,
                "visual_cues": cls["visual_cues"],
                "visual_evidence": cls["visual_evidence"],
                "observation": (
                    f"{cls['visual_evidence']} Patch distance peaked at {reg.peak_score:.4f} "
                    f"(threshold {threshold:.4f})."
                ),
                "potential_consequence": cls["potential_consequence"],
                "alternative_explanations": [
                    "Specular solder reflection or camera angle variation",
                    "Reference-set domain mismatch (different PCB design or magnification)",
                ],
                "recommendation": cls["recommended_action"],
                "certainty_and_limitations": (
                    "Suspected visual classification from surface cues; not a confirmed supervised diagnosis."
                ),
            }
        )

    review_reasons: list[str] = []
    if composite is not None and composite.is_composite:
        review_reasons.append(f"{composite.status_label}: {composite.reason}")
    if not quality_passed:
        review_reasons.append("Image failed objective quality gate.")
    elif quality_warnings:
        review_reasons.append(f"Image quality warnings: {'; '.join(quality_warnings)}")
    if ood.ood_detected:
        review_reasons.append(ood.ood_reason)
    if markup.markup_detected:
        review_reasons.append(markup.markup_warning)
    if spatial.mask_sanity_warning and spatial.mask_sanity_reason not in review_reasons:
        review_reasons.append(spatial.mask_sanity_reason)
    if borderline:
        review_reasons.append(
            f"Borderline anomaly score ({image_score:.4f} within ±15% of threshold {threshold:.4f})."
        )

    if (
        (composite is not None and composite.is_composite)
        or not quality_passed
        or ood.ood_detected
        or markup.markup_detected
        or spatial.mask_sanity_warning
        or borderline
    ):
        verdict = "REVIEW_REQUIRED"
    elif anomaly_detected:
        verdict = "FAIL"
    else:
        verdict = "PASS"

    if verdict == "PASS":
        overall_category = "NO_DEFECT_DETECTED"
        summary = (
            f"Image passed quality checks and scored {image_score:.4f} below threshold "
            f"{threshold:.4f} without domain-shift triggers."
        )
    elif verdict == "FAIL":
        top_cat = (
            region_assessments[0]["defect_category"]
            if region_assessments
            else "UNCLASSIFIED ANOMALY — HUMAN REVIEW REQUIRED"
        )
        overall_category = top_cat
        summary = (
            f"Localized anomaly detected ({len(regions)} region(s), "
            f"{spatial.affected_area_pct:.2f}% valid mask area). Primary finding: {top_cat}. "
            "Human verification is recommended to confirm physical root cause."
        )
    else:
        top_cat = (
            region_assessments[0]["defect_category"]
            if region_assessments
            else "UNCLASSIFIED ANOMALY — HUMAN REVIEW REQUIRED"
        )
        overall_category = f"REVIEW REQUIRED — {top_cat}"
        summary = (
            "Automatic PASS/FAIL withheld. " + " ".join(review_reasons)
        )

    return {
        "verdict": verdict,
        "overall_defect_category": overall_category,
        "summary": summary,
        "review_reasons": review_reasons,
        "defect_legend": DEFECT_STYLE_LEGEND,
        "score_calibration_status": "calibrated" if score_is_calibrated else "uncalibrated_distance",
        "area_estimation": {
            "valid_inspection_pixels": spatial.valid_inspection_pixels,
            "defective_mask_pixels": spatial.defective_mask_pixels,
            "mask_dimensions": list(spatial.mask_dimensions),
            "affected_area_pct": spatial.affected_area_pct,
            "area_reliable": spatial.area_reliable,
            "segmentation_mode": spatial.segmentation_mode,
        },
        "domain_shift": ood.to_dict(),
        "markup_contamination": markup.to_dict(),
        "composite_check": composite.to_dict() if composite is not None else None,
        "region_assessments": region_assessments,
    }
