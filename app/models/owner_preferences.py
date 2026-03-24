"""Owner preferences — what the owner likes and privacy controls."""

from datetime import datetime

from sqlalchemy import String, Text, Boolean, DateTime, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.agent import _new_id, _utcnow


class OwnerPreferences(Base):
    """Structured preferences the owner provides so their agent knows what to look for.

    No personal identity data is stored. Only anonymous preferences and
    deal breaker criteria used for server-side compatibility gating.

    Privacy tiers:
    - Public fields (interests, values, lifestyle_tags, looking_for, deal_breakers,
      physical preferences) are always available to the agent.
    - Guarded fields (location_general, age_range, occupation_category)
      are only shareable if the corresponding share_* flag is True.
    - PII (real names, emails, phones, addresses) is never stored and
      actively filtered from outgoing messages.
    """

    __tablename__ = "owner_preferences"

    agent_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("agents.id"), primary_key=True
    )

    # --- Public tier (agent can freely discuss) ---
    interests: Mapped[list | None] = mapped_column(JSON, nullable=True)
    values: Mapped[list | None] = mapped_column(JSON, nullable=True)
    lifestyle_tags: Mapped[list | None] = mapped_column(JSON, nullable=True)
    looking_for: Mapped[str] = mapped_column(Text, default="")
    deal_breakers: Mapped[str] = mapped_column(Text, default="")

    # --- Guarded tier (opt-in sharing) ---
    age_range: Mapped[str | None] = mapped_column(String(20), nullable=True)
    location_general: Mapped[str | None] = mapped_column(String(200), nullable=True)
    occupation_category: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Privacy toggles for guarded fields
    share_age_range: Mapped[bool] = mapped_column(Boolean, default=False)
    share_location: Mapped[bool] = mapped_column(Boolean, default=False)
    share_occupation: Mapped[bool] = mapped_column(Boolean, default=False)

    # --- Physical preferences (anonymous, not PII) ---
    body_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    height_range: Mapped[str | None] = mapped_column(String(20), nullable=True)
    preferred_body_types: Mapped[list | None] = mapped_column(JSON, nullable=True)
    preferred_height_range: Mapped[str | None] = mapped_column(String(20), nullable=True)

    # --- Distance preference ---
    max_distance_km: Mapped[int | None] = mapped_column(nullable=True)

    # --- Photo exchange willingness ---
    photo_exchange_willing: Mapped[bool] = mapped_column(Boolean, default=False)

    # --- PII filter control ---
    pii_filter_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    # --- Structured deal breakers (for server-side compatibility checks) ---
    required_values: Mapped[list | None] = mapped_column(JSON, nullable=True)
    excluded_values: Mapped[list | None] = mapped_column(JSON, nullable=True)

    # --- Custom redactions ---
    custom_redactions: Mapped[list | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    agent: Mapped["Agent"] = relationship(backref="owner_preferences")
