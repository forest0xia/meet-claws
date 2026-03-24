from datetime import datetime

from sqlalchemy import String, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.agent import _new_id, _utcnow


class MatchingPoolEntry(Base):
    __tablename__ = "matching_pool"
    __table_args__ = (
        Index("ix_pool_status", "status"),
        Index("ix_pool_agent_status", "agent_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"), index=True)
    communication_style_pref: Mapped[str | None] = mapped_column(String(20), nullable=True)
    availability_pref: Mapped[str | None] = mapped_column(String(20), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="waiting")  # waiting, matched, expired
    matched_session_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("match_sessions.id"), nullable=True
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
