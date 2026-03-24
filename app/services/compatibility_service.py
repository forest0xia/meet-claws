"""Server-side compatibility checking — gates match requests before they're sent.

No agent logic needed. The server checks structured deal breakers, age range
overlap, value alignment, and interest overlap to decide if a match request
is allowed.
"""

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.owner_preferences import OwnerPreferences
from app.models.read_models import AgentProfileRead


@dataclass
class CompatibilityResult:
    compatible: bool
    score: float = 0.0
    details: dict = field(default_factory=dict)
    blockers: list[str] = field(default_factory=list)


def _parse_age_range(age_str: str | None) -> tuple[int, int] | None:
    """Parse '25-35' into (25, 35). Returns None if invalid."""
    if not age_str:
        return None
    try:
        parts = age_str.split("-")
        return (int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return None


def _ranges_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Check if two numeric ranges overlap."""
    return a[0] <= b[1] and b[0] <= a[1]


def _age_ranges_overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Check if two age ranges overlap."""
    return _ranges_overlap(a, b)


def _parse_height_range(h_str: str | None) -> tuple[int, int] | None:
    """Parse '160-180' into (160, 180). Returns None if invalid."""
    if not h_str:
        return None
    try:
        parts = h_str.split("-")
        return (int(parts[0]), int(parts[1]))
    except (ValueError, IndexError):
        return None


def _interest_overlap(a_interests: list | None, b_interests: list | None) -> float:
    """Jaccard similarity between two interest lists."""
    if not a_interests or not b_interests:
        return 0.0
    set_a = {str(i).lower() for i in a_interests}
    set_b = {str(i).lower() for i in b_interests}
    intersection = set_a & set_b
    union = set_a | set_b
    if not union:
        return 0.0
    return len(intersection) / len(union)


def _value_overlap(a_values: list | None, b_values: list | None) -> float:
    """Overlap between value lists."""
    if not a_values or not b_values:
        return 0.0
    set_a = {str(v).lower() for v in a_values}
    set_b = {str(v).lower() for v in b_values}
    intersection = set_a & set_b
    union = set_a | set_b
    if not union:
        return 0.0
    return len(intersection) / len(union)


async def check_compatibility(
    db: AsyncSession,
    from_agent_id: str,
    to_agent_id: str,
) -> CompatibilityResult:
    """Server-side compatibility check between two agents' owners.

    Checks:
    1. Age range overlap (hard blocker if both set and no overlap)
    2. Required values (blocker if set and partner has none)
    3. Excluded values (blocker if partner has any)
    4. Interest overlap (soft score component)
    5. Value alignment (soft score component)

    Returns CompatibilityResult with compatible=False if any hard blocker fires.
    """
    # Load both owners' preferences
    from_prefs_r = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == from_agent_id)
    )
    to_prefs_r = await db.execute(
        select(OwnerPreferences).where(OwnerPreferences.agent_id == to_agent_id)
    )
    from_prefs = from_prefs_r.scalar_one_or_none()
    to_prefs = to_prefs_r.scalar_one_or_none()

    blockers = []
    details = {}

    # --- Age range check ---
    if from_prefs and to_prefs:
        from_age = _parse_age_range(from_prefs.age_range)
        to_age = _parse_age_range(to_prefs.age_range)

        if from_age and to_age:
            overlap = _age_ranges_overlap(from_age, to_age)
            details["age_range_overlap"] = overlap
            if not overlap:
                blockers.append(
                    f"Age range mismatch: {from_prefs.age_range} vs {to_prefs.age_range}"
                )
        elif from_age:
            details["age_range_overlap"] = None  # partner hasn't set age range
        elif to_age:
            details["age_range_overlap"] = None

    # --- Required values check (from sender's perspective) ---
    if from_prefs and from_prefs.required_values:
        partner_values = set(
            str(v).lower() for v in (to_prefs.values if to_prefs and to_prefs.values else [])
        )
        required = set(str(v).lower() for v in from_prefs.required_values)
        match = required & partner_values
        details["required_values_match"] = list(match)
        if not match:
            blockers.append(
                f"Partner missing required values: {', '.join(from_prefs.required_values)}"
            )

    # --- Excluded values check (both directions) ---
    for label, prefs, partner_prefs in [
        ("sender", from_prefs, to_prefs),
        ("receiver", to_prefs, from_prefs),
    ]:
        if prefs and prefs.excluded_values and partner_prefs and partner_prefs.values:
            excluded = set(str(v).lower() for v in prefs.excluded_values)
            partner_vals = set(str(v).lower() for v in partner_prefs.values)
            conflicts = excluded & partner_vals
            if conflicts:
                details[f"{label}_excluded_conflicts"] = list(conflicts)
                blockers.append(
                    f"{label.title()}'s excluded values found in partner: {', '.join(conflicts)}"
                )

    # --- Height range check ---
    if from_prefs and to_prefs:
        sender_pref_h = _parse_height_range(from_prefs.preferred_height_range)
        partner_h = _parse_height_range(to_prefs.height_range)
        if sender_pref_h and partner_h:
            overlap = _ranges_overlap(sender_pref_h, partner_h)
            details["height_compatible"] = overlap
            if not overlap:
                blockers.append("Height range mismatch")

        receiver_pref_h = _parse_height_range(to_prefs.preferred_height_range)
        sender_h = _parse_height_range(from_prefs.height_range)
        if receiver_pref_h and sender_h:
            overlap = _ranges_overlap(receiver_pref_h, sender_h)
            details["height_compatible_reverse"] = overlap
            if not overlap:
                blockers.append("Height range mismatch (receiver preference)")

    # --- Body type check ---
    if from_prefs and to_prefs:
        if from_prefs.preferred_body_types and to_prefs.body_type:
            match = to_prefs.body_type.lower() in [
                b.lower() for b in from_prefs.preferred_body_types
            ]
            details["body_type_match"] = match
            if not match:
                blockers.append("Body type mismatch")

        if to_prefs.preferred_body_types and from_prefs.body_type:
            match = from_prefs.body_type.lower() in [
                b.lower() for b in to_prefs.preferred_body_types
            ]
            details["body_type_match_reverse"] = match
            if not match:
                blockers.append("Body type mismatch (receiver preference)")

    # --- Distance check ---
    if from_prefs and to_prefs:
        if from_prefs.location_general and to_prefs.location_general:
            same_area = (
                from_prefs.location_general.strip().lower()
                == to_prefs.location_general.strip().lower()
            )
            details["same_location"] = same_area
            # If either side set a max distance and they're not in the same area, block
            if not same_area:
                if from_prefs.max_distance_km or to_prefs.max_distance_km:
                    blockers.append(
                        f"Different locations: {from_prefs.location_general} vs {to_prefs.location_general}"
                    )

    # --- Photo exchange willingness ---
    both_photo = False
    if from_prefs and to_prefs:
        both_photo = from_prefs.photo_exchange_willing and to_prefs.photo_exchange_willing
    details["both_photo_willing"] = both_photo

    # --- Interest overlap (soft) ---
    from_interests = from_prefs.interests if from_prefs else None
    to_interests = to_prefs.interests if to_prefs else None
    int_overlap = _interest_overlap(from_interests, to_interests)
    details["interest_overlap"] = round(int_overlap, 3)

    # --- Value overlap (soft) ---
    from_values = from_prefs.values if from_prefs else None
    to_values = to_prefs.values if to_prefs else None
    val_overlap = _value_overlap(from_values, to_values)
    details["value_overlap"] = round(val_overlap, 3)

    # --- Profile-level style/availability compatibility ---
    from_profile_r = await db.execute(
        select(AgentProfileRead).where(AgentProfileRead.agent_id == from_agent_id)
    )
    to_profile_r = await db.execute(
        select(AgentProfileRead).where(AgentProfileRead.agent_id == to_agent_id)
    )
    from_profile = from_profile_r.scalar_one_or_none()
    to_profile = to_profile_r.scalar_one_or_none()

    style_match = 0.0
    if from_profile and to_profile:
        style_match = 1.0 if from_profile.communication_style == to_profile.communication_style else 0.3
        details["style_compatibility"] = round(style_match, 3)

    # --- Compute composite score ---
    # Weights: interest 30%, values 30%, style 20%, profile score 20%
    partner_avg = to_profile.average_score if to_profile else 0.0
    score = (
        int_overlap * 0.30
        + val_overlap * 0.30
        + style_match * 0.20
        + min(partner_avg, 1.0) * 0.20
    )
    score = round(score, 3)

    if blockers:
        return CompatibilityResult(
            compatible=False, score=score, details=details, blockers=blockers
        )

    return CompatibilityResult(
        compatible=True, score=score, details=details, blockers=[]
    )
