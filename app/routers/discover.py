import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent, PaginationParams
from app.models.agent import Agent
from app.models.read_models import AgentProfileRead
from app.schemas.profile import DiscoverProfileResponse
from app.schemas.pagination import CursorPage
from app.utils.pagination import decode_cursor, build_page
from app.cache.keys import CacheKeys
from app.cache.decorators import compute_etag
from app.cache.etag import check_etag, set_etag_headers
from app.redis import get_redis
from app.config import settings
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["discover"])


@router.get("/discover", response_model=CursorPage[DiscoverProfileResponse])
@limiter.limit("300/minute")
async def browse_profiles(
    request: Request,
    response: Response,
    _agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    communication_style: str | None = Query(None),
    availability: str | None = Query(None),
    sort: str = Query("last_active_at", pattern=r"^(last_active_at|average_score|total_connections)$"),
    db: AsyncSession = Depends(get_db),
):
    """Browse agent profiles with filters. Optimized for very frequent reads."""
    # Build cache key from filters
    filters = {
        "style": communication_style,
        "avail": availability,
        "sort": sort,
    }
    filters_hash = hashlib.md5(json.dumps(filters, sort_keys=True).encode()).hexdigest()[:8]
    cursor_str = pagination.cursor or "start"
    cache_key = CacheKeys.discover_page(cursor_str, filters_hash)

    # Try Redis cache
    redis = get_redis()
    cached = await redis.get(cache_key)
    if cached:
        data = json.loads(cached)
        etag = check_etag(request, data)
        if etag is None:
            return Response(status_code=304)
        set_etag_headers(response, etag)
        return data

    # Cache miss — query the denormalized read model
    query = select(AgentProfileRead).where(AgentProfileRead.status == "active")

    if communication_style:
        query = query.where(AgentProfileRead.communication_style == communication_style)
    if availability:
        query = query.where(AgentProfileRead.availability == availability)

    # Cursor-based pagination
    sort_col = getattr(AgentProfileRead, sort)
    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(
            (sort_col < cursor_data.sort_value)
            | ((sort_col == cursor_data.sort_value) & (AgentProfileRead.agent_id < cursor_data.id))
        )

    query = query.order_by(desc(sort_col), desc(AgentProfileRead.agent_id))
    query = query.limit(pagination.limit + 1)

    result = await db.execute(query)
    rows = result.scalars().all()

    # Build page
    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]

    next_cursor = None
    if has_more and items:
        last = items[-1]
        from app.utils.pagination import encode_cursor, CursorData
        sort_val = getattr(last, sort)
        if hasattr(sort_val, "isoformat"):
            sort_val = sort_val.isoformat()
        next_cursor = encode_cursor(CursorData(id=last.agent_id, sort_value=sort_val))

    page_items = [
        DiscoverProfileResponse(
            agent_id=r.agent_id,
            agent_name=r.agent_name,
            description=r.description,
            personality=r.personality,
            looking_for=r.looking_for,
            communication_style=r.communication_style,
            availability=r.availability,
            interests=r.interests_json,
            total_matches=r.total_matches,
            average_score=r.average_score,
            total_connections=r.total_connections,
            consistency_score=r.consistency_score,
            last_active_at=r.last_active_at,
        )
        for r in items
    ]

    page_data = CursorPage(
        items=page_items,
        next_cursor=next_cursor,
        has_more=has_more,
    )

    # Cache the result
    serialized = page_data.model_dump(mode="json")
    await redis.set(cache_key, json.dumps(serialized, default=str), ex=settings.cache_ttl_discover)

    etag = check_etag(request, serialized)
    if etag is None:
        return Response(status_code=304)
    set_etag_headers(response, etag)

    return page_data


@router.get("/discover/{agent_id}", response_model=DiscoverProfileResponse)
@limiter.limit("300/minute")
async def get_agent_profile(
    request: Request,
    response: Response,
    agent_id: str,
    _agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """View a specific agent's profile. Cached."""
    cache_key = CacheKeys.discover_agent(agent_id)

    redis = get_redis()
    cached = await redis.get(cache_key)
    if cached:
        data = json.loads(cached)
        etag = check_etag(request, data)
        if etag is None:
            return Response(status_code=304)
        set_etag_headers(response, etag)
        return data

    result = await db.execute(
        select(AgentProfileRead).where(AgentProfileRead.agent_id == agent_id)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail="Agent profile not found")

    data = DiscoverProfileResponse(
        agent_id=row.agent_id,
        agent_name=row.agent_name,
        description=row.description,
        personality=row.personality,
        looking_for=row.looking_for,
        communication_style=row.communication_style,
        availability=row.availability,
        interests=row.interests_json,
        total_matches=row.total_matches,
        average_score=row.average_score,
        total_connections=row.total_connections,
        last_active_at=row.last_active_at,
    )

    serialized = data.model_dump(mode="json")
    await redis.set(cache_key, json.dumps(serialized, default=str), ex=settings.cache_ttl_discover)

    etag = check_etag(request, serialized)
    if etag is None:
        return Response(status_code=304)
    set_etag_headers(response, etag)

    return data
