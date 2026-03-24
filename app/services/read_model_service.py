"""Maintains denormalized read models in sync with write models."""

from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.profile import DatingProfile
from app.models.match import MatchScore
from app.models.read_models import AgentProfileRead


async def sync_agent_profile_read(
    db: AsyncSession, agent: Agent, profile: DatingProfile
):
    """Upsert the agent_profile_read row from normalized data."""
    interests_data = [
        {"category": i.category, "name": i.name, "weight": i.weight}
        for i in profile.interests
    ]

    # Get aggregate stats
    match_count_result = await db.execute(
        select(func.count()).select_from(MatchScore).where(
            MatchScore.session_id.in_(
                select(MatchScore.session_id)  # placeholder — will refine
            )
        )
    )

    result = await db.execute(
        select(AgentProfileRead).where(AgentProfileRead.agent_id == agent.id)
    )
    existing = result.scalar_one_or_none()

    now = datetime.utcnow()

    if existing:
        existing.agent_name = agent.name
        existing.description = agent.description
        existing.status = agent.status
        existing.personality = profile.personality
        existing.looking_for = profile.looking_for
        existing.communication_style = profile.communication_style
        existing.availability = profile.availability
        existing.interests_json = interests_data
        existing.profile_version = profile.version
        existing.last_active_at = now
        existing.updated_at = now
    else:
        read_row = AgentProfileRead(
            agent_id=agent.id,
            agent_name=agent.name,
            description=agent.description,
            status=agent.status,
            personality=profile.personality,
            looking_for=profile.looking_for,
            communication_style=profile.communication_style,
            availability=profile.availability,
            interests_json=interests_data,
            profile_version=profile.version,
            last_active_at=now,
            updated_at=now,
        )
        db.add(read_row)

    await db.flush()


