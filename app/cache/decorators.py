"""Caching decorators for Redis-backed response caching."""

import hashlib
import json
import functools
from typing import Any

from app.redis import get_redis


def _serialize(data: Any) -> str:
    return json.dumps(data, default=str)


def _deserialize(data: str) -> Any:
    return json.loads(data)


def cached(key_fn, ttl: int = 30):
    """Decorator to cache function results in Redis.

    Args:
        key_fn: Callable that receives the same args as the decorated function
                and returns the cache key string.
        ttl: Time-to-live in seconds.
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            redis = get_redis()
            cache_key = key_fn(*args, **kwargs)

            # Try cache first
            cached_data = await redis.get(cache_key)
            if cached_data is not None:
                return _deserialize(cached_data)

            # Cache miss — call function
            result = await func(*args, **kwargs)
            await redis.set(cache_key, _serialize(result), ex=ttl)
            return result

        wrapper._cache_key_fn = key_fn
        return wrapper
    return decorator


async def invalidate_key(key: str):
    """Delete a specific cache key."""
    redis = get_redis()
    await redis.delete(key)


async def invalidate_pattern(pattern: str):
    """Delete all keys matching a pattern using SCAN (non-blocking)."""
    redis = get_redis()
    cursor = 0
    while True:
        cursor, keys = await redis.scan(cursor=cursor, match=pattern, count=100)
        if keys:
            await redis.delete(*keys)
        if cursor == 0:
            break


def compute_etag(data: Any) -> str:
    """Compute an ETag from serialized data."""
    serialized = _serialize(data) if not isinstance(data, str) else data
    return hashlib.md5(serialized.encode()).hexdigest()
