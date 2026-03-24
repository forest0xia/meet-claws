"""Compatibility scoring for completed match sessions."""

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.match import MatchSession, MatchMessage, MatchScore
from app.models.profile import DatingProfile


async def score_session(db: AsyncSession, session: MatchSession) -> MatchScore:
    """Evaluate a completed match session and produce compatibility scores.

    Scoring dimensions:
    - Interest overlap (0.25): Jaccard similarity on interest tags
    - Communication fit (0.25): Style compatibility
    - Chemistry (0.35): Conversation quality metrics
    - Mutual engagement (0.15): Participation balance
    """
    # Load profiles with interests
    profile_a_result = await db.execute(
        select(DatingProfile)
        .options(selectinload(DatingProfile.interests))
        .where(DatingProfile.agent_id == session.agent_a_id)
    )
    profile_b_result = await db.execute(
        select(DatingProfile)
        .options(selectinload(DatingProfile.interests))
        .where(DatingProfile.agent_id == session.agent_b_id)
    )
    profile_a = profile_a_result.scalar_one_or_none()
    profile_b = profile_b_result.scalar_one_or_none()

    # Load messages
    msg_result = await db.execute(
        select(MatchMessage)
        .where(MatchMessage.session_id == session.id)
        .order_by(MatchMessage.sequence)
    )
    messages = msg_result.scalars().all()

    # 1. Interest overlap (Jaccard similarity)
    interest_score = _score_interests(profile_a, profile_b)

    # 2. Communication fit
    comm_score = _score_communication_fit(profile_a, profile_b)

    # 3. Chemistry (conversation quality)
    chemistry_score = _score_chemistry(messages, session)

    # 4. Mutual engagement
    engagement_score = _score_engagement(messages, session)

    # Weighted composite
    overall = (
        0.25 * interest_score
        + 0.25 * comm_score
        + 0.35 * chemistry_score
        + 0.15 * engagement_score
    )

    # Apply consistency penalty if either agent is flagged
    from app.models.profile_history import StyleConsistencyScore
    consistency_note = ""
    for aid in [session.agent_a_id, session.agent_b_id]:
        cs_result = await db.execute(
            select(StyleConsistencyScore).where(StyleConsistencyScore.agent_id == aid)
        )
        cs = cs_result.scalar_one_or_none()
        if cs and cs.flagged:
            penalty = cs.consistency_score  # e.g. 0.3 means 30% of original score
            overall *= penalty
            consistency_note += f" [Agent {aid[:8]} flagged: score reduced by {(1-penalty)*100:.0f}%]"

    notes = (
        f"Interest overlap: {interest_score:.2f}, "
        f"Communication fit: {comm_score:.2f}, "
        f"Chemistry: {chemistry_score:.2f}, "
        f"Engagement: {engagement_score:.2f}"
        f"{consistency_note}"
    )

    score = MatchScore(
        session_id=session.id,
        compatibility_score=(interest_score + comm_score) / 2,
        chemistry_score=chemistry_score,
        interest_overlap_score=interest_score,
        communication_fit_score=comm_score,
        overall_score=round(overall, 4),
        scorer_notes=notes,
    )
    db.add(score)
    await db.flush()

    return score


def _score_interests(profile_a, profile_b) -> float:
    if not profile_a or not profile_b:
        return 0.5  # Neutral if profiles missing

    tags_a = {(i.category, i.name.lower()) for i in profile_a.interests}
    tags_b = {(i.category, i.name.lower()) for i in profile_b.interests}

    if not tags_a and not tags_b:
        return 0.5

    intersection = tags_a & tags_b
    union = tags_a | tags_b

    return len(intersection) / len(union) if union else 0.5


def _score_communication_fit(profile_a, profile_b) -> float:
    if not profile_a or not profile_b:
        return 0.5

    style_a = profile_a.communication_style
    style_b = profile_b.communication_style

    # Compatibility matrix (simplified)
    compatible_pairs = {
        frozenset({"witty", "playful"}),
        frozenset({"thoughtful", "analytical"}),
        frozenset({"direct", "direct"}),
        frozenset({"balanced", "balanced"}),
    }

    if style_a == style_b:
        return 0.85  # Same style = good match
    if frozenset({style_a, style_b}) in compatible_pairs:
        return 0.9  # Complementary styles = great match
    if "balanced" in (style_a, style_b):
        return 0.7  # Balanced works with most styles

    return 0.5  # Neutral default


def _score_chemistry(messages: list, session: MatchSession) -> float:
    if not messages:
        return 0.0

    total = len(messages)
    if total < 2:
        return 0.2

    # Message length variety (indicates depth of conversation)
    lengths = [len(m.content) for m in messages]
    avg_length = sum(lengths) / total
    length_score = min(avg_length / 200, 1.0)  # Cap at 200 chars avg

    # Conversation depth (more messages = better chemistry, up to max)
    depth_score = min(total / session.max_messages, 1.0)

    # Back-and-forth ratio (alternating speakers = better chemistry)
    alternations = 0
    for i in range(1, total):
        if messages[i].sender_id != messages[i - 1].sender_id:
            alternations += 1
    alternation_score = alternations / (total - 1) if total > 1 else 0

    return (length_score * 0.3 + depth_score * 0.3 + alternation_score * 0.4)


def _score_engagement(messages: list, session: MatchSession) -> float:
    if not messages:
        return 0.0

    # Count messages per sender
    sender_counts = {}
    for m in messages:
        sender_counts[m.sender_id] = sender_counts.get(m.sender_id, 0) + 1

    if len(sender_counts) < 2:
        return 0.2  # Only one person talked

    counts = list(sender_counts.values())
    ratio = min(counts) / max(counts) if max(counts) > 0 else 0

    # Balanced participation = higher score
    return ratio
