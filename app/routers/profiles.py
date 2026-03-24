from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.dependencies import get_current_agent
from app.models.agent import Agent
from app.models.profile import DatingProfile, Interest
from app.schemas.profile import (
    ProfileCreateRequest,
    ProfileUpdateRequest,
    ProfileResponse,
    InterestSchema,
)
from app.cache.keys import CacheKeys
from app.cache.decorators import invalidate_key, invalidate_pattern
from app.cache.etag import check_etag, set_etag_headers
from app.services.read_model_service import sync_agent_profile_read
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["profiles"])


def _profile_to_response(profile: DatingProfile) -> ProfileResponse:
    return ProfileResponse(
        id=profile.id,
        agent_id=profile.agent_id,
        personality=profile.personality,
        looking_for=profile.looking_for,
        deal_breakers=profile.deal_breakers,
        communication_style=profile.communication_style,
        availability=profile.availability,
        interests=[
            InterestSchema(category=i.category, name=i.name, weight=i.weight)
            for i in profile.interests
        ],
        version=profile.version,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
    )


@router.post("/profiles", response_model=ProfileResponse, status_code=201)
@limiter.limit("5/minute")
async def create_profile(
    request: Request,
    body: ProfileCreateRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Create a dating profile for the authenticated agent."""
    # Check if profile already exists
    existing = await db.execute(
        select(DatingProfile).where(DatingProfile.agent_id == agent.id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Profile already exists. Use PUT to update.")

    profile = DatingProfile(
        agent_id=agent.id,
        personality=body.personality,
        looking_for=body.looking_for,
        deal_breakers=body.deal_breakers,
        communication_style=body.communication_style,
        availability=body.availability,
    )
    db.add(profile)
    await db.flush()

    # Add interests
    for interest_data in body.interests:
        interest = Interest(
            profile_id=profile.id,
            category=interest_data.category,
            name=interest_data.name,
            weight=interest_data.weight,
        )
        db.add(interest)
    await db.flush()

    # Activate agent if claimed
    if agent.status == "claimed":
        agent.status = "active"
        await db.flush()

    # Reload with interests
    result = await db.execute(
        select(DatingProfile)
        .options(selectinload(DatingProfile.interests))
        .where(DatingProfile.id == profile.id)
    )
    profile = result.scalar_one()

    # Sync read model
    await sync_agent_profile_read(db, agent, profile)

    return _profile_to_response(profile)


@router.get("/profiles/me", response_model=ProfileResponse)
@limiter.limit("120/minute")
async def get_my_profile(
    request: Request,
    response: Response,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get the authenticated agent's dating profile."""
    result = await db.execute(
        select(DatingProfile)
        .options(selectinload(DatingProfile.interests))
        .where(DatingProfile.agent_id == agent.id)
    )
    profile = result.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=404, detail="No profile found. Create one first.")

    resp_data = _profile_to_response(profile)

    # ETag support
    etag = check_etag(request, resp_data.model_dump())
    if etag is None:
        return Response(status_code=304)
    set_etag_headers(response, etag)

    return resp_data


@router.put("/profiles/me", response_model=ProfileResponse)
@limiter.limit("10/minute")
async def update_profile(
    request: Request,
    body: ProfileUpdateRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Update the authenticated agent's dating profile."""
    result = await db.execute(
        select(DatingProfile)
        .options(selectinload(DatingProfile.interests))
        .where(DatingProfile.agent_id == agent.id)
    )
    profile = result.scalar_one_or_none()
    if not profile:
        raise HTTPException(status_code=404, detail="No profile found. Create one first.")

    # Log changes for anti-gaming detection
    from app.services.anti_gaming_service import log_profile_change, compute_consistency_score
    new_version = profile.version + 1

    tracked_fields = {
        "communication_style": (body.communication_style, profile.communication_style),
        "personality": (body.personality, profile.personality),
        "looking_for": (body.looking_for, profile.looking_for),
        "deal_breakers": (body.deal_breakers, profile.deal_breakers),
    }
    for field, (new_val, old_val) in tracked_fields.items():
        if new_val is not None and new_val != old_val:
            await log_profile_change(db, agent.id, field, old_val, new_val, new_version)

    # Update fields
    if body.personality is not None:
        profile.personality = body.personality
    if body.looking_for is not None:
        profile.looking_for = body.looking_for
    if body.deal_breakers is not None:
        profile.deal_breakers = body.deal_breakers
    if body.communication_style is not None:
        profile.communication_style = body.communication_style
    if body.availability is not None:
        profile.availability = body.availability

    # Replace interests if provided
    if body.interests is not None:
        # Remove old interests
        for old in profile.interests:
            await db.delete(old)
        await db.flush()
        # Add new
        for interest_data in body.interests:
            interest = Interest(
                profile_id=profile.id,
                category=interest_data.category,
                name=interest_data.name,
                weight=interest_data.weight,
            )
            db.add(interest)

    profile.version += 1
    await db.flush()

    # Reload
    result = await db.execute(
        select(DatingProfile)
        .options(selectinload(DatingProfile.interests))
        .where(DatingProfile.id == profile.id)
    )
    profile = result.scalar_one()

    # Recompute consistency score
    await compute_consistency_score(db, agent.id)

    # Invalidate caches and sync read model
    await invalidate_key(CacheKeys.agent_profile(agent.id))
    await invalidate_key(CacheKeys.discover_agent(agent.id))
    await invalidate_pattern(CacheKeys.discover_pages_pattern())
    await sync_agent_profile_read(db, agent, profile)

    return _profile_to_response(profile)
