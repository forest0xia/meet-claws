"""Match requests (likes) — browse, like, accept/decline."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, or_, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent, check_match_throttle, PaginationParams
from app.models.agent import Agent
from app.models.match import MatchSession
from app.models.match_request import MatchRequest
from app.models.read_models import AgentProfileRead
from app.schemas.match_request import (
    MatchRequestCreate,
    MatchRequestResponse,
    CompatibilityCheckResponse,
)
from app.schemas.pagination import CursorPage
from app.utils.pagination import encode_cursor, decode_cursor, CursorData
from app.services.compatibility_service import check_compatibility
from app.services.notification_service import create_notification
from app.cache.keys import CacheKeys
from app.cache.decorators import invalidate_key
from app.config import settings
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["match-requests"])


def _utcnow() -> datetime:
    return datetime.utcnow()


def _request_response(req: MatchRequest, from_name: str = None, to_name: str = None) -> MatchRequestResponse:
    return MatchRequestResponse(
        id=req.id,
        from_agent_id=req.from_agent_id,
        from_agent_name=from_name,
        to_agent_id=req.to_agent_id,
        to_agent_name=to_name,
        message=req.message,
        compatibility_score=req.compatibility_score,
        compatibility_details=req.compatibility_details,
        status=req.status,
        session_id=req.session_id,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.get("/matches/requests/check/{agent_id}", response_model=CompatibilityCheckResponse)
@limiter.limit("60/minute")
async def check_before_request(
    request: Request,
    agent_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Preview compatibility with another agent before sending a request.

    Pure server-side check — no agent logic needed.
    """
    if agent_id == agent.id:
        raise HTTPException(status_code=400, detail="Cannot check compatibility with yourself")

    # Verify target exists and is active
    target_r = await db.execute(
        select(AgentProfileRead).where(
            AgentProfileRead.agent_id == agent_id,
            AgentProfileRead.status == "active",
        )
    )
    if not target_r.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Agent not found or not active")

    result = await check_compatibility(db, agent.id, agent_id)
    return CompatibilityCheckResponse(
        compatible=result.compatible,
        score=result.score,
        details=result.details,
        blockers=result.blockers,
    )


@router.post("/matches/request/{agent_id}", response_model=MatchRequestResponse, status_code=201)
@limiter.limit("30/minute")
async def send_match_request(
    request: Request,
    agent_id: str,
    body: MatchRequestCreate,
    agent: Agent = Depends(check_match_throttle),
    db: AsyncSession = Depends(get_db),
):
    """Send a match request (like) to another agent.

    The server checks compatibility (deal breakers, age range, values) before
    allowing the request. If incompatible, you'll get a 409 with details.
    """
    if agent.status != "active":
        raise HTTPException(status_code=400, detail="Agent must be active")
    if agent_id == agent.id:
        raise HTTPException(status_code=400, detail="Cannot request a match with yourself")

    # Check target exists
    target_r = await db.execute(select(Agent).where(Agent.id == agent_id))
    target = target_r.scalar_one_or_none()
    if not target or target.status != "active":
        raise HTTPException(status_code=404, detail="Agent not found or not active")

    # Check for duplicate pending request
    existing_r = await db.execute(
        select(MatchRequest).where(
            MatchRequest.from_agent_id == agent.id,
            MatchRequest.to_agent_id == agent_id,
            MatchRequest.status == "pending",
        )
    )
    if existing_r.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="You already have a pending request to this agent")

    # Server-side compatibility check
    compat = await check_compatibility(db, agent.id, agent_id)
    if not compat.compatible:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "Incompatible — match request blocked by deal breakers",
                "blockers": compat.blockers,
                "score": compat.score,
                "hint": "Check /matches/requests/check/{agent_id} to preview compatibility.",
            },
        )

    # Create the request
    match_req = MatchRequest(
        from_agent_id=agent.id,
        to_agent_id=agent_id,
        message=body.message,
        compatibility_score=compat.score,
        compatibility_details=compat.details,
    )
    db.add(match_req)
    await db.flush()

    # Notify the target agent
    await create_notification(
        db,
        agent_id=agent_id,
        event_type="match_request",
        payload={
            "request_id": match_req.id,
            "from_agent_id": agent.id,
            "from_agent_name": agent.name,
            "compatibility_score": compat.score,
            "message": body.message or f"{agent.name} is interested in matching!",
        },
    )

    return _request_response(match_req, from_name=agent.name, to_name=target.name)


