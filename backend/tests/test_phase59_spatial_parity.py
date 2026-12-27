"""Phase 59 spatial pipeline parity and geometry alignment regression tests."""

from __future__ import annotations

import numpy as np
import pytest

from aegis.engines.preprocessing import inverse_map_score_map, preprocess_image


@pytest.mark.parametrize(
    ("height", "width", "target_size", "grid_size"),
    [
        (128, 128, 128, 16),  # square
        (100, 200, 128, 16),  # landscape 1:2
        (200, 100, 128, 16),  # portrait 2:1
        (32, 48, 128, 16),    # very small
        (137, 193, 160, 17),  # non-divisible dims and odd grid
    ],
)
def test_inverse_map_score_map_restores_exact_original_shape(
    height: int, width: int, target_size: int, grid_size: int
):
    rgb = np.zeros((height, width, 3), dtype=np.uint8)
    _, meta = preprocess_image(rgb, target_size=target_size)
    score_grid = np.linspace(0.0, 1.0, grid_size * grid_size, dtype=np.float32).reshape(
        grid_size, grid_size
    )
    restored = inverse_map_score_map(score_grid, meta)
    assert restored.shape == (height, width)
    assert np.all(np.isfinite(restored))


def test_inverse_map_score_map_landscape_and_portrait_center_alignment():
    for height, width in ((100, 200), (200, 100)):
        rgb = np.zeros((height, width, 3), dtype=np.uint8)
        _, meta = preprocess_image(rgb, target_size=128)
        grid = np.zeros((16, 16), dtype=np.float32)
        grid[7:9, 7:9] = 10.0  # center of letterboxed content
        restored = inverse_map_score_map(grid, meta)
        assert restored.shape == (height, width)
        cy, cx = height // 2, width // 2
        assert float(restored[cy, cx]) > 8.0
        assert float(restored[0, 0]) == pytest.approx(0.0, abs=1e-5)
        assert float(restored[height - 1, width - 1]) == pytest.approx(0.0, abs=1e-5)


def test_inverse_map_score_map_portrait_top_bottom_not_stretched():
    # Portrait image (H=200, W=100) has left/right letterbox padding.
    rgb = np.zeros((200, 100, 3), dtype=np.uint8)
    _, meta = preprocess_image(rgb, target_size=128)
    assert meta.pad_left > 0
    grid = np.zeros((16, 16), dtype=np.float32)
    pad_left_col = int(np.floor((meta.pad_left / 128.0) * 16)) + 1
    grid[1, pad_left_col] = 10.0
    restored = inverse_map_score_map(grid, meta)
    assert restored.shape == (200, 100)
    assert float(np.max(restored[:40, :40])) > 5.0
    assert float(np.max(restored[150:, 60:])) == pytest.approx(0.0, abs=1e-5)
