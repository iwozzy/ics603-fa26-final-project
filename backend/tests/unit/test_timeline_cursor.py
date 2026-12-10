import base64
import hashlib
import json
from datetime import date
from typing import cast
from uuid import UUID

import pytest

from lumiere.adapters.inbound.http.timeline_cursor import Base64TimelineCursorCodec
from lumiere.domain.errors import TimelineFailed
from lumiere.domain.timeline import TimelineCursor

PROFILE = UUID(int=1)
DAY = date(2024, 2, 29)


def wire(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def payload(token: str) -> dict[str, object]:
    return cast(
        dict[str, object],
        json.loads(base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))),
    )


@pytest.mark.parametrize(
    "cursor,fields",
    [
        (TimelineCursor("row", DAY, 1), {"v", "kind", "date", "id", "scope"}),
        (
            TimelineCursor("row", date.min, 9007199254740991),
            {"v", "kind", "date", "id", "scope"},
        ),
        (TimelineCursor("future_boundary", DAY), {"v", "kind", "date", "scope"}),
    ],
)
def test_roundtrip_is_deterministic_and_uses_exact_fields(
    cursor: TimelineCursor, fields: set[str]
) -> None:
    codec = Base64TimelineCursorCodec()
    token = codec.encode(cursor, PROFILE, None)
    decoded = payload(token)

    assert token == Base64TimelineCursorCodec().encode(cursor, PROFILE, None)
    assert "=" not in token and len(token.encode("ascii")) <= 1024
    assert set(decoded) == fields
    assert (decoded["v"], decoded["kind"], decoded["date"]) == (
        2,
        cursor.kind,
        cursor.release_date.isoformat(),
    )
    assert codec.decode(token, PROFILE, None) == cursor


@pytest.mark.parametrize(
    "changes",
    [
        {"v": 0},
        {"v": 1},
        {"v": 3},
        {"v": True},
        {"v": 2.0},
        {"kind": "other"},
        {"kind": "future_boundary"},
        {"kind": []},
        {"date": 20240229},
        {"date": "2024-2-29"},
        {"date": "20240229"},
        {"date": "2024-W09-4"},
        {"date": "2023-02-29"},
        {"date": "2024-02-29T00:00:00"},
        {"id": 0},
        {"id": -1},
        {"id": True},
        {"id": 1.0},
        {"id": "1"},
        {"id": 9007199254740992},
        {"id": None},
        {"extra": None},
        {"scope": "changed"},
    ],
)
def test_cursor_decode_rejects_noncanonical_fields(changes: dict[str, object]) -> None:
    codec = Base64TimelineCursorCodec()
    fields = payload(codec.encode(TimelineCursor("row", DAY, 1), PROFILE, None))

    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        codec.decode(wire(json.dumps(fields | changes).encode()), PROFILE, None)


@pytest.mark.parametrize("missing_field", ["v", "kind", "date", "id", "scope"])
def test_cursor_decode_requires_every_row_field(missing_field: str) -> None:
    codec = Base64TimelineCursorCodec()
    fields = payload(codec.encode(TimelineCursor("row", DAY, 1), PROFILE, None))
    del fields[missing_field]

    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        codec.decode(wire(json.dumps(fields).encode()), PROFILE, None)


@pytest.mark.parametrize(
    "token",
    [
        "",
        "a",
        "ab=c",
        "abc+",
        "abc/",
        "å",
        "AAAA ",
        "A" * 1025,
        wire(b"[]"),
        wire(b"null"),
        wire(b"\xff"),
        wire(b'{"v":2,"v":2}'),
    ],
)
def test_cursor_decode_rejects_malformed_or_oversize_input(token: str) -> None:
    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        Base64TimelineCursorCodec().decode(token, PROFILE, None)


def test_cursor_decode_enforces_1024_character_bound_on_valid_payload() -> None:
    codec = Base64TimelineCursorCodec()
    cursor = TimelineCursor("row", DAY, 1)
    raw = base64.urlsafe_b64decode(codec.encode(cursor, PROFILE, None) + "===")
    largest = wire(raw.ljust(768))
    assert len(largest) == 1024
    assert codec.decode(largest, PROFILE, None) == cursor

    oversized = wire(raw.ljust(769))
    assert len(oversized) > 1024
    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        codec.decode(oversized, PROFILE, None)


