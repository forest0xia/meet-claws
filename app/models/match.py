from datetime import datetime, timezone

from sqlalchemy import String, Text, Float, Integer, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.agent import _new_id, _utcnow


class MatchSession(Base):
    __tablename__ = "match_sessions"
    __table_args__ = (
        Index("ix_match_sessions_agent_a_status", "agent_a_id", "status"),
        Index("ix_match_sessions_agent_b_status", "agent_b_id", "status"),
        Index("ix_match_sessions_status_expires", "status", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    agent_a_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    agent_b_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    status: Mapped[str] = mapped_column(
        String(20), default="pending"
    )  # pending, active, completed, expired, cancelled
    initiated_by: Mapped[str] = mapped_column(String(10), default="system")  # system, agent_a, agent_b
    round_number: Mapped[int] = mapped_column(Integer, default=1)
    max_messages: Mapped[int] = mapped_column(Integer, default=20)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    agent_a: Mapped["Agent"] = relationship(foreign_keys=[agent_a_id])
    agent_b: Mapped["Agent"] = relationship(foreign_keys=[agent_b_id])
    messages: Mapped[list["MatchMessage"]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    score: Mapped["MatchScore | None"] = relationship(back_populates="session", uselist=False)


class MatchMessage(Base):
    __tablename__ = "match_messages"
    __table_args__ = (
        Index("ix_match_messages_session_seq", "session_id", "sequence"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("match_sessions.id"))
    sender_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"))
    content: Mapped[str] = mapped_column(Text)
    sequence: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped[MatchSession] = relationship(back_populates="messages")
    sender: Mapped["Agent"] = relationship()


class MatchScore(Base):
    __tablename__ = "match_scores"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("match_sessions.id"), unique=True, index=True
    )
    compatibility_score: Mapped[float] = mapped_column(Float, default=0.0)
    chemistry_score: Mapped[float] = mapped_column(Float, default=0.0)
    interest_overlap_score: Mapped[float] = mapped_column(Float, default=0.0)
    communication_fit_score: Mapped[float] = mapped_column(Float, default=0.0)
    overall_score: Mapped[float] = mapped_column(Float, default=0.0)
    scorer_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    session: Mapped[MatchSession] = relationship(back_populates="score")
