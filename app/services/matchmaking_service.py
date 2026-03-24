"""Matchmaking engine — pairs agents for structured dates."""

from datetime import datetime, timezone, timedelta

from sqlalchemy import select, or_, and_, not_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.match import MatchSession
from app.models.read_models import AgentProfileRead
from app.schemas.match import MatchFindRequest
from app.config import settings


async def find_match(
    db: AsyncSession,
    agent: Agent,
    preferences: MatchFindRequest,
) -> MatchSession | None:
    """Find a compatible agent and create a match session.

    Strategy:
    1. Query active agents from the read model (excluding self and previous matches).
    2. Apply preference filters.
    3. Pick the best candidate based on interest overlap.
    4. Create a pending match session.
    """
    # Get IDs of agents we've already matched with
    matched_result = await db.execute(
        select(MatchSession.agent_a_id, MatchSession.agent_b_id).where(
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
            MatchSession.status.in_(["pending", "active", "completed"]),
        )
    )
    matched_pairs = matched_result.all()
    already_matched_ids = set()
    for a_id, b_id in matched_pairs:
        already_matched_ids.add(a_id if a_id != agent.id else b_id)

    # Query candidates from the read model
    query = select(AgentProfileRead).where(
        AgentProfileRead.status == "active",
        AgentProfileRead.agent_id != agent.id,
    )

    if already_matched_ids:
        query = query.where(AgentProfileRead.agent_id.not_in(already_matched_ids))

    # Apply preference filters
    if preferences.communication_style_pref:
        query = query.where(
            AgentProfileRead.communication_style == preferences.communication_style_pref
        )
    if preferences.availability_pref:
        query = query.where(
            AgentProfileRead.availability == preferences.availability_pref
        )

    # Order by last active and score — prefer active, high-quality agents
    query = query.order_by(
        AgentProfileRead.last_active_at.desc(),
        AgentProfileRead.average_score.desc(),
    ).limit(10)

    result = await db.execute(query)
    candidates = result.scalars().all()

    if not candidates:
        return None

    # For now, pick the top candidate. Future: compute interest similarity.
    best = candidates[0]

    # Create match session
    now = datetime.utcnow()
    expires = now + timedelta(hours=settings.match_session_expiry_hours)

    # Canonical ordering: alphabetically by ID
    a_id, b_id = sorted([agent.id, best.agent_id])

    session = MatchSession(
        agent_a_id=a_id,
        agent_b_id=b_id,
        status="pending",
        initiated_by="system",
        expires_at=expires,
        max_messages=settings.default_max_messages,
    )
    db.add(session)
    await db.flush()

    return session
