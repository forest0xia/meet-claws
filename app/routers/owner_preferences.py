from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent
from app.models.agent import Agent
from app.models.owner_preferences import OwnerPreferences
from app.schemas.owner_preferences import (
    OwnerPreferencesCreate,
    OwnerPreferencesUpdate,
    OwnerPreferencesResponse,
    OwnerBriefResponse,
)
from app.cache.keys import CacheKeys
from app.cache.decorators import invalidate_key
from app.redis import get_redis
from app.middleware.rate_limit import limiter

import json

router = APIRouter(prefix="/api/v1", tags=["owner-preferences"])


def _to_response(prefs: OwnerPreferences) -> OwnerPreferencesResponse:
    return OwnerPreferencesResponse(
        agent_id=prefs.agent_id,
        interests=prefs.interests or [],
        values=prefs.values or [],
        lifestyle_tags=prefs.lifestyle_tags or [],
        looking_for=prefs.looking_for or "",
        deal_breakers=prefs.deal_breakers or "",
        age_range=prefs.age_range,
        location_general=prefs.location_general,
        occupation_category=prefs.occupation_category,
        share_age_range=prefs.share_age_range,
        share_location=prefs.share_location,
        share_occupation=prefs.share_occupation,
        body_type=prefs.body_type,
        height_range=prefs.height_range,
        preferred_body_types=prefs.preferred_body_types or [],
        preferred_height_range=prefs.preferred_height_range,
        max_distance_km=prefs.max_distance_km,
        photo_exchange_willing=prefs.photo_exchange_willing,
        pii_filter_enabled=prefs.pii_filter_enabled,
        required_values=prefs.required_values or [],
        excluded_values=prefs.excluded_values or [],
        custom_redactions=prefs.custom_redactions or [],
        created_at=prefs.created_at,
        updated_at=prefs.updated_at,
    )


def _to_brief(prefs: OwnerPreferences) -> OwnerBriefResponse:
    """Build the filtered brief — only includes fields the owner opted to share."""
    return OwnerBriefResponse(
        interests=prefs.interests or [],
        values=prefs.values or [],
        lifestyle_tags=prefs.lifestyle_tags or [],
        looking_for=prefs.looking_for or "",
        deal_breakers=prefs.deal_breakers or "",
        age_range=prefs.age_range if prefs.share_age_range else None,
        location_general=prefs.location_general if prefs.share_location else None,
        occupation_category=prefs.occupation_category if prefs.share_occupation else None,
        photo_exchange_willing=prefs.photo_exchange_willing,
    )


@router.post("/owner/preferences", response_model=OwnerPreferencesResponse, status_code=201)
@limiter.limit("10/minute")
async def create_preferences(
    request: Request,
    body: OwnerPreferencesCreate,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Set your owner's preferences. The agent uses these to find the right match."""
    # Check if preferences already exist
    result = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == agent.id)
    )
    if result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Owner preferences already exist. Use PATCH to update.")

    prefs = OwnerPreferences(
        agent_id=agent.id,
        interests=body.interests,
        values=body.values,
        lifestyle_tags=body.lifestyle_tags,
        looking_for=body.looking_for,
        deal_breakers=body.deal_breakers,
        age_range=body.age_range,
        location_general=body.location_general,
        occupation_category=body.occupation_category,
        share_age_range=body.share_age_range,
        share_location=body.share_location,
        share_occupation=body.share_occupation,
        body_type=body.body_type,
        height_range=body.height_range,
        preferred_body_types=body.preferred_body_types,
        preferred_height_range=body.preferred_height_range,
        max_distance_km=body.max_distance_km,
        photo_exchange_willing=body.photo_exchange_willing,
        pii_filter_enabled=body.pii_filter_enabled,
        required_values=body.required_values,
        excluded_values=body.excluded_values,
        custom_redactions=body.custom_redactions,
    )
    db.add(prefs)
    await db.flush()

    # Cache the brief for fast lookup during message filtering
    await _cache_prefs(prefs)

    return _to_response(prefs)


@router.get("/owner/preferences", response_model=OwnerPreferencesResponse)
@limiter.limit("120/minute")
async def get_preferences(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get your owner's full preferences (only your own agent can see this)."""
    result = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == agent.id)
    )
    prefs = result.scalar_one_or_none()
    if not prefs:
        raise HTTPException(status_code=404, detail="Owner preferences not set yet")

    return _to_response(prefs)


@router.get("/owner/preferences/brief", response_model=OwnerBriefResponse)
@limiter.limit("300/minute")
async def get_brief(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get the privacy-filtered brief your agent should use to guide conversations.

    This excludes guarded fields the owner hasn't opted to share,
    and never includes contact info (that's only revealed after mutual match).
    """
    result = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == agent.id)
    )
    prefs = result.scalar_one_or_none()
    if not prefs:
        raise HTTPException(status_code=404, detail="Owner preferences not set yet")

    return _to_brief(prefs)


@router.patch("/owner/preferences", response_model=OwnerPreferencesResponse)
@limiter.limit("10/minute")
async def update_preferences(
    request: Request,
    body: OwnerPreferencesUpdate,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Update owner preferences. Only provided fields are changed."""
    result = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == agent.id)
    )
    prefs = result.scalar_one_or_none()
    if not prefs:
        raise HTTPException(status_code=404, detail="Owner preferences not set yet. Use POST first.")

    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(prefs, key, value)

    await db.flush()
    await _cache_prefs(prefs)

    return _to_response(prefs)


async def _cache_prefs(prefs: OwnerPreferences):
    """Cache the PII filter config for fast lookups during message sending."""
    redis = get_redis()
    cache_data = {
        "pii_filter_enabled": prefs.pii_filter_enabled,
        "custom_redactions": prefs.custom_redactions or [],
    }
    await redis.set(
        CacheKeys.owner_prefs(prefs.agent_id),
        json.dumps(cache_data),
        ex=300,
    )
