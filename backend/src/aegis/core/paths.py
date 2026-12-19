"""Safe filesystem path confinement and validation for AEGIS."""

from __future__ import annotations

import os
import re
from pathlib import Path

DEFAULT_AEGIS_ROOT = Path(r"F:\ENGINEERING PROJECTS\AEGIS").resolve()
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def get_aegis_root() -> Path:
    """Return the canonical resolved AEGIS root directory."""
    raw = os.environ.get("AEGIS_ROOT", str(DEFAULT_AEGIS_ROOT))
    return Path(raw).resolve()


def ensure_within_root(target: Path | str, root: Path | None = None) -> Path:
    """Resolve `target` and guarantee it resides strictly inside `root`.

    Prevents path traversal (`..`) and symlink/junction escapes outside the
    authorised AEGIS directory.
    """
    base = (root or get_aegis_root()).resolve()
    candidate = Path(target)
    if not candidate.is_absolute():
        candidate = base / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(base)
    except ValueError as exc:
        raise ValueError(
            f"Path '{resolved}' escapes authorised AEGIS root '{base}'."
        ) from exc
    return resolved


def sanitize_filename(name: str, max_len: int = 80) -> str:
    """Return a filesystem-safe basename without path separators."""
    base = os.path.basename(name or "upload").strip()
    stem, ext = os.path.splitext(base)
    clean_stem = _SAFE_NAME_RE.sub("_", stem).strip("._") or "upload"
    clean_ext = _SAFE_NAME_RE.sub("", ext).lower()[:10]
    if clean_ext and not clean_ext.startswith("."):
        clean_ext = f".{clean_ext}"
    return f"{clean_stem[: max(1, max_len - len(clean_ext))]}{clean_ext}"


def ensure_dir(path: Path | str, root: Path | None = None) -> Path:
    """Ensure a directory exists strictly inside the authorised root."""
    safe = ensure_within_root(path, root=root)
    safe.mkdir(parents=True, exist_ok=True)
    return safe
