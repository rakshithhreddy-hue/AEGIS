"""EXPERIMENTAL — Native-Resolution Geometric Header-Pin Row Inspector (`geometric_pin_row_v1`).

Addresses the fine-feature loss observed when resizing full-board PCB images to 384–512 px
(where protruding metallic header pins become only ~3–5 px wide in CNN feature maps).

Operates on full-resolution RGB images to:
1. Locate elongated metallic pin shafts protruding outside the PCB body against a darker background.
2. Group parallel, evenly pitched pins into header rows (`>= 3` pins).
3. Flag geometric anomalies relative to the row consensus:
   - Angular tilt deflection (`abs(angle_diff) >= angle_threshold_deg`)
   - Tip-line height drop / axial shortening (`tip_drop_ratio >= tip_drop_threshold`)
   - Lateral spacing / pitch gap indicating a missing or severely bent pin (`gap >= 1.65 * median_pitch`)

NOTE: Separately validated EXPERIMENTAL module. Not a substitute for a large multi-angle
connector-pin supervised detector when diverse real-world bent-pin datasets are collected.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import cv2
import numpy as np


@dataclass(frozen=True)
class PinFinding:
    finding_id: str
    defect_type: str  # "bent_connector_pin" | "missing_connector_pin"
    x: int
    y: int
    width: int
    height: int
    angle_deg: float
    angle_deviation_deg: float
    length_px: float
    row_median_length_px: float
    tip_drop_ratio: float
    evidence: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PinInspectionResult:
    inspector_version: str
    experimental: bool
    rows_analyzed: int
    pins_detected: int
    defects_found: int
    findings: list[PinFinding] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _signed_shaft_angle_deg(mask_u8: np.ndarray) -> tuple[float, float, tuple[float, float], tuple[float, float]]:
    """Compute dominant principal-axis angle (0°=upward vertical, +CCW/-CW) and endpoints."""
    ys, xs = np.nonzero(mask_u8)
    pts = np.column_stack([xs.astype(np.float32), ys.astype(np.float32)])
    mean = pts.mean(axis=0)
    centered = pts - mean
    cov = np.cov(centered, rowvar=False)
    evals, evecs = np.linalg.eigh(cov)
    vec = evecs[:, int(np.argmax(evals))]
    # Orient consistently pointing upward (negative y)
    if vec[1] > 0:
        vec = -vec
    proj = centered @ vec
    p_min = mean + vec * float(np.min(proj))
    p_max = mean + vec * float(np.max(proj))
    length = float(np.max(proj) - np.min(proj))
    # Angle relative to straight upward vector (0, -1): atan2(vx, -vy)
    ang = float(np.degrees(np.arctan2(vec[0], -vec[1])))
    return ang, length, (float(p_min[0]), float(p_min[1])), (float(p_max[0]), float(p_max[1]))


def _find_pcb_foreground_box(rgb_array: np.ndarray) -> tuple[int, int, int, int] | None:
    """Locate the main saturated PCB body bounding box to distinguish protruding off-board pins."""
    h, w = rgb_array.shape[:2]
    hsv = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2HSV)
    # Typical PCB solder mask: green/blue/red/purple saturated surface (excluding dark foam)
    fg = ((hsv[:, :, 1] >= 55) & (hsv[:, :, 2] >= 40)).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 15))
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k)
    n, _, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    best_area = 0
    best_box = None
    total = h * w
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area > best_area and 0.08 * total <= area <= 0.92 * total:
            best_area = area
            best_box = (
                int(stats[i, cv2.CC_STAT_LEFT]),
                int(stats[i, cv2.CC_STAT_TOP]),
                int(stats[i, cv2.CC_STAT_WIDTH]),
                int(stats[i, cv2.CC_STAT_HEIGHT]),
            )
    return best_box


def inspect_header_pins(
    rgb_array: np.ndarray,
    angle_threshold_deg: float = 5.5,
    tip_drop_threshold: float = 0.08,
    missing_pitch_ratio: float = 1.65,
) -> PinInspectionResult:
    """Inspect protruding metallic header pin rows at full native resolution."""
    h, w = rgb_array.shape[:2]
    board_box = _find_pcb_foreground_box(rgb_array)
    if board_box is None:
        return PinInspectionResult(
            inspector_version="geometric_pin_row_v1",
            experimental=True,
            rows_analyzed=0,
            pins_detected=0,
            defects_found=0,
            note="No isolated PCB foreground with protruding header margin detected.",
        )

    bx, by, bw, bh = board_box
    gray = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(rgb_array, cv2.COLOR_RGB2HSV)

    # Check dark background ratio outside PCB box so bright tabletop/collage backgrounds don't trigger FPs
    outside_mask = np.ones((h, w), dtype=bool)
    outside_mask[by : by + bh, bx : bx + bw] = False
    if int(np.sum(outside_mask)) < int(0.05 * h * w):
        return PinInspectionResult(
            inspector_version="geometric_pin_row_v1",
            experimental=True,
            rows_analyzed=0,
            pins_detected=0,
            defects_found=0,
            note="Insufficient board margin to inspect protruding pins.",
        )
    bg_median = float(np.median(gray[outside_mask]))
    if bg_median > 110.0:
        return PinInspectionResult(
            inspector_version="geometric_pin_row_v1",
            experimental=True,
            rows_analyzed=0,
            pins_detected=0,
            defects_found=0,
            note=f"Background too bright (median={bg_median:.1f}) for metallic silhouette pin check.",
        )

    # Search strictly OUTSIDE the PCB foreground edge so white silkscreen borders don't fuse pins.
    margin = max(40, round(min(h, w) * 0.22))
    strips: list[tuple[str, int, int, int, int, int]] = [
        ("top", max(0, bx - 10), max(0, by - margin), min(w, bx + bw + 10), max(1, by - 4), 0),
        ("bottom", max(0, bx - 10), min(h - 1, by + bh + 4), min(w, bx + bw + 10), min(h, by + bh + margin), 180),
        ("left", max(0, bx - margin), max(0, by - 10), max(1, bx - 4), min(h, by + bh + 10), 90),
        ("right", min(w - 1, bx + bw + 4), max(0, by - 10), min(w, bx + bw + margin), min(h, by + bh + 10), 270),
    ]

    findings: list[PinFinding] = []
    rows_analyzed = 0
    total_pins = 0

    for edge_name, sx0, sy0, sx1, sy1, rot_deg in strips:
        if (sx1 - sx0) < 60 or (sy1 - sy0) < 40:
            continue
        sub_gray = gray[sy0:sy1, sx0:sx1]
        sub_hsv = hsv[sy0:sy1, sx0:sx1]

        # Rotate strip so pins point upward (vertical) in canonical strip coordinates
        if rot_deg == 90:
            sub_gray_c = cv2.rotate(sub_gray, cv2.ROTATE_90_CLOCKWISE)
            sub_hsv_c = cv2.rotate(sub_hsv, cv2.ROTATE_90_CLOCKWISE)
        elif rot_deg == 180:
            sub_gray_c = cv2.rotate(sub_gray, cv2.ROTATE_180)
            sub_hsv_c = cv2.rotate(sub_hsv, cv2.ROTATE_180)
        elif rot_deg == 270:
            sub_gray_c = cv2.rotate(sub_gray, cv2.ROTATE_90_COUNTERCLOCKWISE)
            sub_hsv_c = cv2.rotate(sub_hsv, cv2.ROTATE_90_COUNTERCLOCKWISE)
        else:
            sub_gray_c, sub_hsv_c = sub_gray, sub_hsv

        sh, sw = sub_gray_c.shape[:2]
        local_bg = float(np.median(sub_gray_c))
        # Metallic bright pin OR slightly dimmed/angled metallic pin above dark background
        metal_thr = max(local_bg + 26.0, bg_median + 28.0, 88.0)
        cand = ((sub_gray_c >= metal_thr) & (sub_hsv_c[:, :, 1] < 95)).astype(np.uint8)
        # Remove any continuous horizontal white board-edge silkscreen band that spans >35% of strip width
        row_cov = np.mean(cand, axis=1)
        board_rows = np.where(row_cov > 0.35)[0]
        if len(board_rows) > 0:
            cut_y = int(board_rows[0])
            if cut_y >= 30:
                cand[cut_y:, :] = 0
            else:
                cand[board_rows, :] = 0
        # Bridge tiny glare breaks along a vertical pin shaft without fusing adjacent pins
        k_vert = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 9))
        cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, k_vert)

        n, lbl, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
        pin_objs: list[dict[str, Any]] = []
        side_blobs: list[dict[str, Any]] = []
        min_len = max(32.0, float(min(h, w)) * 0.045)
        max_len = float(sh) * 0.96
        for i in range(1, n):
            px, py, pw, ph, area = [int(v) for v in stats[i]]
            if area < 150 or ph > max_len:
                continue
            comp = (lbl == i).astype(np.uint8)
            ang, length, p_base, p_tip = _signed_shaft_angle_deg(comp)
            if ph < min_len or pw > ph * 0.65 or abs(ang) > 38.0 or length < min_len:
                # Track severe bent / crossed / foreshortened metallic blobs near a straight pin row
                if area >= 220 and max(pw, ph) >= min_len * 0.70 and max(pw, ph) <= max_len * 1.4:
                    side_blobs.append(
                        {
                            "x": px,
                            "y": py,
                            "w": pw,
                            "h": ph,
                            "cx": px + pw * 0.5,
                            "base_y": max(p_base[1], p_tip[1]),
                            "tip_y": min(p_base[1], p_tip[1]),
                            "ang": ang,
                            "length": length,
                            "area": area,
                        }
                    )
                continue
            pin_objs.append(
                {
                    "x": px,
                    "y": py,
                    "w": pw,
                    "h": ph,
                    "cx": px + pw * 0.5,
                    "base_y": max(p_base[1], p_tip[1]),
                    "tip_y": min(p_base[1], p_tip[1]),
                    "ang": ang,
                    "length": length,
                }
            )

        if len(pin_objs) < 2:
            continue

        # Sort left-to-right and cluster into adjacent header groups by horizontal spacing
        pin_objs.sort(key=lambda o: o["cx"])
        groups: list[list[dict[str, Any]]] = [[pin_objs[0]]]
        for o in pin_objs[1:]:
            if (o["cx"] - groups[-1][-1]["cx"]) <= max(70.0, float(w) * 0.08):
                groups[-1].append(o)
            else:
                groups.append([o])

        for grp in groups:
            if len(grp) < 2:
                continue
            # Require pins to share a roughly consistent base line (real header connector row)
            base_ys = [o["base_y"] for o in grp]
            if float(np.std(base_ys)) > max(18.0, float(np.median([o["length"] for o in grp])) * 0.28):
                continue

            rows_analyzed += 1
            total_pins += len(grp)
            med_ang = float(np.median([o["ang"] for o in grp]))
            med_len = float(np.median([o["length"] for o in grp]))
            med_tip_y = float(np.median([o["tip_y"] for o in grp]))
            med_base_y = float(np.median(base_ys))
            spacings = [grp[i + 1]["cx"] - grp[i]["cx"] for i in range(len(grp) - 1)]
            med_pitch = float(np.median(spacings)) if spacings else 0.0
            row_min_x = grp[0]["cx"]
            row_max_x = grp[-1]["cx"]

            def _map_box_back(
                px: int,
                py: int,
                pw: int,
                ph: int,
                _rot: int = rot_deg,
                _sx0: int = sx0,
                _sy0: int = sy0,
                _sw: int = sw,
                _sh: int = sh,
            ) -> tuple[int, int, int, int]:
                if _rot == 0:
                    return _sx0 + px, _sy0 + py, pw, ph
                if _rot == 180:
                    return _sx0 + (_sw - px - pw), _sy0 + (_sh - py - ph), pw, ph
                if _rot == 90:
                    return _sx0 + py, _sy0 + (_sw - px - pw), ph, pw
                return _sx0 + (_sh - py - ph), _sy0 + px, ph, pw

            # Only compare tip/angle consensus directly when >= 3 straight pins exist
            if len(grp) >= 3:
                for o in grp:
                    ang_dev = abs(o["ang"] - med_ang)
                    tip_drop = max(0.0, (o["tip_y"] - med_tip_y) / max(med_len, 1.0))
                    if ang_dev >= angle_threshold_deg or tip_drop >= tip_drop_threshold:
                        ox, oy, ow_b, oh_b = _map_box_back(o["x"], o["y"], o["w"], o["h"])
                        findings.append(
                            PinFinding(
                                finding_id=f"PIN-{len(findings) + 1:02d}",
                                defect_type="bent_connector_pin",
                                x=ox,
                                y=oy,
                                width=ow_b,
                                height=oh_b,
                                angle_deg=round(o["ang"], 2),
                                angle_deviation_deg=round(ang_dev, 2),
                                length_px=round(o["length"], 1),
                                row_median_length_px=round(med_len, 1),
                                tip_drop_ratio=round(tip_drop, 4),
                                evidence=(
                                    f"Header pin on {edge_name} edge deviates by {ang_dev:.1f}° from row "
                                    f"median ({o['ang']:.1f}° vs {med_ang:.1f}°) with tip-drop ratio "
                                    f"{tip_drop:.3f} (len {o['length']:.1f}px vs median {med_len:.1f}px)."
                                ),
                            )
                        )

            # Check adjacent severely bent / fused / crossed metallic pin blobs next to the header row
            reach = max(med_pitch * 2.2, 65.0)
            for sb in side_blobs:
                if (row_min_x - reach) <= sb["cx"] <= (row_max_x + reach) and abs(sb["base_y"] - med_base_y) <= max(28.0, med_len * 0.35):
                    ang_dev = abs(sb["ang"] - med_ang)
                    tip_drop = max(0.0, (sb["tip_y"] - med_tip_y) / max(med_len, 1.0))
                    if ang_dev >= 8.0 or sb["w"] > med_len * 0.45 or tip_drop >= 0.16:
                        ox, oy, ow_b, oh_b = _map_box_back(sb["x"], sb["y"], sb["w"], sb["h"])
                        findings.append(
                            PinFinding(
                                finding_id=f"PIN-{len(findings) + 1:02d}",
                                defect_type="bent_connector_pin",
                                x=ox,
                                y=oy,
                                width=ow_b,
                                height=oh_b,
                                angle_deg=round(sb["ang"], 2),
                                angle_deviation_deg=round(ang_dev, 2),
                                length_px=round(sb["length"], 1),
                                row_median_length_px=round(med_len, 1),
                                tip_drop_ratio=round(tip_drop, 4),
                                evidence=(
                                    f"Severely deflected/overlapping metallic pin geometry adjacent to "
                                    f"{edge_name} header row (angle deviation {ang_dev:.1f}°, width {sb['w']}px, "
                                    f"tip-drop {tip_drop:.3f})."
                                ),
                            )
                        )

            # Check for missing pin gaps (spacing >= missing_pitch_ratio * median pitch)
            if med_pitch > 10.0 and len(grp) >= 3:
                for i in range(len(grp) - 1):
                    gap = grp[i + 1]["cx"] - grp[i]["cx"]
                    if gap >= missing_pitch_ratio * med_pitch:
                        mid_x = round(0.5 * (grp[i]["cx"] + grp[i + 1]["cx"]) - 10)
                        mid_y = round(med_tip_y)
                        ox, oy, ow_b, oh_b = _map_box_back(mid_x, mid_y, 20, int(med_len))
                        findings.append(
                            PinFinding(
                                finding_id=f"PIN-{len(findings) + 1:02d}",
                                defect_type="missing_connector_pin",
                                x=ox,
                                y=oy,
                                width=ow_b,
                                height=oh_b,
                                angle_deg=0.0,
                                angle_deviation_deg=0.0,
                                length_px=0.0,
                                row_median_length_px=round(med_len, 1),
                                tip_drop_ratio=1.0,
                                evidence=(
                                    f"Pin-row gap of {gap:.1f}px is {gap / med_pitch:.2f}× median "
                                    f"pitch ({med_pitch:.1f}px) on {edge_name} edge."
                                ),
                            )
                        )

    return PinInspectionResult(
        inspector_version="geometric_pin_row_v1",
        experimental=True,
        rows_analyzed=rows_analyzed,
        pins_detected=total_pins,
        defects_found=len(findings),
        findings=findings,
        note="Experimental native-resolution geometric header-pin row check (requires dark margin).",
    )
