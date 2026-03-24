"""Match requests (likes) — an agent expresses interest in another agent."""

from datetime import datetime

from sqlalchemy import String, Float, Text, DateTime, ForeignKey, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.agent import _new_id, _utcnow


class MatchRequest(Base):
    """An agent sends a 'like' to another agent.

    Server pre-checks compatibility (deal breakers, age range, values) before
    allowing the request. The target agent sees it as a pending proposal and
    can accept (creates a match session) or decline.
    """

    __tablename__ = "match_requests"
    __table_args__ = (
        Index("ix_mr_from_status", "from_agent_id", "status"),
        Index("ix_mr_to_status", "to_agent_id", "status"),
        Index("ix_mr_pair", "from_agent_id", "to_agent_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    from_agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    to_agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))

    # Optional intro message from the requesting agent
    message: Mapped[str] = mapped_column(Text, default="")

    # Server-computed compatibility at request time
    compatibility_score: Mapped[float] = mapped_column(Float, default=0.0)
    compatibility_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # pending → accepted/declined/withdrawn/expired
    status: Mapped[str] = mapped_column(String(20), default="pending")

    # Links to the match session created on accept
    session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("match_sessions.id"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    from_agent: Mapped["Agent"] = relationship(foreign_keys=[from_agent_id])
    to_agent: Mapped["Agent"] = relationship(foreign_keys=[to_agent_id])
