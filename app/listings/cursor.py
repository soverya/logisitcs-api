"""Opaque keyset cursor for listing search.

The cursor records the last row of a page as (sort key, id) together with the sort and
direction it belongs to, so the next page can start strictly after it. Clients treat it as
an opaque string.
"""

import base64
import binascii
import json
import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.listings.schemas import SortDirection, SortField

type SortKey = date | datetime | int


class InvalidCursor(ValueError):
    pass


@dataclass(frozen=True)
class Cursor:
    sort: SortField
    direction: SortDirection
    key: SortKey
    id: uuid.UUID


def _encode_key(key: SortKey) -> Any:
    return key if isinstance(key, int) else key.isoformat()


def _decode_key(sort: SortField, raw: Any) -> SortKey:
    match sort:
        case SortField.PICKUP_FROM:
            return date.fromisoformat(raw)
        case SortField.CREATED_AT:
            return datetime.fromisoformat(raw)
        case SortField.PRICE_MINOR:
            if isinstance(raw, bool) or not isinstance(raw, int):
                raise TypeError("price key must be an integer")
            return raw


def encode_cursor(cursor: Cursor) -> str:
    body = {
        "s": cursor.sort.value,
        "d": cursor.direction.value,
        "k": _encode_key(cursor.key),
        "i": str(cursor.id),
    }
    raw = json.dumps(body, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def decode_cursor(token: str) -> Cursor:
    try:
        padded = token + "=" * (-len(token) % 4)
        body = json.loads(base64.urlsafe_b64decode(padded))
        sort = SortField(body["s"])
        return Cursor(
            sort=sort,
            direction=SortDirection(body["d"]),
            key=_decode_key(sort, body["k"]),
            id=uuid.UUID(body["i"]),
        )
    except (binascii.Error, ValueError, KeyError, TypeError) as exc:
        raise InvalidCursor("Invalid cursor.") from exc
