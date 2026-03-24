from fastapi import APIRouter

from app.redis import get_redis

router = APIRouter(tags=["system"])


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/health/ready")
async def readiness():
    try:
        redis = get_redis()
        await redis.ping()
        redis_ok = True
    except Exception:
        redis_ok = False

    ready = redis_ok
    return {
        "ready": ready,
        "redis": "ok" if redis_ok else "unavailable",
    }
