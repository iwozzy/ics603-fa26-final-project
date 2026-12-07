from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

MAX_PHOTO_BYTES = 15 * 1024 * 1024

ImageFormat = Literal["jpeg", "png", "webp", "heic"]

MEDIA_TYPES: Mapping[ImageFormat, str] = {
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
    "heic": "image/heic",
}

_HEIC_BRANDS = frozenset({b"heic", b"heix", b"mif1", b"msf1", b"heim", b"heis"})


@dataclass(frozen=True)
class MoviePhoto:
    # Image bytes never appear in reprs, logs or span attributes.
    data: bytes = field(repr=False)
    media_type: str


def detect_image_format(data: bytes) -> ImageFormat | None:
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in _HEIC_BRANDS:
        return "heic"
    return None
