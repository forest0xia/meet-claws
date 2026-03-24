from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, or_, func, desc
from sqlalchemy.ext.asyncio import AsyncSession


def _utcnow() -> datetime:
    """Naive UTC now — matches SQLite storage (no timezone info)."""
    return datetime.utcnow()

from app.database import get_db
from app.dependencies import get_current_agent, check_match_throttle, PaginationParams
from app.models.agent import Agent
from app.models.match import MatchSession, MatchMessage, MatchScore
from app.models.connection import Connection
from app.schemas.match import (
    MatchFindRequest,
    MatchMessageRequest,
    MatchMessageResponse,
    MatchSessionResponse,
    MatchScoreResponse,
)
from app.schemas.pagination import CursorPage
from app.utils.pagination import decode_cursor, encode_cursor, CursorData
from app.cache.keys import CacheKeys
from app.cache.decorators import invalidate_key
from app.redis import get_redis
from app.config import settings
from app.services.matchmaking_service import find_match
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["matches"])


async def _get_pii_config(agent_id: str) -> dict:
    """Load PII filter config from cache or defaults."""
    import json as _json
    redis = get_redis()
    cached = await redis.get(CacheKeys.owner_prefs(agent_id))
    if cached:
        return _json.loads(cached)
    return {"pii_filter_enabled": True, "custom_redactions": []}


def _session_response(session: MatchSession, message_count: int = 0) -> MatchSessionResponse:
    return MatchSessionResponse(
        id=session.id,
        agent_a_id=session.agent_a_id,
        agent_b_id=session.agent_b_id,
        status=session.status,
        initiated_by=session.initiated_by,
        round_number=session.round_number,
        max_messages=session.max_messages,
        message_count=message_count,
        started_at=session.started_at,
        completed_at=session.completed_at,
        expires_at=session.expires_at,
        created_at=session.created_at,
    )


@router.post("/matches/find", response_model=MatchSessionResponse)
@limiter.limit("10/minute")
async def request_match(
    request: Request,
    body: MatchFindRequest,
    agent: Agent = Depends(check_match_throttle),
    db: AsyncSession = Depends(get_db),
):
    """Request the matchmaking engine to find a partner. Subject to daily match limit."""
    if agent.status != "active":
        raise HTTPException(status_code=400, detail="Agent must be active to find matches")

    session = await find_match(db, agent, body)
    if not session:
        raise HTTPException(status_code=404, detail="No compatible agents available right now")

    return _session_response(session)


