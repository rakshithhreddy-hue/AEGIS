"""Section 13 — Visual Representation Engine.

Provides a pluggable feature extractor interface producing spatial patch
feature maps `(grid_h, grid_w, dim)` with numerical validity guarantees.

Supported extractors:
1. `multiscale_texture_v1` (Guaranteed lightweight fallback):
   Zero-download, deterministic, ultra-low-memory multi-scale industrial patch
   descriptors combining CIE Lab color stats, multi-orientation Sobel gradient
   magnitudes, Laplacian edge energy, and local contrast proxies (20 dims).

2. `resnet18_v1` (Lazy-loaded neural extractor, CPU fallback):
   Pretrained ImageNet ResNet18 multi-scale intermediate features (`layer2` +
   `layer3`), resized to `(grid_size, grid_size)` and deterministically
   projected from 384 -> 64 dims to keep covariance RAM bounded on 8 GB hosts.

3. `mobilenet_v3_small_v1` (Lazy-loaded ultra-light neural extractor):
   Pretrained ImageNet MobileNetV3-Small intermediate features, resized to
   `(grid_size, grid_size)` and deterministically projected to 64 dims.

All neural weights are stored strictly inside `AEGIS_ROOT/.cache/torch`.
Only one neural backbone is cached in memory at any time.
"""

from __future__ import annotations

import gc
import importlib.util
import logging
import os
import sys
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from aegis.core.config import get_settings
from aegis.core.paths import ensure_dir

logger = logging.getLogger(__name__)

_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


class FeatureExtractor(ABC):
    name: str
    feature_dim: int
    device: str = "cpu"

    @abstractmethod
    def extract(self, rgb_letterboxed: np.ndarray) -> np.ndarray:
        """Return spatial patch feature tensor of shape `(grid_h, grid_w, feature_dim)`."""


class MultiScaleTextureExtractor(FeatureExtractor):
    """Deterministic multi-scale spatial patch descriptor tailored for surface inspection."""

    name = "multiscale_texture_v1"
    device = "cpu"

    def __init__(self, grid_size: int = 16) -> None:
        self.grid_size = grid_size
        self.feature_dim = 20

    def extract(self, rgb_letterboxed: np.ndarray) -> np.ndarray:
        h, w = rgb_letterboxed.shape[:2]
        g = self.grid_size
        cell_h = h // g
        cell_w = w // g
        if cell_h < 2 or cell_w < 2:
            raise ValueError(f"Image size ({h}x{w}) too small for grid_size={g}.")

        lab = cv2.cvtColor(rgb_letterboxed, cv2.COLOR_RGB2LAB).astype(np.float32) / 255.0
        gray = cv2.cvtColor(rgb_letterboxed, cv2.COLOR_RGB2GRAY).astype(np.float32) / 255.0

        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        gmag = np.sqrt(gx * gx + gy * gy)
        lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))
        fine_blur = cv2.GaussianBlur(gray, (5, 5), 1.0)
        highpass = np.abs(gray - fine_blur)

        angle = (np.arctan2(gy, gx) + np.pi) % np.pi
        bin_0 = gmag * ((angle < np.pi / 4) | (angle >= 3 * np.pi / 4)).astype(np.float32)
        bin_45 = gmag * ((angle >= np.pi / 8) & (angle < 3 * np.pi / 8)).astype(np.float32)
        bin_90 = gmag * ((angle >= np.pi / 4) & (angle < 3 * np.pi / 4)).astype(np.float32)
        bin_135 = gmag * ((angle >= 5 * np.pi / 8) & (angle < 7 * np.pi / 8)).astype(np.float32)

        features = np.zeros((g, g, self.feature_dim), dtype=np.float32)

        for r in range(g):
            y0, y1 = r * cell_h, (r + 1) * cell_h
            for c in range(g):
                x0, x1 = c * cell_w, (c + 1) * cell_w
                lab_p = lab[y0:y1, x0:x1]
                gray_p = gray[y0:y1, x0:x1]
                gm_p = gmag[y0:y1, x0:x1]
                lap_p = lap[y0:y1, x0:x1]
                hp_p = highpass[y0:y1, x0:x1]
                chroma = np.sqrt((lab_p[:, :, 1] - 0.5) ** 2 + (lab_p[:, :, 2] - 0.5) ** 2)

                features[r, c] = np.array(
                    [
                        lab_p[:, :, 0].mean(),
                        lab_p[:, :, 1].mean(),
                        lab_p[:, :, 2].mean(),
                        lab_p[:, :, 0].std(),
                        lab_p[:, :, 1].std(),
                        lab_p[:, :, 2].std(),
                        gm_p.mean(),
                        gm_p.std(),
                        lap_p.mean(),
                        lap_p.std(),
                        hp_p.mean(),
                        hp_p.std(),
                        bin_0[y0:y1, x0:x1].mean(),
                        bin_45[y0:y1, x0:x1].mean(),
                        bin_90[y0:y1, x0:x1].mean(),
                        bin_135[y0:y1, x0:x1].mean(),
                        gray_p.max() - gray_p.mean(),
                        gray_p.mean() - gray_p.min(),
                        chroma.mean(),
                        gray_p.max() - gray_p.min(),
                    ],
                    dtype=np.float32,
                )

        if not np.all(np.isfinite(features)):
            raise ValueError("Extracted feature tensor contains NaN or Inf values.")

        return features


