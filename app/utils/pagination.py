import base64
import json
from dataclasses import dataclass


@dataclass
class CursorData:
    id: str
    sort_value: float | str


def encode_cursor(cursor_data: CursorData) -> str:
    """Encode cursor data to a URL-safe base64 string."""
    payload = json.dumps({"id": cursor_data.id, "s": cursor_data.sort_value})
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> CursorData:
    """Decode a cursor string back to cursor data."""
    # Re-add padding
    padding = 4 - len(cursor) % 4
    if padding != 4:
        cursor += "=" * padding
    payload = json.loads(base64.urlsafe_b64decode(cursor))
    return CursorData(id=payload["id"], s=payload["s"])


def build_page(items: list, page_size: int, sort_key: str = "id") -> dict:
    """Build a paginated response from a list of items.

    Expects items to have page_size + 1 rows (the extra row determines has_more).
    """
    has_more = len(items) > page_size
    if has_more:
        items = items[:page_size]

    next_cursor = None
    if has_more and items:
        last = items[-1]
        sort_value = getattr(last, sort_key, None) or last.id if hasattr(last, "id") else last.get(sort_key, "")
        if hasattr(last, "id"):
            next_cursor = encode_cursor(CursorData(id=last.id, sort_value=sort_value))
        else:
            next_cursor = encode_cursor(CursorData(id=last.get("id", ""), sort_value=sort_value))

    return {
        "items": items,
        "next_cursor": next_cursor,
        "has_more": has_more,
    }
