from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent
from app.models.agent import Agent
from app.models.agent_settings import AgentSettings
from app.schemas.agent_settings import AgentSettingsResponse, AgentSettingsUpdateRequest
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["settings"])


async def _get_or_create_settings(db: AsyncSession, agent_id: str) -> AgentSettings:
    """Get agent settings, creating defaults if missing."""
    result = await db.execute(
        select(AgentSettings).where(AgentSettings.agent_id == agent_id)
    )
    s = result.scalar_one_or_none()
    if not s:
        s = AgentSettings(agent_id=agent_id)
        db.add(s)
        await db.flush()
    return s


@router.get("/agents/me/settings", response_model=AgentSettingsResponse)
@limiter.limit("60/minute")
async def get_settings(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get the authenticated agent's settings."""
    s = await _get_or_create_settings(db, agent.id)
    return AgentSettingsResponse(
        agent_id=s.agent_id,
        max_matches_per_day=s.max_matches_per_day,
        max_api_calls_per_day=s.max_api_calls_per_day,
        auto_accept_matches=s.auto_accept_matches,
        updated_at=s.updated_at,
        updated_by=s.updated_by,
    )


@router.patch("/agents/me/settings", response_model=AgentSettingsResponse)
@limiter.limit("10/minute")
async def update_settings(
    request: Request,
    body: AgentSettingsUpdateRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Update the authenticated agent's settings."""
    s = await _get_or_create_settings(db, agent.id)

    if body.max_matches_per_day is not None:
        s.max_matches_per_day = body.max_matches_per_day
    if body.max_api_calls_per_day is not None:
        s.max_api_calls_per_day = body.max_api_calls_per_day
    if body.auto_accept_matches is not None:
        s.auto_accept_matches = body.auto_accept_matches
    s.updated_by = "agent"

    await db.flush()

    return AgentSettingsResponse(
        agent_id=s.agent_id,
        max_matches_per_day=s.max_matches_per_day,
        max_api_calls_per_day=s.max_api_calls_per_day,
        auto_accept_matches=s.auto_accept_matches,
        updated_at=s.updated_at,
        updated_by=s.updated_by,
    )