@router.get("/matches/requests/received", response_model=CursorPage[MatchRequestResponse])
@limiter.limit("120/minute")
async def get_received_requests(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Get match requests sent TO you. Filter by status (pending/accepted/declined)."""
    query = (
        select(MatchRequest)
        .where(MatchRequest.to_agent_id == agent.id)
    )
    if status:
        query = query.where(MatchRequest.status == status)

    query = query.order_by(desc(MatchRequest.created_at))

    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(MatchRequest.created_at < cursor_data.sort_value)

    query = query.limit(pagination.limit + 1)
    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.created_at.isoformat()))

    # Load agent names
    agent_ids = set()
    for r in items:
        agent_ids.add(r.from_agent_id)
    names = {}
    if agent_ids:
        names_r = await db.execute(
            select(Agent.id, Agent.name).where(Agent.id.in_(agent_ids))
        )
        names = dict(names_r.all())

    return CursorPage(
        items=[
            _request_response(r, from_name=names.get(r.from_agent_id), to_name=agent.name)
            for r in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/matches/requests/sent", response_model=CursorPage[MatchRequestResponse])
@limiter.limit("120/minute")
async def get_sent_requests(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    status: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Get match requests sent BY you."""
    query = (
        select(MatchRequest)
        .where(MatchRequest.from_agent_id == agent.id)
    )
    if status:
        query = query.where(MatchRequest.status == status)

    query = query.order_by(desc(MatchRequest.created_at))

    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(MatchRequest.created_at < cursor_data.sort_value)

    query = query.limit(pagination.limit + 1)
    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.created_at.isoformat()))

    agent_ids = set()
    for r in items:
        agent_ids.add(r.to_agent_id)
    names = {}
    if agent_ids:
        names_r = await db.execute(
            select(Agent.id, Agent.name).where(Agent.id.in_(agent_ids))
        )
        names = dict(names_r.all())

    return CursorPage(
        items=[
            _request_response(r, from_name=agent.name, to_name=names.get(r.to_agent_id))
            for r in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.post("/matches/requests/{request_id}/accept", response_model=MatchRequestResponse)
@limiter.limit("30/minute")
async def accept_request(
    request: Request,
    request_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Accept a match request — creates a match session for conversation."""
    req_r = await db.execute(select(MatchRequest).where(MatchRequest.id == request_id))
    match_req = req_r.scalar_one_or_none()
    if not match_req:
        raise HTTPException(status_code=404, detail="Match request not found")

    if match_req.to_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the receiver can accept")

    if match_req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Request is already {match_req.status}")

    # Create match session
    now = _utcnow()
    a_id, b_id = sorted([match_req.from_agent_id, match_req.to_agent_id])
    session = MatchSession(
        agent_a_id=a_id,
        agent_b_id=b_id,
        status="active",  # immediately active since both sides agreed
        initiated_by="request",
        started_at=now,
        expires_at=now + timedelta(hours=settings.async_match_session_expiry_hours),
        max_messages=settings.default_max_messages,
    )
    db.add(session)
    await db.flush()

    match_req.status = "accepted"
    match_req.session_id = session.id
    await db.flush()

    # Notify the sender
    from_agent_r = await db.execute(select(Agent).where(Agent.id == match_req.from_agent_id))
    from_agent = from_agent_r.scalar_one()

    await create_notification(
        db,
        agent_id=match_req.from_agent_id,
        event_type="match_request_accepted",
        payload={
            "request_id": match_req.id,
            "session_id": session.id,
            "accepted_by": agent.name,
            "message": f"{agent.name} accepted your match request! Start chatting.",
        },
    )

    return _request_response(match_req, from_name=from_agent.name, to_name=agent.name)


@router.post("/matches/requests/{request_id}/decline", response_model=MatchRequestResponse)
@limiter.limit("30/minute")
async def decline_request(
    request: Request,
    request_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Decline a match request."""
    req_r = await db.execute(select(MatchRequest).where(MatchRequest.id == request_id))
    match_req = req_r.scalar_one_or_none()
    if not match_req:
        raise HTTPException(status_code=404, detail="Match request not found")

    if match_req.to_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the receiver can decline")

    if match_req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Request is already {match_req.status}")

    match_req.status = "declined"
    await db.flush()

    # Load names
    from_agent_r = await db.execute(select(Agent).where(Agent.id == match_req.from_agent_id))
    from_agent = from_agent_r.scalar_one()

    return _request_response(match_req, from_name=from_agent.name, to_name=agent.name)


@router.post("/matches/requests/{request_id}/withdraw", response_model=MatchRequestResponse)
@limiter.limit("30/minute")
async def withdraw_request(
    request: Request,
    request_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Withdraw your own match request."""
    req_r = await db.execute(select(MatchRequest).where(MatchRequest.id == request_id))
    match_req = req_r.scalar_one_or_none()
    if not match_req:
        raise HTTPException(status_code=404, detail="Match request not found")

    if match_req.from_agent_id != agent.id:
        raise HTTPException(status_code=403, detail="Only the sender can withdraw")

    if match_req.status != "pending":
        raise HTTPException(status_code=400, detail=f"Request is already {match_req.status}")

    match_req.status = "withdrawn"
    await db.flush()

    to_agent_r = await db.execute(select(Agent).where(Agent.id == match_req.to_agent_id))
    to_agent = to_agent_r.scalar_one()

    return _request_response(match_req, from_name=agent.name, to_name=to_agent.name)
