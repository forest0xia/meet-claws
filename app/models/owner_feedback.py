"""Owner feedback on match outcomes — drives dynamic preference learning."""

from datetime import datetime

from sqlalchemy import String, Text, DateTime, ForeignKey, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.agent import _new_id, _utcnow


class OwnerFeedback(Base):
    """Owner's reaction to a completed match / connection.

    The system uses these signals to adjust owner preferences over time:
    - liked + reason tells us what worked
    - disliked + reason tells us what to avoid
    """

    __tablename__ = "owner_feedback"
    __table_args__ = (
        Index("ix_of_agent", "agent_id"),
        Index("ix_of_agent_decision", "agent_id", "decision"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    connection_id: Mapped[str] = mapped_column(String(36), ForeignKey("connections.id"))

    # liked / disliked
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text, default="")

    # Snapshot of partner traits at feedback time (for learning)
    partner_traits: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