class _BackboneCache:
    """Single-backbone lazy cache to keep memory footprint bounded on 8 GB hosts."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._key: str | None = None
        self._backbone: Any = None
        self._device: str = "cpu"
        self._proj_matrices: dict[tuple[str, int, int], np.ndarray] = {}

    def _torch_cache_dir(self) -> Path:
        settings = get_settings()
        return ensure_dir(settings.root / ".cache" / "torch", root=settings.root)

    def _select_device(self, torch_mod: Any, requested: str = "auto") -> str:
        if requested == "cpu":
            return "cpu"
        if requested in ("auto", "cuda") and torch_mod.cuda.is_available():
            try:
                # Quick allocation probe to confirm CUDA actually works.
                t = torch_mod.zeros((1,), device="cuda")
                del t
                return "cuda"
            except Exception as exc:  # noqa: BLE001
                logger.warning("CUDA probe failed, falling back to CPU: %s", exc)
        return "cpu"

    def get_projection(self, name: str, raw_dim: int, out_dim: int) -> np.ndarray:
        key = (name, raw_dim, out_dim)
        with self._lock:
            if key not in self._proj_matrices:
                # Deterministic orthonormal-like Gaussian projection (PaDiM style).
                rng = np.random.default_rng(20261219)
                mat = rng.standard_normal((raw_dim, out_dim), dtype=np.float32)
                mat /= np.sqrt(float(out_dim))
                self._proj_matrices[key] = mat
            return self._proj_matrices[key]

    def load_backbone(self, name: str, requested_device: str = "auto") -> tuple[Any, str]:
        with self._lock:
            if self._key == name and self._backbone is not None:
                return self._backbone, self._device

            # Evict previous backbone before loading a new one.
            self._clear_unlocked()

            torch_cache = self._torch_cache_dir()
            os.environ["TORCH_HOME"] = str(torch_cache)

            try:
                import torch
                import torchvision.models as tv_models
            except ImportError as exc:
                raise RuntimeError(
                    f"Neural extractor '{name}' requires torch and torchvision. "
                    "Install CPU-only PyTorch or use 'multiscale_texture_v1'."
                ) from exc

            device = self._select_device(torch, requested_device)
            if name == "resnet18_v1":
                weights = tv_models.ResNet18_Weights.DEFAULT
                model = tv_models.resnet18(weights=weights)
            elif name == "mobilenet_v3_small_v1":
                weights = tv_models.MobileNet_V3_Small_Weights.DEFAULT
                model = tv_models.mobilenet_v3_small(weights=weights)
            else:
                raise ValueError(f"Unsupported neural backbone '{name}'.")

            model.eval()
            for param in model.parameters():
                param.requires_grad = False
            model.to(device)

            self._key = name
            self._backbone = model
            self._device = device
            return model, device

    def _clear_unlocked(self) -> None:
        if self._backbone is not None:
            del self._backbone
            self._backbone = None
            self._key = None
            gc.collect()
            try:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception as exc:  # noqa: BLE001
                logger.debug("Skipping CUDA cache cleanup: %s", exc)

    def unload(self) -> None:
        with self._lock:
            self._clear_unlocked()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {"loaded_backbone": self._key, "device": self._device}


_backbone_cache = _BackboneCache()


class TorchCNNExtractor(FeatureExtractor):
    """Lazy-loaded pretrained CNN intermediate spatial feature extractor."""

    def __init__(
        self,
        name: str,
        grid_size: int = 16,
        proj_dim: int = 64,
        requested_device: str = "auto",
    ) -> None:
        if name not in ("resnet18_v1", "mobilenet_v3_small_v1"):
            raise ValueError(f"Unsupported neural extractor '{name}'.")
        self.name = name
        self.grid_size = grid_size
        self.feature_dim = proj_dim
        self.requested_device = requested_device
        self.device = "cpu"

    def _preprocess_tensor(self, rgb_letterboxed: np.ndarray, torch_mod: Any, device: str):
        arr = rgb_letterboxed.astype(np.float32) / 255.0
        arr = (arr - _IMAGENET_MEAN) / _IMAGENET_STD
        chw = np.transpose(arr, (2, 0, 1))
        return torch_mod.from_numpy(np.ascontiguousarray(chw)).unsqueeze(0).to(device)

    def extract(self, rgb_letterboxed: np.ndarray) -> np.ndarray:
        model, device = _backbone_cache.load_backbone(self.name, self.requested_device)
        self.device = device
        import torch
        import torch.nn.functional as f_nn

        with torch.inference_mode():
            x = self._preprocess_tensor(rgb_letterboxed, torch, device)
            if self.name == "resnet18_v1":
                h = model.conv1(x)
                h = model.bn1(h)
                h = model.relu(h)
                h = model.maxpool(h)
                h1 = model.layer1(h)
                h2 = model.layer2(h1)  # (1, 128, H/8, W/8)
                h3 = model.layer3(h2)  # (1, 256, H/16, W/16)
                t2 = f_nn.interpolate(
                    h2, size=(self.grid_size, self.grid_size), mode="bilinear", align_corners=False
                )
                t3 = f_nn.interpolate(
                    h3, size=(self.grid_size, self.grid_size), mode="bilinear", align_corners=False
                )
                merged = torch.cat([t2, t3], dim=1)  # (1, 384, G, G)
            else:
                feats = model.features
                h = x
                t_a = None
                t_b = None
                for idx, layer in enumerate(feats):
                    h = layer(h)
                    if idx == 3:  # mid-low stage (24 ch)
                        t_a = f_nn.interpolate(
                            h,
                            size=(self.grid_size, self.grid_size),
                            mode="bilinear",
                            align_corners=False,
                        )
                    elif idx == 8:  # mid-high stage (48 ch)
                        t_b = f_nn.interpolate(
                            h,
                            size=(self.grid_size, self.grid_size),
                            mode="bilinear",
                            align_corners=False,
                        )
                merged = torch.cat([t_a, t_b], dim=1)  # (1, 72, G, G)

            hwc = merged.squeeze(0).permute(1, 2, 0).detach().cpu().numpy().astype(np.float32)

        raw_dim = hwc.shape[2]
        proj = _backbone_cache.get_projection(self.name, raw_dim, self.feature_dim)
        projected = hwc @ proj  # (G, G, feature_dim)
        if projected.shape != (self.grid_size, self.grid_size, self.feature_dim):
            raise ValueError(
                f"Unexpected neural feature shape {projected.shape}; expected "
                f"({self.grid_size}, {self.grid_size}, {self.feature_dim})."
            )
        if not np.all(np.isfinite(projected)):
            raise ValueError(f"Neural extractor '{self.name}' produced NaN or Inf values.")
        return projected.astype(np.float32)


def _weights_cached(name: str) -> bool:
    settings = get_settings()
    ckpt_dir = settings.root / ".cache" / "torch" / "hub" / "checkpoints"
    if not ckpt_dir.is_dir():
        return False
    prefix = "resnet18" if name == "resnet18_v1" else "mobilenet_v3_small"
    return any(p.name.startswith(prefix) for p in ckpt_dir.iterdir() if p.is_file())


def list_extractors() -> list[dict[str, Any]]:
    torch_ok = importlib.util.find_spec("torch") is not None
    tv_ok = importlib.util.find_spec("torchvision") is not None
    neural_ok = torch_ok and tv_ok
    device = get_settings().device
    if device == "auto":
        device = "cpu"
        # Avoid importing torch/torchvision on cold metadata probes (DEF-017).
        loaded_torch = sys.modules.get("torch")
        if neural_ok and loaded_torch is not None:
            try:
                if loaded_torch.cuda.is_available():
                    device = "cuda"
            except Exception:  # noqa: BLE001
                device = "cpu"

    return [
        {
            "name": "multiscale_texture_v1",
            "display_name": "Multi-Scale Texture (Handcrafted Baseline)",
            "kind": "handcrafted",
            "available": True,
            "feature_dim": 20,
            "device": "cpu",
            "weights_cached": True,
            "notes": "Zero-download, deterministic CIE Lab + Sobel + Laplacian patch descriptors.",
        },
        {
            "name": "resnet18_v1",
            "display_name": "ResNet18 Multi-Scale (Pretrained CNN, 64-d proj)",
            "kind": "neural",
            "available": neural_ok,
            "feature_dim": 64,
            "device": device if neural_ok else "unavailable",
            "weights_cached": _weights_cached("resnet18_v1"),
            "notes": "ImageNet ResNet18 layer2+layer3 projected 384->64 dims (~45 MB weights in .cache/torch).",
        },
        {
            "name": "mobilenet_v3_small_v1",
            "display_name": "MobileNetV3-Small Multi-Scale (Pretrained CNN, 64-d proj)",
            "kind": "neural",
            "available": neural_ok,
            "feature_dim": 64,
            "device": device if neural_ok else "unavailable",
            "weights_cached": _weights_cached("mobilenet_v3_small_v1"),
            "notes": "Lightweight ImageNet MobileNetV3-Small stages projected 72->64 dims (~10 MB weights).",
        },
    ]


def unload_feature_extractors() -> None:
    _backbone_cache.unload()


def feature_cache_status() -> dict[str, Any]:
    return _backbone_cache.status()


def get_feature_extractor(
    name: str = "multiscale_texture_v1",
    grid_size: int = 16,
    device: str | None = None,
) -> FeatureExtractor:
    """Factory returning a configured feature extractor by name."""
    if name == "multiscale_texture_v1":
        return MultiScaleTextureExtractor(grid_size=grid_size)
    if name in ("resnet18_v1", "mobilenet_v3_small_v1"):
        req_device = device or get_settings().device
        return TorchCNNExtractor(name=name, grid_size=grid_size, requested_device=req_device)
    raise ValueError(
        f"Unsupported feature extractor '{name}'. "
        "Supported: multiscale_texture_v1, resnet18_v1, mobilenet_v3_small_v1."
    )
