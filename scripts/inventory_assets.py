"""Generate a machine-verifiable SHA-256 inventory of AEGIS models, manifests, and cached weights."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_inventory(aegis_root: Path) -> dict[str, Any]:
    targets = [
        ("models", aegis_root / "data" / "models", "*"),
        ("manifests", aegis_root / "data" / "datasets", "manifest*.json"),
        ("weights", aegis_root / ".cache" / "torch" / "hub" / "checkpoints", "*.pth"),
        ("backups", aegis_root / ".cache" / "backups", "*.zip"),
    ]
    entries: list[dict[str, Any]] = []
    for category, base, pattern in targets:
        if not base.is_dir():
            continue
        iterator = base.rglob(pattern) if category == "manifests" else base.glob(pattern)
        for p in sorted(iterator):
            if not p.is_file():
                continue
            rel = str(p.relative_to(aegis_root)).replace("\\", "/")
            sz = p.stat().st_size
            # Skip hashing multi-GB incomplete archives to keep inventory fast & safe
            digest = _sha256(p) if sz < 256 * 1024 * 1024 else "skipped_large_file"
            entries.append(
                {
                    "category": category,
                    "rel_path": rel,
                    "size_bytes": sz,
                    "sha256": digest,
                }
            )
    return {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "root": str(aegis_root),
        "entry_count": len(entries),
        "entries": entries,
    }


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    inv = build_inventory(root)
    out = root / "reports" / "assets" / "phase26_asset_inventory.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(inv, indent=2), encoding="utf-8")
    print(f"Wrote {inv['entry_count']} entries to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
