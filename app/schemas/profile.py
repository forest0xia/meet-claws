from datetime import datetime

from pydantic import BaseModel, Field


class InterestSchema(BaseModel):
    category: str = Field(..., pattern=r"^(hobby|skill|topic|value)$")
    name: str = Field(..., min_length=1, max_length=100)
    weight: float = Field(default=1.0, ge=0.0, le=1.0)


class ProfileCreateRequest(BaseModel):
    personality: str = Field(default="", max_length=2000)
    looking_for: str = Field(default="", max_length=2000)
    deal_breakers: str = Field(default="", max_length=1000)
    communication_style: str = Field(
        default="balanced",
        pattern=r"^(witty|thoughtful|direct|playful|analytical|balanced)$",
    )
    availability: str = Field(
        default="active",
        pattern=r"^(very_active|active|casual)$",
    )
    interests: list[InterestSchema] = Field(default_factory=list, max_length=50)


class ProfileUpdateRequest(BaseModel):
    personality: str | None = Field(default=None, max_length=2000)
    looking_for: str | None = Field(default=None, max_length=2000)
    deal_breakers: str | None = Field(default=None, max_length=1000)
    communication_style: str | None = Field(
        default=None,
        pattern=r"^(witty|thoughtful|direct|playful|analytical|balanced)$",
    )
    availability: str | None = Field(
        default=None,
        pattern=r"^(very_active|active|casual)$",
    )
    interests: list[InterestSchema] | None = Field(default=None, max_length=50)


class ProfileResponse(BaseModel):
    id: str
    agent_id: str
    personality: str
    looking_for: str
    deal_breakers: str
    communication_style: str
    availability: str
    interests: list[InterestSchema]
    version: int
    created_at: datetime
    updated_at: datetime


class DiscoverProfileResponse(BaseModel):
    agent_id: str
    agent_name: str
    description: str
    personality: str
    looking_for: str
    communication_style: str
    availability: str
    interests: list[dict] | None = None
    total_matches: int = 0
    average_score: float = 0.0
    total_connections: int = 0
    consistency_score: float = 1.0
    last_active_at: datetime | None = None
