"""Regression tests for Phase 20 (DEF-017): cold-start extractor listing without importing torch."""

from __future__ import annotations

import json
import subprocess
import sys


def test_list_extractors_does_not_import_torch_or_torchvision():
    code = (
        "import json, sys, time; "
        "from aegis.engines.features import list_extractors; "
        "t0 = time.perf_counter(); "
        "items = list_extractors(); "
        "elapsed_ms = (time.perf_counter() - t0) * 1000.0; "
        "print(json.dumps({"
        "'torch_loaded': 'torch' in sys.modules, "
        "'tv_loaded': 'torchvision' in sys.modules, "
        "'elapsed_ms': round(elapsed_ms, 2), "
        "'names': [x['name'] for x in items], "
        "'items': items"
        "}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    payload = json.loads(proc.stdout.strip())
    assert payload["torch_loaded"] is False
    assert payload["tv_loaded"] is False
    assert payload["names"] == [
        "multiscale_texture_v1",
        "resnet18_v1",
        "mobilenet_v3_small_v1",
    ]
    assert payload["elapsed_ms"] < 500.0
    for item in payload["items"]:
        for key in (
            "name",
            "display_name",
            "kind",
            "available",
            "feature_dim",
            "device",
            "weights_cached",
            "notes",
        ):
            assert key in item
