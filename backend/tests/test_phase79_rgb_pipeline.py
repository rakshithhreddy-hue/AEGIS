"""Phase 79 unified RGB decoding contract regression tests."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from aegis.core.config import get_settings
from aegis.engines.ingestion import decode_and_validate_image


def test_decode_and_validate_image_preserves_rgb_channel_order(tmp_path: Path):
    # Pure red pixel in RGB: (255, 0, 0). cv2.imread returns BGR: (0, 0, 255).
    rgb_src = np.zeros((32, 48, 3), dtype=np.uint8)
    rgb_src[:, :, 0] = 255
    buf = BytesIO()
    Image.fromarray(rgb_src, mode="RGB").save(buf, format="PNG")
    raw = buf.getvalue()

    img_path = tmp_path / "pure_red.png"
    img_path.write_bytes(raw)

    settings = get_settings()
    _, decoded_rgb = decode_and_validate_image(raw, img_path.name, settings)
    bgr_cv2 = cv2.imread(str(img_path), cv2.IMREAD_COLOR)

    assert decoded_rgb.shape == (32, 48, 3)
    assert tuple(int(v) for v in decoded_rgb[0, 0]) == (255, 0, 0)
    assert tuple(int(v) for v in bgr_cv2[0, 0]) == (0, 0, 255)
    assert not np.array_equal(decoded_rgb, bgr_cv2)


def test_model_selection_no_longer_uses_cv2_imread_for_bgr_features():
    src = Path("backend/src/aegis/engines/model_selection.py").read_text(encoding="utf-8")
    assert "decode_and_validate_image" in src
    assert "cv2.imread(" not in src
