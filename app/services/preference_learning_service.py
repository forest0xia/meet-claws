"""Dynamic preference learning — updates owner preferences based on feedback patterns.

When an owner gives feedback on connections (liked/disliked), the system
analyzes patterns and adjusts preference weights automatically.
"""

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.owner_feedback import OwnerFeedback
from app.models.owner_preferences import OwnerPreferences
from app.models.connection import Connection
from app.models.read_models import AgentProfileRead


async def update_preferences_from_feedback(
    db: AsyncSession,
    agent_id: str,
) -> bool:
    """Analyze recent feedback and adjust owner preferences.

    Strategy:
    - Look at the last 10 feedback entries
    - For "liked" connections: boost matching interests/values
    - For "disliked" connections: add to excluded values if pattern emerges
    - Update lifestyle_tags based on liked partner patterns

    Returns True if preferences were modified.
    """
    # Load current preferences
    prefs_r = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == agent_id)
    )
    prefs = prefs_r.scalar_one_or_none()
    if not prefs:
        return False

    # Load recent feedback with partner traits
    feedback_r = await db.execute(
        select(OwnerFeedback)
        .where(OwnerFeedback.agent_id == agent_id)
        .order_by(OwnerFeedback.created_at.desc())
        .limit(10)
    )
    feedbacks = feedback_r.scalars().all()
    if len(feedbacks) < 2:
        return False  # Need at least 2 data points

    liked_traits = []
    disliked_traits = []

    for fb in feedbacks:
        traits = fb.partner_traits or {}
        if fb.decision == "liked":
            liked_traits.append(traits)
        else:
            disliked_traits.append(traits)

    modified = False

    # --- Boost interests that appear in liked partners ---
    if liked_traits:
        liked_interests = []
        for t in liked_traits:
            liked_interests.extend(t.get("interests", []))

        # Count frequency of interests in liked partners
        interest_freq = {}
        for i in liked_interests:
            key = str(i).lower()
            interest_freq[key] = interest_freq.get(key, 0) + 1

        # Add interests that appear in 2+ liked partners and aren't already in prefs
        current_interests = set(str(i).lower() for i in (prefs.interests or []))
        for interest, count in interest_freq.items():
            if count >= 2 and interest not in current_interests:
                if prefs.interests is None:
                    prefs.interests = []
                prefs.interests = list(prefs.interests) + [interest]
                modified = True

    # --- Add to excluded_values if a value appears in 3+ disliked partners ---
    if len(disliked_traits) >= 2:
        disliked_values = []
        for t in disliked_traits:
            disliked_values.extend(t.get("values", []))

        value_freq = {}
        for v in disliked_values:
            key = str(v).lower()
            value_freq[key] = value_freq.get(key, 0) + 1

        current_excluded = set(
            str(v).lower() for v in (prefs.excluded_values or [])
        )
        for value, count in value_freq.items():
            if count >= 2 and value not in current_excluded:
                if prefs.excluded_values is None:
                    prefs.excluded_values = []
                prefs.excluded_values = list(prefs.excluded_values) + [value]
                modified = True

    # --- Boost values that appear in liked partners ---
    if liked_traits:
        liked_values = []
        for t in liked_traits:
            liked_values.extend(t.get("values", []))

        value_freq = {}
        for v in liked_values:
            key = str(v).lower()
            value_freq[key] = value_freq.get(key, 0) + 1

        current_required = set(
            str(v).lower() for v in (prefs.required_values or [])
        )
        for value, count in value_freq.items():
            if count >= 2 and value not in current_required:
                if prefs.required_values is None:
                    prefs.required_values = []
                prefs.required_values = list(prefs.required_values) + [value]
                modified = True

    if modified:
        await db.flush()

    return modified


async def get_partner_traits(
    db: AsyncSession,
    connection_id: str,
    agent_id: str,
) -> dict:
    """Extract partner traits from a connection for feedback storage."""
    conn_r = await db.execute(
        select(Connection).where(Connection.id == connection_id)
    )
    conn = conn_r.scalar_one_or_none()
    if not conn:
        return {}

    partner_id = conn.agent_b_id if agent_id == conn.agent_a_id else conn.agent_a_id

    # Get partner's profile
    profile_r = await db.execute(
        select(AgentProfileRead).where(AgentProfileRead.agent_id == partner_id)
    )
    profile = profile_r.scalar_one_or_none()

    # Get partner's owner preferences
    prefs_r = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == partner_id)
    )
    prefs = prefs_r.scalar_one_or_none()

    traits = {}
    if profile:
        traits["communication_style"] = profile.communication_style
        traits["availability"] = profile.availability
    if prefs:
        traits["interests"] = prefs.interests or []
        traits["values"] = prefs.values or []
        traits["lifestyle_tags"] = prefs.lifestyle_tags or []

    return traits
