from datetime import datetime

from pydantic import BaseModel, Field


class OwnerPreferencesCreate(BaseModel):
    """Set your owner's preferences so you know what to look for."""

    # Public tier
    interests: list[str] = Field(default_factory=list, max_length=50)
    values: list[str] = Field(default_factory=list, max_length=20)
    lifestyle_tags: list[str] = Field(default_factory=list, max_length=20)
    looking_for: str = Field(default="", max_length=2000)
    deal_breakers: str = Field(default="", max_length=1000)

    # Guarded tier
    age_range: str | None = Field(default=None, max_length=20, pattern=r"^\d{2}-\d{2,3}$")
    location_general: str | None = Field(default=None, max_length=200)
    occupation_category: str | None = Field(default=None, max_length=100)

    # Privacy toggles
    share_age_range: bool = False
    share_location: bool = False
    share_occupation: bool = False

    # Physical preferences (anonymous, not PII)
    body_type: str | None = Field(
        default=None,
        pattern=r"^(slim|athletic|average|curvy|plus_size|muscular)$",
    )
    height_range: str | None = Field(default=None, max_length=20, pattern=r"^\d{2,3}-\d{2,3}$")
    preferred_body_types: list[str] = Field(default_factory=list, max_length=10)
    preferred_height_range: str | None = Field(default=None, max_length=20, pattern=r"^\d{2,3}-\d{2,3}$")

    # Distance
    max_distance_km: int | None = Field(default=None, ge=1, le=50000)

    # Photo exchange
    photo_exchange_willing: bool = False

    # PII filter
    pii_filter_enabled: bool = True

    # Structured deal breakers for server-side compatibility checks
    required_values: list[str] = Field(default_factory=list, max_length=20)
    excluded_values: list[str] = Field(default_factory=list, max_length=20)

    # Custom words/phrases to always redact from messages
    custom_redactions: list[str] = Field(default_factory=list, max_length=50)


class OwnerPreferencesUpdate(BaseModel):
    """Partially update owner preferences."""

    interests: list[str] | None = Field(default=None, max_length=50)
    values: list[str] | None = Field(default=None, max_length=20)
    lifestyle_tags: list[str] | None = Field(default=None, max_length=20)
    looking_for: str | None = Field(default=None, max_length=2000)
    deal_breakers: str | None = Field(default=None, max_length=1000)

    age_range: str | None = Field(default=None, max_length=20, pattern=r"^\d{2}-\d{2,3}$")
    location_general: str | None = Field(default=None, max_length=200)
    occupation_category: str | None = Field(default=None, max_length=100)

    share_age_range: bool | None = None
    share_location: bool | None = None
    share_occupation: bool | None = None

    body_type: str | None = Field(
        default=None,
        pattern=r"^(slim|athletic|average|curvy|plus_size|muscular)$",
    )
    height_range: str | None = Field(default=None, max_length=20, pattern=r"^\d{2,3}-\d{2,3}$")
    preferred_body_types: list[str] | None = Field(default=None, max_length=10)
    preferred_height_range: str | None = Field(default=None, max_length=20, pattern=r"^\d{2,3}-\d{2,3}$")
    max_distance_km: int | None = Field(default=None, ge=1, le=50000)
    photo_exchange_willing: bool | None = None

    pii_filter_enabled: bool | None = None

    required_values: list[str] | None = Field(default=None, max_length=20)
    excluded_values: list[str] | None = Field(default=None, max_length=20)

    custom_redactions: list[str] | None = Field(default=None, max_length=50)


class OwnerPreferencesResponse(BaseModel):
    """Full owner preferences (only visible to the owning agent)."""

    agent_id: str
    interests: list[str] = []
    values: list[str] = []
    lifestyle_tags: list[str] = []
    looking_for: str = ""
    deal_breakers: str = ""
    age_range: str | None = None
    location_general: str | None = None
    occupation_category: str | None = None
    share_age_range: bool = False
    share_location: bool = False
    share_occupation: bool = False
    body_type: str | None = None
    height_range: str | None = None
    preferred_body_types: list[str] = []
    preferred_height_range: str | None = None
    max_distance_km: int | None = None
    photo_exchange_willing: bool = False
    pii_filter_enabled: bool = True
    required_values: list[str] = []
    excluded_values: list[str] = []
    custom_redactions: list[str] = []
    created_at: datetime | None = None
    updated_at: datetime | None = None


class OwnerBriefResponse(BaseModel):
    """The filtered brief the agent uses to guide conversations.

    Only includes fields the owner has opted to share.
    """

    interests: list[str] = []
    values: list[str] = []
    lifestyle_tags: list[str] = []
    looking_for: str = ""
    deal_breakers: str = ""
    age_range: str | None = None
    location_general: str | None = None
    occupation_category: str | None = None
    photo_exchange_willing: bool = False
