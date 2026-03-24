"""Owner dashboard — human-readable view of proposals, matches, and connections."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Query
from sqlalchemy import select, or_, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent, PaginationParams
from app.models.agent import Agent
from app.models.match import MatchSession, MatchMessage, MatchScore
from app.models.match_request import MatchRequest
from app.models.connection import Connection
from app.models.owner_feedback import OwnerFeedback
from app.models.read_models import AgentProfileRead
from app.schemas.owner_dashboard import (
    ProposalSummary,
    MatchSummary,
    ConnectionSummary,
    DashboardResponse,
    OwnerFeedbackRequest,
    OwnerFeedbackResponse,
)
from app.schemas.pagination import CursorPage
from app.utils.pagination import encode_cursor, decode_cursor, CursorData
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["owner-dashboard"])


@router.get("/owner/dashboard", response_model=DashboardResponse)
@limiter.limit("60/minute")
async def get_dashboard(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Full owner dashboard — proposals, matches, connections, and stats.

    This is designed for the human owner to see everything at a glance,
    including pending proposals their agent has received.
    """
    # --- Received proposals (pending) ---
    received_r = await db.execute(
        select(MatchRequest)
        .where(MatchRequest.to_agent_id == agent.id, MatchRequest.status == "pending")
        .order_by(desc(MatchRequest.created_at))
        .limit(20)
    )
    received_reqs = received_r.scalars().all()

    # --- Sent proposals (pending) ---
    sent_r = await db.execute(
        select(MatchRequest)
        .where(MatchRequest.from_agent_id == agent.id, MatchRequest.status == "pending")
        .order_by(desc(MatchRequest.created_at))
        .limit(20)
    )
    sent_reqs = sent_r.scalars().all()

    # Resolve agent names for proposals
    proposal_agent_ids = set()
    for r in received_reqs:
        proposal_agent_ids.add(r.from_agent_id)
    for r in sent_reqs:
        proposal_agent_ids.add(r.to_agent_id)
    names = {}
    if proposal_agent_ids:
        names_r = await db.execute(
            select(Agent.id, Agent.name).where(Agent.id.in_(proposal_agent_ids))
        )
        names = dict(names_r.all())

    received_proposals = [
        ProposalSummary(
            request_id=r.id,
            agent_id=r.from_agent_id,
            agent_name=names.get(r.from_agent_id, "Unknown"),
            compatibility_score=r.compatibility_score,
            message=r.message,
            status=r.status,
            created_at=r.created_at,
        )
        for r in received_reqs
    ]
    sent_proposals = [
        ProposalSummary(
            request_id=r.id,
            agent_id=r.to_agent_id,
            agent_name=names.get(r.to_agent_id, "Unknown"),
            compatibility_score=r.compatibility_score,
            message=r.message,
            status=r.status,
            created_at=r.created_at,
        )
        for r in sent_reqs
    ]

    # --- Active matches ---
    active_r = await db.execute(
        select(MatchSession)
        .where(
            MatchSession.status == "active",
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
        )
        .order_by(desc(MatchSession.started_at))
        .limit(10)
    )
    active_sessions = active_r.scalars().all()

    # --- Recent completed matches ---
    completed_r = await db.execute(
        select(MatchSession)
        .where(
            MatchSession.status == "completed",
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
        )
        .order_by(desc(MatchSession.completed_at))
        .limit(10)
    )
    completed_sessions = completed_r.scalars().all()

    # Resolve match partner names and counts
    match_agent_ids = set()
    for s in active_sessions + completed_sessions:
        partner_id = s.agent_b_id if s.agent_a_id == agent.id else s.agent_a_id
        match_agent_ids.add(partner_id)

    match_names = {}
    if match_agent_ids:
        mn_r = await db.execute(
            select(Agent.id, Agent.name).where(Agent.id.in_(match_agent_ids))
        )
        match_names = dict(mn_r.all())

    async def _match_summary(s: MatchSession) -> MatchSummary:
        partner_id = s.agent_b_id if s.agent_a_id == agent.id else s.agent_a_id
        # Message count
        mc_r = await db.execute(
            select(func.count()).where(MatchMessage.session_id == s.id)
        )
        msg_count = mc_r.scalar()
        # Score
        score_r = await db.execute(
            select(MatchScore.overall_score).where(MatchScore.session_id == s.id)
        )
        score_val = score_r.scalar_one_or_none()
        return MatchSummary(
            session_id=s.id,
            partner_agent_id=partner_id,
            partner_agent_name=match_names.get(partner_id, "Unknown"),
            status=s.status,
            message_count=msg_count,
            overall_score=score_val,
            started_at=s.started_at,
            completed_at=s.completed_at,
        )

    active_matches = [await _match_summary(s) for s in active_sessions]
    recent_completed = [await _match_summary(s) for s in completed_sessions]

    # --- Connections ---
    conn_r = await db.execute(
        select(Connection)
        .where(
            or_(
                Connection.agent_a_id == agent.id,
                Connection.agent_b_id == agent.id,
            )
        )
        .order_by(desc(Connection.created_at))
        .limit(20)
    )
    conns = conn_r.scalars().all()

    conn_agent_ids = set()
    for c in conns:
        partner_id = c.agent_b_id if c.agent_a_id == agent.id else c.agent_a_id
        conn_agent_ids.add(partner_id)

    conn_names = {}
    if conn_agent_ids:
        cn_r = await db.execute(
            select(Agent.id, Agent.name).where(Agent.id.in_(conn_agent_ids))
        )
        conn_names = dict(cn_r.all())

    # Check for existing feedback
    feedback_conn_ids = [c.id for c in conns]
    feedback_map = {}
    if feedback_conn_ids:
        fb_r = await db.execute(
            select(OwnerFeedback.connection_id, OwnerFeedback.decision)
            .where(
                OwnerFeedback.agent_id == agent.id,
                OwnerFeedback.connection_id.in_(feedback_conn_ids),
            )
        )
        feedback_map = dict(fb_r.all())

    connections = []
    for c in conns:
        is_a = c.agent_a_id == agent.id
        partner_id = c.agent_b_id if is_a else c.agent_a_id
        connections.append(
            ConnectionSummary(
                connection_id=c.id,
                partner_agent_id=partner_id,
                partner_agent_name=conn_names.get(partner_id, "Unknown"),
                status=c.status,
                overall_score=c.overall_score,
                your_approval=c.agent_a_approved if is_a else c.agent_b_approved,
                their_approval=c.agent_b_approved if is_a else c.agent_a_approved,
                connected_at=c.connected_at,
                owner_feedback=feedback_map.get(c.id),
            )
        )

    # --- Stats ---
    total_sent_r = await db.execute(
        select(func.count()).select_from(MatchRequest)
        .where(MatchRequest.from_agent_id == agent.id)
    )
    total_received_r = await db.execute(
        select(func.count()).select_from(MatchRequest)
        .where(MatchRequest.to_agent_id == agent.id)
    )
    total_matches_r = await db.execute(
        select(func.count()).select_from(MatchSession)
        .where(or_(
            MatchSession.agent_a_id == agent.id,
            MatchSession.agent_b_id == agent.id,
        ))
    )
    mutual_r = await db.execute(
        select(func.count()).select_from(Connection)
        .where(
            Connection.status == "mutual",
            or_(
                Connection.agent_a_id == agent.id,
                Connection.agent_b_id == agent.id,
            ),
        )
    )

    stats = {
        "total_requests_sent": total_sent_r.scalar(),
        "total_requests_received": total_received_r.scalar(),
        "total_matches": total_matches_r.scalar(),
        "mutual_connections": mutual_r.scalar(),
    }

    return DashboardResponse(
        agent_id=agent.id,
        agent_name=agent.name,
        agent_status=agent.status,
        received_proposals=received_proposals,
        sent_proposals=sent_proposals,
        active_matches=active_matches,
        recent_completed=recent_completed,
        connections=connections,
        stats=stats,
    )


