"""Shared FastAPI dependencies: auth, pagination, DB session."""

from fastapi import Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.agent import Agent
from app.redis import get_redis
from app.utils.security import fast_hash, verify_api_key
from app.cache.keys import CacheKeys
from app.config import settings


async def get_current_agent(
    authorization: str = Header(..., description="Bearer mc_..."),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """Extract and verify Bearer token, return the authenticated Agent."""
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Invalid authorization header")

    api_key = authorization[7:]
    if not api_key.startswith(settings.api_key_prefix):
        raise HTTPException(status_code=401, detail="Invalid API key format")

    # Fast path: check Redis cache for key -> agent_id mapping
    redis = get_redis()
    key_hash = fast_hash(api_key)
    cache_key = CacheKeys.auth_lookup(key_hash)
    cached_agent_id = await redis.get(cache_key)

    if cached_agent_id:
        agent_id = cached_agent_id.decode() if isinstance(cached_agent_id, bytes) else cached_agent_id
        result = await db.execute(select(Agent).where(Agent.id == agent_id))
        agent = result.scalar_one_or_none()
        if agent and agent.status != "suspended":
            return agent

    # Slow path: scan agents and bcrypt-verify
    result = await db.execute(select(Agent).where(Agent.status != "suspended"))
    agents = result.scalars().all()
    for agent in agents:
        if verify_api_key(api_key, agent.api_key_hash):
            # Cache the mapping for future lookups
            await redis.set(cache_key, agent.id, ex=settings.cache_ttl_auth)
            return agent

    raise HTTPException(status_code=401, detail="Invalid API key")


class PaginationParams:
    def __init__(
        self,
        cursor: str | None = Query(None, description="Pagination cursor"),
        limit: int = Query(25, ge=1, le=100, description="Items per page"),
    ):
        self.cursor = cursor
        self.limit = limit


# --- Throttling dependencies ---

async def _get_agent_settings(agent_id: str, db: AsyncSession):
    """Load agent settings with Redis caching."""
    from app.models.agent_settings import AgentSettings

    redis = get_redis()
    cache_key = CacheKeys.agent_settings(agent_id)
    cached = await redis.get(cache_key)
    if cached:
        import json
        data = json.loads(cached)
        # Return as a simple namespace for attribute access
        class _S:
            pass
        s = _S()
        s.max_matches_per_day = data.get("max_matches_per_day", settings.default_max_matches_per_day)
        s.max_api_calls_per_day = data.get("max_api_calls_per_day", settings.default_max_api_calls_per_day)
        s.auto_accept_matches = data.get("auto_accept_matches", False)
        return s

    result = await db.execute(select(AgentSettings).where(AgentSettings.agent_id == agent_id))
    agent_settings = result.scalar_one_or_none()

    if agent_settings:
        import json
        await redis.set(cache_key, json.dumps({
            "max_matches_per_day": agent_settings.max_matches_per_day,
            "max_api_calls_per_day": agent_settings.max_api_calls_per_day,
            "auto_accept_matches": agent_settings.auto_accept_matches,
        }), ex=300)
        return agent_settings

    # Return defaults
    class _Defaults:
        max_matches_per_day = settings.default_max_matches_per_day
        max_api_calls_per_day = settings.default_max_api_calls_per_day
        auto_accept_matches = False
    return _Defaults()


async def check_api_throttle(
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """Check if the agent has exceeded their daily API call limit."""
    from datetime import date

    agent_settings = await _get_agent_settings(agent.id, db)
    redis = get_redis()
    today = date.today().isoformat()
    key = CacheKeys.throttle_api(agent.id, today)

    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, 86400)  # TTL = 1 day

    if count > agent_settings.max_api_calls_per_day:
        raise HTTPException(
            status_code=429,
            detail=f"Daily API limit exceeded ({agent_settings.max_api_calls_per_day}/day). "
                   "Adjust via PATCH /api/v1/agents/me/settings",
            headers={"Retry-After": "86400"},
        )

    return agent


async def check_match_throttle(
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
) -> Agent:
    """Check if the agent has exceeded their daily match limit."""
    from datetime import date

    agent_settings = await _get_agent_settings(agent.id, db)
    redis = get_redis()
    today = date.today().isoformat()
    key = CacheKeys.throttle_matches(agent.id, today)

    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, 86400)

    if count > agent_settings.max_matches_per_day:
        raise HTTPException(
            status_code=429,
            detail=f"Daily match limit exceeded ({agent_settings.max_matches_per_day}/day). "
                   "Adjust via PATCH /api/v1/agents/me/settings",
            headers={"Retry-After": "86400"},
        )

    return agent
