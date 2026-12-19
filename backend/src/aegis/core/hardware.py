"""Hardware capability detection and memory telemetry."""

from __future__ import annotations

import logging
import os
import platform
import shutil
from typing import Any

import psutil

from aegis.core.paths import get_aegis_root

logger = logging.getLogger(__name__)


def probe_hardware() -> dict[str, Any]:
    """Inspect CPU, RAM, storage, and optional GPU availability without heavy imports."""
    vm = psutil.virtual_memory()
    root = get_aegis_root()
    disk = shutil.disk_usage(root if root.exists() else Path_fallback(root))

    gpu_info: dict[str, Any] = {"available": False, "device": "cpu", "name": None, "vram_mb": None}
    try:
        import torch  # optional dependency

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            gpu_info = {
                "available": True,
                "device": "cuda",
                "name": props.name,
                "vram_mb": round(props.total_memory / (1024 * 1024)),
            }
    except Exception as exc:  # noqa: BLE001
        logger.debug("Optional CUDA probe unavailable: %s", exc)

    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_count_physical": psutil.cpu_count(logical=False) or os.cpu_count(),
        "cpu_count_logical": psutil.cpu_count(logical=True) or os.cpu_count(),
        "ram_total_gb": round(vm.total / (1024**3), 2),
        "ram_available_gb": round(vm.available / (1024**3), 2),
        "ram_percent_used": vm.percent,
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "disk_total_gb": round(disk.total / (1024**3), 2),
        "gpu": gpu_info,
        "recommended_device": "cuda" if gpu_info["available"] else "cpu",
        "low_memory_mode": (vm.available / (1024**3)) < 2.5,
    }


def Path_fallback(path):
    return path.anchor or "."