def test_cursor_decode_rejects_duplicate_key_with_otherwise_valid_fields() -> None:
    codec = Base64TimelineCursorCodec()
    token = codec.encode(TimelineCursor("row", DAY, 1), PROFILE, None)
    raw = base64.urlsafe_b64decode(token + "===")

    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        codec.decode(wire(raw[:-1] + b',"v":2}'), PROFILE, None)


def test_cursor_decode_rejects_foreign_profile() -> None:
    codec = Base64TimelineCursorCodec()
    token = codec.encode(TimelineCursor("row", DAY, 1), PROFILE, None)

    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        codec.decode(token, UUID(int=2), None)


def v2_scope(profile_id: UUID, query: str | None) -> str:
    suffix = b"\x00" if query is None else b"\x01" + query.encode("utf-8")
    return hashlib.sha256(
        b"lumiere:timeline:v2:" + profile_id.bytes + suffix
    ).hexdigest()


def test_scope_is_v2_hash_of_profile_and_explicit_null() -> None:
    token = Base64TimelineCursorCodec().encode(
        TimelineCursor("row", DAY, 1), PROFILE, None
    )
    decoded = payload(token)
    assert decoded["v"] == 2
    assert decoded["scope"] == v2_scope(PROFILE, None)
    assert decoded["scope"] == (
        hashlib.sha256(b"lumiere:timeline:v2:" + PROFILE.bytes + b"\x00").hexdigest()
    )


def test_query_scope_is_v2_hash_of_profile_and_query() -> None:
    token = Base64TimelineCursorCodec().encode(
        TimelineCursor("row", DAY, 1), PROFILE, "alien"
    )
    assert payload(token)["scope"] == (
        hashlib.sha256(
            b"lumiere:timeline:v2:" + PROFILE.bytes + b"\x01alien"
        ).hexdigest()
    )


@pytest.mark.parametrize(
    ("issued_for", "used_with"),
    [("alien", "Alien"), ("alien", None), (None, "alien"), ("", None)],
)
def test_query_scoped_cursor_rejects_other_query_and_no_query(
    issued_for: str | None, used_with: str | None
) -> None:
    codec = Base64TimelineCursorCodec()
    token = codec.encode(TimelineCursor("row", DAY, 1), PROFILE, issued_for)
    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        codec.decode(token, PROFILE, used_with)


@pytest.mark.parametrize(
    "cursor", [TimelineCursor("row", DAY, 7), TimelineCursor("future_boundary", DAY)]
)
def test_non_ascii_and_url_special_query_roundtrips(cursor: TimelineCursor) -> None:
    query = "città & #1 + 100% 🎬"
    codec = Base64TimelineCursorCodec()
    token = codec.encode(cursor, PROFILE, query)
    assert payload(token)["scope"] == v2_scope(PROFILE, query)
    assert codec.decode(token, PROFILE, query) == cursor


def test_v1_token_is_rejected() -> None:
    v1_scope = hashlib.sha256(b"lumiere:timeline:v1:" + PROFILE.bytes).hexdigest()
    token = wire(
        json.dumps(
            {
                "v": 1,
                "kind": "row",
                "date": DAY.isoformat(),
                "scope": v1_scope,
                "id": 1,
            },
            separators=(",", ":"),
        ).encode()
    )
    with pytest.raises(TimelineFailed, match="invalid_cursor"):
        Base64TimelineCursorCodec().decode(token, PROFILE, None)


def test_cursor_never_contains_query_text() -> None:
    query = "a pilot trains a team"
    token = Base64TimelineCursorCodec().encode(
        TimelineCursor("row", DAY, 1), PROFILE, query
    )
    decoded = payload(token)
    assert set(decoded) == {"v", "kind", "date", "id", "scope"}
    assert all(query not in str(value) for value in decoded.values())
    assert "pilot" not in base64.urlsafe_b64decode(token + "===").decode()
