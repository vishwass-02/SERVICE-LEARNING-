"""Server-side image validation (SRS Phase 3: image validation, NFR-12 privacy).

Never trust the client: decode with Pillow, enforce type and size, re-encode to a clean JPEG.
Re-encoding drops EXIF, including GPS location embedded by phone cameras.
"""
from dataclasses import dataclass
import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import get_settings
from app.errors import ApiError

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
Image.MAX_IMAGE_PIXELS = 40_000_000           # decompression-bomb guard (~40 MP)


@dataclass
class CleanImage:
    jpeg: bytes
    thumb: bytes
    image: Image.Image   # RGB, long edge <= stored_image_edge — what the classifier sees


def clean_image(raw: bytes) -> CleanImage:
    s = get_settings()
    if len(raw) == 0:
        raise ApiError(400, "IMAGE_EMPTY", "No image received")
    if len(raw) > s.max_upload_bytes:
        raise ApiError(413, "IMAGE_TOO_LARGE", f"Image must be under {s.max_upload_bytes // (1024 * 1024)} MB")
    try:
        img = Image.open(io.BytesIO(raw))
        fmt = img.format
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
        raise ApiError(400, "IMAGE_INVALID", "File is not a readable image") from e
    if fmt not in ALLOWED_FORMATS:
        raise ApiError(415, "IMAGE_UNSUPPORTED", "Use a JPEG, PNG or WebP photo")

    img = ImageOps.exif_transpose(img).convert("RGB")
    if min(img.size) < s.min_image_edge:
        raise ApiError(400, "IMAGE_TOO_SMALL", "Photo is too small. Move closer to the leaf.")

    img.thumbnail((s.stored_image_edge, s.stored_image_edge))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85, optimize=True)
    thumb_img = img.copy()
    thumb_img.thumbnail((240, 240))
    tbuf = io.BytesIO()
    thumb_img.save(tbuf, "JPEG", quality=70)
    return CleanImage(jpeg=buf.getvalue(), thumb=tbuf.getvalue(), image=img)
