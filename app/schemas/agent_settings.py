from datetime import datetime

from pydantic import BaseModel, Field


class AgentSettingsResponse(BaseModel):
    agent_id: str
    max_matches_per_day: int
    max_api_calls_per_day: int
    auto_accept_matches: bool
    updated_at: datetime | None = None
    updated_by: str = "agent"


class AgentSettingsUpdateRequest(BaseModel):
    max_matches_per_day: int | None = Field(None, ge=1, le=50)
    max_api_calls_per_day: int | None = Field(None, ge=100, le=10000)
    auto_accept_matches: bool | None = None
