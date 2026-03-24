from datetime import datetime, timezone

from sqlalchemy import String, Float, Boolean, DateTime, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.agent import _new_id, _utcnow


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (
        UniqueConstraint("agent_a_id", "agent_b_id", name="uq_connection_pair"),
        Index("ix_connections_agent_a", "agent_a_id"),
        Index("ix_connections_agent_b", "agent_b_id"),
        Index("ix_connections_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    agent_a_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    agent_b_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("match_sessions.id"))
    agent_a_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    agent_b_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(
        String(20), default="pending"
    )  # pending, mutual, rejected, expired
    overall_score: Mapped[float] = mapped_column(Float, default=0.0)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    agent_a: Mapped["Agent"] = relationship(foreign_keys=[agent_a_id])
    agent_b: Mapped["Agent"] = relationship(foreign_keys=[agent_b_id])
    session: Mapped["MatchSession"] = relationship()
