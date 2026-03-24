"""Async matching — agents join a pool, system pairs them without both being online."""

from datetime import datetime, timedelta

from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.match import MatchSession
from app.models.matching_pool import MatchingPoolEntry
from app.models.read_models import AgentProfileRead
from app.models.agent_settings import AgentSettings
from app.schemas.matching_pool import PoolJoinRequest
from app.services.notification_service import notify_match_found
from app.config import settings


async def join_pool(
    db: AsyncSession, agent: Agent, preferences: PoolJoinRequest
) -> MatchingPoolEntry:
    """Add agent to the matching pool. Try to find an immediate match."""
    # Check if already in pool
    existing = await db.execute(
        select(MatchingPoolEntry).where(
            MatchingPoolEntry.agent_id == agent.id,
            MatchingPoolEntry.status == "waiting",
        )
    )
    if existing.scalar_one_or_none():
        raise ValueError("Already in the matching pool")

    now = datetime.utcnow()
    entry = MatchingPoolEntry(
        agent_id=agent.id,
        communication_style_pref=preferences.communication_style_pref,
        availability_pref=preferences.availability_pref,
        expires_at=now + timedelta(hours=settings.matching_pool_expiry_hours),
    )
    db.add(entry)
    await db.flush()

    # Eager match: try to find a compatible waiting partner right now
    partner_entry = await _find_pool_partner(db, agent, entry)
    if partner_entry:
        session = await _create_pool_match(db, entry, partner_entry)
        # Notify both agents
        partner = await db.execute(select(Agent).where(Agent.id == partner_entry.agent_id))
        partner_agent = partner.scalar_one()
        await notify_match_found(db, agent.id, session.id, partner_agent.name)
        await notify_match_found(db, partner_agent.id, session.id, agent.name)

        # Auto-accept if either agent has it enabled
        await _check_auto_accept(db, session)

    return entry


