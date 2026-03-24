"""ETag utilities for conditional HTTP responses."""

from fastapi import Request, Response

from app.cache.decorators import compute_etag


def check_etag(request: Request, data) -> str | None:
    """Check If-None-Match header against computed ETag.

    Returns the ETag string. If the ETag matches, the caller should return 304.
    """
    etag = compute_etag(data)
    if_none_match = request.headers.get("if-none-match")
    if if_none_match and if_none_match.strip('"') == etag:
        return None  # Signal: return 304
    return etag


def set_etag_headers(response: Response, etag: str):
    """Set ETag and Cache-Control headers on a response."""
    response.headers["ETag"] = f'"{etag}"'
    response.headers["Cache-Control"] = "private, max-age=0, must-revalidate"
    response.headers["Vary"] = "Authorization"