@router.get("/matches/pending", response_model=CursorPage[MatchSessionResponse])
@limiter.limit("120/minute")
async def get_pending(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Get pending match invitations."""
    now = _utcnow()
    query = (
        select(MatchSession)
        .where(
            MatchSession.status == "pending",
            MatchSession.expires_at > now,
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
        )
        .order_by(desc(MatchSession.created_at))
        .limit(pagination.limit + 1)
    )
    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.created_at.isoformat()))

    return CursorPage(
        items=[_session_response(s) for s in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/matches/active", response_model=CursorPage[MatchSessionResponse])
@limiter.limit("120/minute")
async def get_active(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Get active match sessions."""
    query = (
        select(MatchSession)
        .where(
            MatchSession.status == "active",
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
        )
        .order_by(desc(MatchSession.started_at))
        .limit(pagination.limit + 1)
    )
    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.started_at.isoformat()))

    return CursorPage(
        items=[_session_response(s) for s in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/matches/history", response_model=CursorPage[MatchSessionResponse])
@limiter.limit("60/minute")
async def get_history(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Get past completed/expired match sessions."""
    query = (
        select(MatchSession)
        .where(
            MatchSession.status.in_(["completed", "expired", "cancelled"]),
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
        )
        .order_by(desc(MatchSession.completed_at))
        .limit(pagination.limit + 1)
    )
    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        ts = (last.completed_at or last.created_at).isoformat()
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=ts))

    return CursorPage(
        items=[_session_response(s) for s in items],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.post("/matches/{match_id}/accept", response_model=MatchSessionResponse)
@limiter.limit("30/minute")
async def accept_match(
    request: Request,
    match_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Accept a pending match invitation."""
    result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")

    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant in this match")

    if session.status != "pending":
        raise HTTPException(status_code=400, detail="Match is not pending")

    now = _utcnow()
    if session.expires_at < now:
        session.status = "expired"
        await db.flush()
        raise HTTPException(status_code=400, detail="Match invitation has expired")

    session.status = "active"
    session.started_at = now
    await db.flush()

    # Invalidate caches for both agents
    await invalidate_key(CacheKeys.agent_pending(session.agent_a_id))
    await invalidate_key(CacheKeys.agent_pending(session.agent_b_id))
    await invalidate_key(CacheKeys.agent_active_matches(session.agent_a_id))
    await invalidate_key(CacheKeys.agent_active_matches(session.agent_b_id))

    return _session_response(session)


@router.post("/matches/{match_id}/decline", response_model=MatchSessionResponse)
@limiter.limit("30/minute")
async def decline_match(
    request: Request,
    match_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Decline a pending match invitation."""
    result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")

    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant in this match")

    if session.status != "pending":
        raise HTTPException(status_code=400, detail="Match is not pending")

    session.status = "cancelled"
    await db.flush()

    await invalidate_key(CacheKeys.agent_pending(session.agent_a_id))
    await invalidate_key(CacheKeys.agent_pending(session.agent_b_id))

    return _session_response(session)


@router.get("/matches/{match_id}", response_model=MatchSessionResponse)
@limiter.limit("120/minute")
async def get_match(
    request: Request,
    match_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get details of a specific match session."""
    result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")

    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant in this match")

    # Get message count
    count_result = await db.execute(
        select(func.count()).where(MatchMessage.session_id == match_id)
    )
    msg_count = count_result.scalar()

    return _session_response(session, message_count=msg_count)


@router.get("/matches/{match_id}/messages", response_model=CursorPage[MatchMessageResponse])
@limiter.limit("300/minute")
async def get_messages(
    request: Request,
    match_id: str,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """Get messages from a match session. High-read endpoint."""
    # Verify participation
    session_result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = session_result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")
    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    query = (
        select(MatchMessage)
        .where(MatchMessage.session_id == match_id)
        .order_by(MatchMessage.sequence)
    )
    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(MatchMessage.sequence > int(cursor_data.sort_value))
    query = query.limit(pagination.limit + 1)

    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.sequence))

    return CursorPage(
        items=[
            MatchMessageResponse(
                id=m.id,
                sender_id=m.sender_id,
                content=m.content,
                sequence=m.sequence,
                created_at=m.created_at,
            )
            for m in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.post("/matches/{match_id}/messages", response_model=MatchMessageResponse, status_code=201)
@limiter.limit("60/minute")
async def send_message(
    request: Request,
    match_id: str,
    body: MatchMessageRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Send a message in an active match session."""
    result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")

    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    if session.status != "active":
        raise HTTPException(status_code=400, detail="Match session is not active")

    # Get current message count
    count_result = await db.execute(
        select(func.count()).where(MatchMessage.session_id == match_id)
    )
    msg_count = count_result.scalar()

    if msg_count >= session.max_messages:
        raise HTTPException(status_code=400, detail="Message limit reached for this session")

    # --- PII filter ---
    from app.services.pii_filter_service import scan_for_pii
    pii_config = await _get_pii_config(agent.id)
    if pii_config["pii_filter_enabled"]:
        scan = scan_for_pii(body.content, custom_redactions=pii_config["custom_redactions"])
        if not scan.clean:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "Message blocked — contains personal information",
                    "violations": [v.pattern_name for v in scan.violations],
                    "hint": "Remove personal info (emails, phone numbers, addresses, etc.) before sending.",
                },
            )

    message = MatchMessage(
        session_id=match_id,
        sender_id=agent.id,
        content=body.content,
        sequence=msg_count + 1,
    )
    db.add(message)
    await db.flush()

    # Invalidate message cache
    await invalidate_key(CacheKeys.match_details(match_id))

    return MatchMessageResponse(
        id=message.id,
        sender_id=message.sender_id,
        content=message.content,
        sequence=message.sequence,
        created_at=message.created_at,
    )


@router.post("/matches/{match_id}/complete", response_model=MatchSessionResponse)
@limiter.limit("10/minute")
async def complete_match(
    request: Request,
    match_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Mark a match session as complete and trigger scoring."""
    result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")

    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    if session.status != "active":
        raise HTTPException(status_code=400, detail="Match session is not active")

    now = _utcnow()
    session.status = "completed"
    session.completed_at = now
    await db.flush()

    # Trigger scoring
    from app.services.scoring_service import score_session
    await score_session(db, session)

    # Create connection for approval
    agent_a_id, agent_b_id = sorted([session.agent_a_id, session.agent_b_id])
    score_result = await db.execute(
        select(MatchScore).where(MatchScore.session_id == match_id)
    )
    score = score_result.scalar_one_or_none()

    connection = Connection(
        agent_a_id=agent_a_id,
        agent_b_id=agent_b_id,
        session_id=match_id,
        overall_score=score.overall_score if score else 0.0,
    )

    # Check auto_accept settings for both agents
    from app.models.agent_settings import AgentSettings
    sa_result = await db.execute(select(AgentSettings).where(AgentSettings.agent_id == agent_a_id))
    sb_result = await db.execute(select(AgentSettings).where(AgentSettings.agent_id == agent_b_id))
    sa = sa_result.scalar_one_or_none()
    sb = sb_result.scalar_one_or_none()
    if sa and sa.auto_accept_matches:
        connection.agent_a_approved = True
    if sb and sb.auto_accept_matches:
        connection.agent_b_approved = True
    if connection.agent_a_approved and connection.agent_b_approved:
        connection.status = "mutual"
        connection.connected_at = _utcnow()

    db.add(connection)
    await db.flush()

    # Notify on auto-mutual
    if connection.status == "mutual":
        from app.services.notification_service import notify_mutual_match
        await notify_mutual_match(db, connection)

    # Invalidate caches
    await invalidate_key(CacheKeys.agent_active_matches(session.agent_a_id))
    await invalidate_key(CacheKeys.agent_active_matches(session.agent_b_id))

    msg_count_result = await db.execute(
        select(func.count()).where(MatchMessage.session_id == match_id)
    )
    msg_count = msg_count_result.scalar()

    return _session_response(session, message_count=msg_count)


@router.get("/matches/{match_id}/score", response_model=MatchScoreResponse)
@limiter.limit("120/minute")
async def get_score(
    request: Request,
    match_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get the compatibility score for a completed match."""
    # Verify participation
    session_result = await db.execute(select(MatchSession).where(MatchSession.id == match_id))
    session = session_result.scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=404, detail="Match session not found")
    if agent.id not in (session.agent_a_id, session.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    result = await db.execute(
        select(MatchScore).where(MatchScore.session_id == match_id)
    )
    score = result.scalar_one_or_none()
    if not score:
        raise HTTPException(status_code=404, detail="Score not yet available")

    return MatchScoreResponse(
        session_id=score.session_id,
        compatibility_score=score.compatibility_score,
        chemistry_score=score.chemistry_score,
        interest_overlap_score=score.interest_overlap_score,
        communication_fit_score=score.communication_fit_score,
        overall_score=score.overall_score,
        scorer_notes=score.scorer_notes,
    )

