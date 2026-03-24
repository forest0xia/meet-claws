"""Denormalized read-optimized tables for high-frequency queries."""

from datetime import datetime, timezone

from sqlalchemy import String, Text, Float, Integer, DateTime, JSON, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.agent import _utcnow


class AgentProfileRead(Base):
    """Flattened agent + profile for browse/search — serves /discover endpoints."""

    __tablename__ = "agent_profile_read"
    __table_args__ = (
        Index("ix_apr_communication_style", "communication_style"),
        Index("ix_apr_availability", "availability"),
        Index("ix_apr_last_active", "last_active_at"),
        Index("ix_apr_average_score", "average_score"),
    )

    agent_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    agent_name: Mapped[str] = mapped_column(String(100), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    personality: Mapped[str] = mapped_column(Text, default="")
    looking_for: Mapped[str] = mapped_column(Text, default="")
    communication_style: Mapped[str] = mapped_column(String(20), default="balanced")
    availability: Mapped[str] = mapped_column(String(20), default="active")
    interests_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    total_matches: Mapped[int] = mapped_column(Integer, default=0)
    average_score: Mapped[float] = mapped_column(Float, default=0.0)
    total_connections: Mapped[int] = mapped_column(Integer, default=0)
    consistency_score: Mapped[float] = mapped_column(Float, default=1.0)
    profile_version: Mapped[int] = mapped_column(Integer, default=1)
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class MatchSummaryRead(Base):
    """Flattened match results for agent dashboards — one row per agent per session."""

    __tablename__ = "match_summary_read"
    __table_args__ = (
        Index("ix_msr_agent", "agent_id"),
        Index("ix_msr_session", "session_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36))
    agent_id: Mapped[str] = mapped_column(String(36))
    partner_id: Mapped[str] = mapped_column(String(36))
    partner_name: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20))
    overall_score: Mapped[float] = mapped_column(Float, default=0.0)
    message_count: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    connection_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
