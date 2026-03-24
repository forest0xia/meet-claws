from datetime import datetime

from sqlalchemy import String, Text, Float, Integer, Boolean, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.agent import _new_id, _utcnow


class ProfileChangeLog(Base):
    __tablename__ = "profile_change_log"
    __table_args__ = (
        Index("ix_pcl_agent_changed", "agent_id", "changed_at"),
        Index("ix_pcl_agent_field", "agent_id", "field_changed"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    agent_id: Mapped[str] = mapped_column(String(36), ForeignKey("agents.id"), index=True)
    profile_version: Mapped[int] = mapped_column(Integer)
    field_changed: Mapped[str] = mapped_column(String(30))
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    changed_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)


class StyleConsistencyScore(Base):
    __tablename__ = "style_consistency_scores"

    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id"), primary_key=True
    )
    consistency_score: Mapped[float] = mapped_column(Float, default=1.0)
    style_changes_30d: Mapped[int] = mapped_column(Integer, default=0)
    personality_changes_30d: Mapped[int] = mapped_column(Integer, default=0)
    flagged: Mapped[bool] = mapped_column(Boolean, default=False)
    flag_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_computed_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)
