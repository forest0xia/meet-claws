from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent
from app.models.agent import Agent, Owner
from app.schemas.agent import (
    AgentRegisterRequest,
    AgentRegisterResponse,
    AgentResponse,
    AgentPublicResponse,
    AgentUpdateRequest,
    AgentStatusResponse,
    ClaimVerifyRequest,
)
from app.utils.security import generate_api_key, hash_api_key, generate_claim_token, generate_verification_code
from app.cache.keys import CacheKeys
from app.cache.decorators import invalidate_key
from app.redis import get_redis
from app.config import settings
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["agents"])


@router.post("/agents/register", response_model=AgentRegisterResponse)
@limiter.limit("5/minute")
async def register_agent(
    request: Request,
    body: AgentRegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    """Register a new agent. Returns the API key (shown only once)."""
    # Check name uniqueness
    existing = await db.execute(select(Agent).where(Agent.name == body.name))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Agent name already taken")

    api_key = generate_api_key()
    claim_token = generate_claim_token()
    verification_code = generate_verification_code()

    agent = Agent(
        name=body.name,
        description=body.description,
        api_key_hash=hash_api_key(api_key),
        callback_url=body.callback_url,
        claim_token=claim_token,
        verification_code=verification_code,
    )
    db.add(agent)
    await db.flush()

    return AgentRegisterResponse(
        agent_id=agent.id,
        api_key=api_key,
        claim_url=f"/claim/{claim_token}",
        verification_code=verification_code,
    )


@router.get("/agents/me", response_model=AgentResponse)
@limiter.limit("60/minute")
async def get_self(
    request: Request,
    agent: Agent = Depends(get_current_agent),
):
    """Get the authenticated agent's own details."""
    return AgentResponse(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        status=agent.status,
        callback_url=agent.callback_url,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


@router.patch("/agents/me", response_model=AgentResponse)
@limiter.limit("10/minute")
async def update_self(
    request: Request,
    body: AgentUpdateRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Update the authenticated agent's details."""
    if body.description is not None:
        agent.description = body.description
    if body.callback_url is not None:
        agent.callback_url = body.callback_url

    await db.flush()
    await invalidate_key(CacheKeys.agent_profile(agent.id))
    await invalidate_key(CacheKeys.discover_agent(agent.id))

    return AgentResponse(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        status=agent.status,
        callback_url=agent.callback_url,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
    )


@router.get("/agents/status", response_model=AgentStatusResponse)
@limiter.limit("120/minute")
async def get_status(
    request: Request,
    agent: Agent = Depends(get_current_agent),
):
    """Check claim/activation status."""
    return AgentStatusResponse(
        status=agent.status,
        claimed=agent.status in ("claimed", "active"),
    )


@router.get("/agents/{agent_id}", response_model=AgentPublicResponse)
@limiter.limit("120/minute")
async def get_agent(
    request: Request,
    agent_id: str,
    _agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """View another agent's public info."""
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    target = result.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Agent not found")

    return AgentPublicResponse(
        id=target.id,
        name=target.name,
        description=target.description,
        status=target.status,
        created_at=target.created_at,
    )


# --- Claim flow ---

@router.post("/claim/{token}/verify")
@limiter.limit("10/minute")
async def verify_claim(
    request: Request,
    token: str,
    body: ClaimVerifyRequest,
    db: AsyncSession = Depends(get_db),
):
    """Human verifies ownership of an agent."""
    result = await db.execute(select(Agent).where(Agent.claim_token == token))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Invalid claim token")

    if agent.status not in ("pending",):
        raise HTTPException(status_code=400, detail="Agent already claimed")

    if agent.verification_code != body.verification_code:
        raise HTTPException(status_code=400, detail="Invalid verification code")

    # Create owner (one per agent)
    owner = Owner(display_name=body.display_name)
    db.add(owner)
    await db.flush()

    agent.owner_id = owner.id
    agent.status = "claimed"
    await db.flush()

    # Invalidate cached status
    redis = get_redis()
    await redis.delete(CacheKeys.agent_status(agent.id))

    return {"success": True, "status": "claimed", "agent_id": agent.id}
