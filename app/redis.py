import logging

import redis.asyncio as aioredis
import fakeredis.aioredis

from app.config import settings

logger = logging.getLogger(__name__)

pool: aioredis.ConnectionPool | None = None
client: aioredis.Redis | None = None


async def init_redis() -> aioredis.Redis:
    global pool, client
    try:
        pool = aioredis.ConnectionPool.from_url(
            settings.redis_url,
            max_connections=settings.redis_max_connections,
            socket_timeout=2,
            socket_connect_timeout=2,
            retry_on_timeout=True,
            health_check_interval=30,
        )
        real_client = aioredis.Redis(connection_pool=pool)
        await real_client.ping()
        client = real_client
        logger.info("Connected to Redis at %s", settings.redis_url)
    except Exception:
        logger.warning("Redis unavailable — using in-memory fake Redis")
        client = fakeredis.aioredis.FakeRedis()
    return client


async def close_redis():
    global client, pool
    if client:
        await client.aclose()
        client = None
    if pool:
        await pool.aclose()
        pool = None


def get_redis() -> aioredis.Redis:
    if client is None:
        raise RuntimeError("Redis not initialized")
    return client
