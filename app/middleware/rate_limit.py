"""Rate limiting middleware using SlowAPI with Redis backend."""

from slowapi import Limiter
from slowapi.util import get_remote_address


def _key_func(request):
    """Rate limit by agent_id if authenticated, else by IP."""
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        # Use a hash of the key as the rate limit identifier
        from app.utils.security import fast_hash
        return fast_hash(auth[7:])
    return get_remote_address(request)


limiter = Limiter(key_func=_key_func, storage_uri="memory://")