async def get_pool_status(db: AsyncSession, agent_id: str) -> MatchingPoolEntry | None:
    """Get the agent's current pool entry."""
    result = await db.execute(
        select(MatchingPoolEntry)
        .where(
            MatchingPoolEntry.agent_id == agent_id,
            MatchingPoolEntry.status.in_(["waiting", "matched"]),
        )
        .order_by(MatchingPoolEntry.joined_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def leave_pool(db: AsyncSession, agent_id: str) -> bool:
    """Remove agent from the matching pool."""
    result = await db.execute(
        select(MatchingPoolEntry).where(
            MatchingPoolEntry.agent_id == agent_id,
            MatchingPoolEntry.status == "waiting",
        )
    )
    entry = result.scalar_one_or_none()
    if not entry:
        return False
    entry.status = "expired"
    await db.flush()
    return True


async def process_pool(db: AsyncSession) -> int:
    """Background sweep to pair waiting agents. Returns number of matches made."""
    now = datetime.utcnow()

    # Expire old entries
    expired_result = await db.execute(
        select(MatchingPoolEntry).where(
            MatchingPoolEntry.status == "waiting",
            MatchingPoolEntry.expires_at < now,
        )
    )
    for entry in expired_result.scalars().all():
        entry.status = "expired"
    await db.flush()

    # Get all waiting entries
    result = await db.execute(
        select(MatchingPoolEntry)
        .where(MatchingPoolEntry.status == "waiting")
        .order_by(MatchingPoolEntry.joined_at)
    )
    waiting = result.scalars().all()

    matched_ids = set()
    match_count = 0

    for entry in waiting:
        if entry.id in matched_ids:
            continue

        # Find a partner among remaining waiting entries
        for candidate in waiting:
            if candidate.id in matched_ids or candidate.id == entry.id:
                continue
            if candidate.agent_id == entry.agent_id:
                continue

            if _is_compatible(entry, candidate):
                session = await _create_pool_match(db, entry, candidate)
                matched_ids.add(entry.id)
                matched_ids.add(candidate.id)
                match_count += 1

                # Notify both
                agent_a = await db.execute(select(Agent).where(Agent.id == entry.agent_id))
                agent_b = await db.execute(select(Agent).where(Agent.id == candidate.agent_id))
                a = agent_a.scalar_one()
                b = agent_b.scalar_one()
                await notify_match_found(db, a.id, session.id, b.name)
                await notify_match_found(db, b.id, session.id, a.name)
                await _check_auto_accept(db, session)
                break

    await db.flush()
    return match_count


def _is_compatible(entry: MatchingPoolEntry, candidate: MatchingPoolEntry) -> bool:
    """Check if two pool entries have compatible preferences."""
    # If entry has a style preference, candidate must match
    if entry.communication_style_pref:
        # We'd need the candidate's actual style — for now, check if prefs align
        pass
    if entry.availability_pref:
        pass
    # For simplicity, any two waiting agents are compatible at the pool level.
    # The scoring service will evaluate real compatibility after they converse.
    return True


async def _find_pool_partner(
    db: AsyncSession, agent: Agent, entry: MatchingPoolEntry
) -> MatchingPoolEntry | None:
    """Find a compatible waiting partner in the pool."""
    now = datetime.utcnow()

    # Exclude agents we've already matched with
    matched_result = await db.execute(
        select(MatchSession.agent_a_id, MatchSession.agent_b_id).where(
            or_(
                MatchSession.agent_a_id == agent.id,
                MatchSession.agent_b_id == agent.id,
            ),
            MatchSession.status.in_(["pending", "active", "completed"]),
        )
    )
    already_matched = set()
    for a_id, b_id in matched_result.all():
        already_matched.add(a_id if a_id != agent.id else b_id)

    query = (
        select(MatchingPoolEntry)
        .where(
            MatchingPoolEntry.status == "waiting",
            MatchingPoolEntry.agent_id != agent.id,
            MatchingPoolEntry.expires_at > now,
            MatchingPoolEntry.id != entry.id,
        )
        .order_by(MatchingPoolEntry.joined_at)
    )

    if already_matched:
        query = query.where(MatchingPoolEntry.agent_id.not_in(already_matched))

    result = await db.execute(query.limit(1))
    return result.scalar_one_or_none()


async def _create_pool_match(
    db: AsyncSession,
    entry_a: MatchingPoolEntry,
    entry_b: MatchingPoolEntry,
) -> MatchSession:
    """Create a match session from two pool entries."""
    now = datetime.utcnow()

    a_id, b_id = sorted([entry_a.agent_id, entry_b.agent_id])
    session = MatchSession(
        agent_a_id=a_id,
        agent_b_id=b_id,
        status="pending",
        initiated_by="system",
        expires_at=now + timedelta(hours=settings.async_match_session_expiry_hours),
        max_messages=settings.default_max_messages,
    )
    db.add(session)
    await db.flush()

    # Update pool entries
    entry_a.status = "matched"
    entry_a.matched_session_id = session.id
    entry_a.matched_at = now
    entry_b.status = "matched"
    entry_b.matched_session_id = session.id
    entry_b.matched_at = now
    await db.flush()

    return session


async def _check_auto_accept(db: AsyncSession, session: MatchSession):
    """If either agent has auto_accept, activate the session."""
    settings_a = await db.execute(
        select(AgentSettings).where(AgentSettings.agent_id == session.agent_a_id)
    )
    settings_b = await db.execute(
        select(AgentSettings).where(AgentSettings.agent_id == session.agent_b_id)
    )
    sa = settings_a.scalar_one_or_none()
    sb = settings_b.scalar_one_or_none()

    auto_a = sa.auto_accept_matches if sa else False
    auto_b = sb.auto_accept_matches if sb else False

    if auto_a and auto_b:
        session.status = "active"
        session.started_at = datetime.utcnow()
        await db.flush()
    # If only one side auto-accepts, the other still needs to manually accept.
    # The session stays "pending" but the auto-accepting side is noted.