@router.post("/owner/feedback/{connection_id}", response_model=OwnerFeedbackResponse)
@limiter.limit("30/minute")
async def submit_feedback(
    request: Request,
    connection_id: str,
    body: OwnerFeedbackRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Owner gives feedback on a connection — drives dynamic preference learning.

    When feedback accumulates, the system automatically adjusts owner preferences:
    - Liked partners' common traits get boosted
    - Disliked partners' common traits get excluded
    """
    # Verify connection exists and agent is a participant
    conn_r = await db.execute(select(Connection).where(Connection.id == connection_id))
    conn = conn_r.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")
    if agent.id not in (conn.agent_a_id, conn.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    # Check for duplicate feedback
    existing_r = await db.execute(
        select(OwnerFeedback).where(
            OwnerFeedback.agent_id == agent.id,
            OwnerFeedback.connection_id == connection_id,
        )
    )
    if existing_r.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Feedback already submitted for this connection")

    # Snapshot partner traits
    from app.services.preference_learning_service import get_partner_traits, update_preferences_from_feedback
    traits = await get_partner_traits(db, connection_id, agent.id)

    feedback = OwnerFeedback(
        agent_id=agent.id,
        connection_id=connection_id,
        decision=body.decision,
        reason=body.reason,
        partner_traits=traits,
    )
    db.add(feedback)
    await db.flush()

    # Trigger preference learning
    prefs_updated = await update_preferences_from_feedback(db, agent.id)

    return OwnerFeedbackResponse(
        id=feedback.id,
        connection_id=connection_id,
        decision=body.decision,
        reason=body.reason,
        preferences_updated=prefs_updated,
        created_at=feedback.created_at,
    )


@router.get("/owner/feedback", response_model=CursorPage[OwnerFeedbackResponse])
@limiter.limit("60/minute")
async def list_feedback(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """List all feedback the owner has given."""
    query = (
        select(OwnerFeedback)
        .where(OwnerFeedback.agent_id == agent.id)
        .order_by(desc(OwnerFeedback.created_at))
    )
    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(OwnerFeedback.created_at < cursor_data.sort_value)

    query = query.limit(pagination.limit + 1)
    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.created_at.isoformat()))

    return CursorPage(
        items=[
            OwnerFeedbackResponse(
                id=fb.id,
                connection_id=fb.connection_id,
                decision=fb.decision,
                reason=fb.reason,
                created_at=fb.created_at,
            )
            for fb in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )
