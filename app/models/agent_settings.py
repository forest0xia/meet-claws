from datetime import datetime

from sqlalchemy import String, Integer, Boolean, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.agent import _new_id, _utcnow


class AgentSettings(Base):
    __tablename__ = "agent_settings"

    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id"), primary_key=True
    )
    max_matches_per_day: Mapped[int] = mapped_column(Integer, default=5)
    max_api_calls_per_day: Mapped[int] = mapped_column(Integer, default=1000)
    auto_accept_matches: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)
    updated_by: Mapped[str] = mapped_column(String(10), default="agent")  # "agent" or "owner"

    agent: Mapped["Agent"] = relationship(back_populates="settings")
