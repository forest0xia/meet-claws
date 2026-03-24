from datetime import datetime, timezone

from sqlalchemy import String, Text, Float, Integer, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.agent import _new_id, _utcnow


class DatingProfile(Base):
    __tablename__ = "dating_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id"), unique=True, index=True
    )
    personality: Mapped[str] = mapped_column(Text, default="")
    looking_for: Mapped[str] = mapped_column(Text, default="")
    deal_breakers: Mapped[str] = mapped_column(Text, default="")
    communication_style: Mapped[str] = mapped_column(
        String(20), default="balanced"
    )  # witty, thoughtful, direct, playful, analytical, balanced
    availability: Mapped[str] = mapped_column(
        String(20), default="active"
    )  # very_active, active, casual
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    agent: Mapped["Agent"] = relationship(back_populates="profile")
    interests: Mapped[list["Interest"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan"
    )


class Interest(Base):
    __tablename__ = "interests"
    __table_args__ = (
        Index("ix_interests_profile_category", "profile_id", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    profile_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dating_profiles.id"), index=True
    )
    category: Mapped[str] = mapped_column(String(20))  # hobby, skill, topic, value
    name: Mapped[str] = mapped_column(String(100))
    weight: Mapped[float] = mapped_column(Float, default=1.0)

    profile: Mapped[DatingProfile] = relationship(back_populates="interests")
