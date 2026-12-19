"""Section 10 — Image Ingestion Engine.

Validates uploaded static images strictly by content (not filename extension),
protects against decompression bombs, enforces size/dimension/pixel limits,
handles EXIF orientation, computes SHA-256 hashes, and preserves untouched
originals inside the authorised AEGIS uploads directory.
"""

from __future__ import annotations

import hashlib
import io
import uuid
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

from aegis.core.config import Settings
from aegis.core.paths import ensure_within_root, sanitize_filename

ALLOWED_FORMATS = {"JPEG", "PNG", "BMP", "TIFF", "WEBP"}
FORMAT_TO_MIME = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "BMP": "image/bmp",
    "TIFF": "image/tiff",
    "WEBP": "image/webp",
}
FORMAT_TO_EXT = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "BMP": ".bmp",
    "TIFF": ".tiff",
    "WEBP": ".webp",
}


class IngestionError(ValueError):
    """Raised when an uploaded image violates safety or format constraints."""


@dataclass(frozen=True)
class IngestedImage:
    inspection_id: str
    original_filename: str
    stored_filename: str
    stored_path: Path
    rel_path: str
    image_format: str
    content_type: str
    image_hash: str
    width: int
    height: int
    channels: int
    mode: str
    file_size_bytes: int
    exif_transposed: bool
    rgb_array: np.ndarray  # H x W x 3 uint8 (EXIF-normalized, alpha composited onto neutral gray)


def decode_and_validate_image(
    raw_bytes: bytes,
    filename: str,
    settings: Settings,
) -> tuple[dict, np.ndarray]:
    """Validate raw image bytes and return metadata + RGB uint8 numpy array."""
    if not raw_bytes:
        raise IngestionError("Uploaded file is empty.")

    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise IngestionError(
            f"File size ({len(raw_bytes) / (1024 * 1024):.2f} MB) exceeds limit ({settings.max_upload_mb} MB)."
        )

    # Guard against decompression bombs before decoding pixels.
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ALLOWED_FORMATS:
                raise IngestionError(
                    f"Unsupported image format '{fmt or 'unknown'}'. "
                    f"Allowed formats: {', '.join(sorted(ALLOWED_FORMATS))}."
                )

            w, h = img.size
            if w < settings.min_image_dim or h < settings.min_image_dim:
                raise IngestionError(
                    f"Image dimensions ({w}x{h}) are below minimum ({settings.min_image_dim}x{settings.min_image_dim})."
                )
            if w > settings.max_image_dim or h > settings.max_image_dim:
                raise IngestionError(
                    f"Image dimensions ({w}x{h}) exceed maximum ({settings.max_image_dim}x{settings.max_image_dim})."
                )
            if (w * h) > settings.max_image_pixels:
                raise IngestionError(
                    f"Image pixel count ({w * h:,}) exceeds maximum ({settings.max_image_pixels:,})."
                )

            # Force full structural decode to catch truncated/corrupted payloads.
            img.load()

            orig_orientation = img.getexif().get(274, 1) if hasattr(img, "getexif") else 1
            transposed = orig_orientation not in (None, 1)
            img = ImageOps.exif_transpose(img)
            w, h = img.size
            mode = img.mode

            # Handle alpha channels cleanly by compositing onto neutral mid-gray.
            if mode in ("RGBA", "LA") or (mode == "P" and "transparency" in img.info):
                rgba = img.convert("RGBA")
                bg = Image.new("RGBA", rgba.size, (128, 128, 128, 255))
                rgb = Image.alpha_composite(bg, rgba).convert("RGB")
            elif mode == "L":
                rgb = img.convert("RGB")
            elif mode == "I;16" or mode == "I":
                arr16 = np.array(img, dtype=np.float32)
                mn, mx = float(arr16.min()), float(arr16.max())
                norm = ((arr16 - mn) / (mx - mn) * 255.0) if mx > mn else np.zeros_like(arr16)
                gray = np.clip(norm, 0, 255).astype(np.uint8)
                rgb = Image.fromarray(gray, mode="L").convert("RGB")
            else:
                rgb = img.convert("RGB")

            rgb_array = np.asarray(rgb, dtype=np.uint8)
            if rgb_array.ndim != 3 or rgb_array.shape[2] != 3:
                raise IngestionError(f"Unexpected decoded image shape: {rgb_array.shape}")

            meta = {
                "image_format": fmt,
                "content_type": FORMAT_TO_MIME[fmt],
                "ext": FORMAT_TO_EXT[fmt],
                "width": w,
                "height": h,
                "channels": 3,
                "mode": mode,
                "exif_transposed": bool(transposed),
                "file_size_bytes": len(raw_bytes),
                "image_hash": hashlib.sha256(raw_bytes).hexdigest(),
                "original_filename": sanitize_filename(filename),
            }
            return meta, rgb_array

    except Image.DecompressionBombError as exc:
        raise IngestionError("Image rejected: potential decompression bomb.") from exc
    except UnidentifiedImageError as exc:
        raise IngestionError(
            "Invalid or corrupted image file: unrecognized or unsupported image payload."
        ) from exc
    except (OSError, SyntaxError) as exc:
        raise IngestionError(f"Invalid or corrupted image file: {exc}") from exc


def ingest_image(raw_bytes: bytes, filename: str, settings: Settings) -> IngestedImage:
    """Validate and persist an untouched original image inside `data/uploads`."""
    meta, rgb_array = decode_and_validate_image(raw_bytes, filename, settings)
    inspection_id = uuid.uuid4().hex
    stored_filename = f"{inspection_id}{meta['ext']}"
    stored_path = ensure_within_root(settings.uploads_dir / stored_filename, root=settings.root)
    stored_path.write_bytes(raw_bytes)
    rel_path = stored_path.relative_to(settings.data_dir).as_posix()

    return IngestedImage(
        inspection_id=inspection_id,
        original_filename=meta["original_filename"],
        stored_filename=stored_filename,
        stored_path=stored_path,
        rel_path=rel_path,
        image_format=meta["image_format"],
        content_type=meta["content_type"],
        image_hash=meta["image_hash"],
        width=meta["width"],
        height=meta["height"],
        channels=meta["channels"],
        mode=meta["mode"],
        file_size_bytes=meta["file_size_bytes"],
        exif_transposed=meta["exif_transposed"],
        rgb_array=rgb_array,
    )
