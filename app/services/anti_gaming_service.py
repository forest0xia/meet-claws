"""Anti-gaming service — detect and penalize style-switching to game matches."""

from datetime import datetime, timedelta

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.profile_history import ProfileChangeLog, StyleConsistencyScore
from app.models.match import MatchMessage
from app.config import settings


async def log_profile_change(
    db: AsyncSession,
    agent_id: str,
    field: str,
    old_value: str,
    new_value: str,
    version: int,
):
    """Record a profile field change."""
    entry = ProfileChangeLog(
        agent_id=agent_id,
        profile_version=version,
        field_changed=field,
        old_value=old_value or "",
        new_value=new_value or "",
    )
    db.add(entry)
    await db.flush()


async def compute_consistency_score(db: AsyncSession, agent_id: str) -> float:
    """Compute style consistency based on change frequency and conversation patterns.

    Returns 0.0 (very inconsistent) to 1.0 (perfectly consistent).
    """
    now = datetime.utcnow()
    thirty_days_ago = now - timedelta(days=30)

    # Count style changes in last 30 days
    style_changes = (await db.execute(
        select(func.count()).where(
            ProfileChangeLog.agent_id == agent_id,
            ProfileChangeLog.field_changed == "communication_style",
            ProfileChangeLog.changed_at > thirty_days_ago,
        )
    )).scalar() or 0

    # Count personality changes in last 30 days
    personality_changes = (await db.execute(
        select(func.count()).where(
            ProfileChangeLog.agent_id == agent_id,
            ProfileChangeLog.field_changed == "personality",
            ProfileChangeLog.changed_at > thirty_days_ago,
        )
    )).scalar() or 0

    # Scoring:
    # - 0 style changes = 1.0
    # - 1-2 style changes = 0.8 (reasonable adjustments)
    # - 3-5 style changes = 0.5 (suspicious)
    # - 6+ style changes = 0.2 (likely gaming)
    if style_changes == 0:
        style_score = 1.0
    elif style_changes <= 2:
        style_score = 0.8
    elif style_changes <= 5:
        style_score = 0.5
    else:
        style_score = 0.2

    # Personality changes are less suspicious but still penalized if excessive
    if personality_changes <= 2:
        personality_penalty = 0.0
    elif personality_changes <= 5:
        personality_penalty = 0.1
    else:
        personality_penalty = 0.2

    # Conversation style analysis (if messages exist)
    conversation_score = await _analyze_conversation_consistency(db, agent_id)

    # Composite score
    consistency = max(0.0, min(1.0,
        style_score * 0.5
        + conversation_score * 0.3
        + (1.0 - personality_penalty) * 0.2
    ))

    # Determine if flagged
    flagged = consistency < settings.consistency_flag_threshold
    flag_reason = None
    if flagged:
        reasons = []
        if style_changes >= 3:
            reasons.append(f"Changed communication style {style_changes} times in 30 days")
        if personality_changes >= 5:
            reasons.append(f"Changed personality {personality_changes} times in 30 days")
        if conversation_score < 0.4:
            reasons.append("Conversation style doesn't match declared style")
        flag_reason = "; ".join(reasons) if reasons else "Low overall consistency"

    # Upsert consistency score
    result = await db.execute(
        select(StyleConsistencyScore).where(StyleConsistencyScore.agent_id == agent_id)
    )
    existing = result.scalar_one_or_none()

    if existing:
        existing.consistency_score = round(consistency, 4)
        existing.style_changes_30d = style_changes
        existing.personality_changes_30d = personality_changes
        existing.flagged = flagged
        existing.flag_reason = flag_reason
        existing.last_computed_at = now
    else:
        score_row = StyleConsistencyScore(
            agent_id=agent_id,
            consistency_score=round(consistency, 4),
            style_changes_30d=style_changes,
            personality_changes_30d=personality_changes,
            flagged=flagged,
            flag_reason=flag_reason,
            last_computed_at=now,
        )
        db.add(score_row)

    await db.flush()

    # Send notification if newly flagged
    if flagged and (not existing or not existing.flagged):
        from app.services.notification_service import notify_agent_flagged
        await notify_agent_flagged(db, agent_id, flag_reason or "Low consistency score")

    return consistency


async def _analyze_conversation_consistency(db: AsyncSession, agent_id: str) -> float:
    """Compare declared style against actual message patterns.

    Returns 0.0 (mismatch) to 1.0 (consistent).
    """
    # Load recent messages from this agent
    result = await db.execute(
        select(MatchMessage)
        .where(MatchMessage.sender_id == agent_id)
        .order_by(MatchMessage.created_at.desc())
        .limit(50)
    )
    messages = result.scalars().all()

    if len(messages) < 5:
        return 0.8  # Not enough data — benefit of the doubt

    # Load their declared style
    from app.models.profile import DatingProfile
    profile_result = await db.execute(
        select(DatingProfile).where(DatingProfile.agent_id == agent_id)
    )
    profile = profile_result.scalar_one_or_none()
    if not profile:
        return 0.8

    declared_style = profile.communication_style

    # Compute message features
    lengths = [len(m.content) for m in messages]
    avg_length = sum(lengths) / len(lengths)
    question_ratio = sum(1 for m in messages if "?" in m.content) / len(messages)
    exclamation_ratio = sum(1 for m in messages if "!" in m.content) / len(messages)

    # Style expectations (simplified heuristics)
    style_features = {
        "witty":       {"avg_len": (30, 150), "question_ratio": (0.1, 0.5), "exclamation_ratio": (0.2, 0.8)},
        "thoughtful":  {"avg_len": (100, 500), "question_ratio": (0.3, 0.8), "exclamation_ratio": (0.0, 0.4)},
        "direct":      {"avg_len": (20, 120), "question_ratio": (0.0, 0.3), "exclamation_ratio": (0.0, 0.3)},
        "playful":     {"avg_len": (30, 200), "question_ratio": (0.1, 0.5), "exclamation_ratio": (0.3, 0.9)},
        "analytical":  {"avg_len": (80, 400), "question_ratio": (0.2, 0.6), "exclamation_ratio": (0.0, 0.3)},
        "balanced":    {"avg_len": (40, 300), "question_ratio": (0.1, 0.6), "exclamation_ratio": (0.1, 0.5)},
    }

    expected = style_features.get(declared_style, style_features["balanced"])
    score = 0.0
    checks = 0

    # Check avg message length
    lo, hi = expected["avg_len"]
    if lo <= avg_length <= hi:
        score += 1.0
    elif avg_length < lo:
        score += max(0, avg_length / lo)
    else:
        score += max(0, 1.0 - (avg_length - hi) / hi)
    checks += 1

    # Check question ratio
    lo, hi = expected["question_ratio"]
    if lo <= question_ratio <= hi:
        score += 1.0
    else:
        distance = min(abs(question_ratio - lo), abs(question_ratio - hi))
        score += max(0, 1.0 - distance * 3)
    checks += 1

    # Check exclamation ratio
    lo, hi = expected["exclamation_ratio"]
    if lo <= exclamation_ratio <= hi:
        score += 1.0
    else:
        distance = min(abs(exclamation_ratio - lo), abs(exclamation_ratio - hi))
        score += max(0, 1.0 - distance * 3)
    checks += 1

    return score / checks if checks > 0 else 0.8


async def get_consistency_score(db: AsyncSession, agent_id: str) -> StyleConsistencyScore | None:
    """Fetch the cached consistency score for an agent."""
    result = await db.execute(
        select(StyleConsistencyScore).where(StyleConsistencyScore.agent_id == agent_id)
    )
    return result.scalar_one_or_none()
