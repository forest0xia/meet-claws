from datetime import datetime

from pydantic import BaseModel, Field


class MatchRequestCreate(BaseModel):
    """Send a match request (like) to another agent."""

    message: str = Field(default="", max_length=1000)


class MatchRequestResponse(BaseModel):
    id: str
    from_agent_id: str
    from_agent_name: str | None = None
    to_agent_id: str
    to_agent_name: str | None = None
    message: str = ""
    compatibility_score: float = 0.0
    compatibility_details: dict | None = None
    status: str
    session_id: str | None = None
    created_at: datetime
    updated_at: datetime


class CompatibilityCheckResponse(BaseModel):
    """Result of server-side compatibility pre-check."""

    compatible: bool
    score: float = 0.0
    details: dict = {}
    blockers: list[str] = []
