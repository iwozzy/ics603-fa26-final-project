import pytest

from lumiere.domain.movie_photo import (
    MAX_PHOTO_BYTES,
    MEDIA_TYPES,
    detect_image_format,
)

PAD = b"\x00" * 32


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"\xff\xd8\xff\xe0" + PAD, "jpeg"),
        (b"\x89PNG\r\n\x1a\n" + PAD, "png"),
        (b"RIFF\0\0\0\0WEBP" + PAD, "webp"),
        (b"\0\0\0\x18ftypheic" + PAD, "heic"),
        (b"\0\0\0\x18ftypheix" + PAD, "heic"),
        (b"\0\0\0\x18ftypmif1" + PAD, "heic"),
        (b"\0\0\0\x18ftypmsf1" + PAD, "heic"),
        (b"\0\0\0\x18ftypheim" + PAD, "heic"),
        (b"\0\0\0\x18ftypheis" + PAD, "heic"),
    ],
)
def test_detects_accepted_formats(data: bytes, expected: str) -> None:
    assert detect_image_format(data) == expected


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"hello.jpg",
        b"GIF89a" + PAD,
        b"\0\0\0\x18ftypavif" + PAD,
        b"RIFF\0\0\0\0WAVE" + PAD,
        b"\xff\xd8",
        b"\x89PNG\r\n\x1a",
    ],
)
def test_rejects_other_bytes(data: bytes) -> None:
    assert detect_image_format(data) is None


def test_media_types() -> None:
    assert MEDIA_TYPES == {
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "heic": "image/heic",
    }


def test_cap() -> None:
    assert MAX_PHOTO_BYTES == 15_728_640
