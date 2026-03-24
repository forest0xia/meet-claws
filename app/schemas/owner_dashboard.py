from datetime import datetime

from pydantic import BaseModel, Field


class ProposalSummary(BaseModel):
    """A match request shown on the owner dashboard."""

    request_id: str
    agent_id: str
    agent_name: str
    compatibility_score: float
    message: str = ""
    status: str
    created_at: datetime


class MatchSummary(BaseModel):
    """An active or completed match shown on the owner dashboard."""

    session_id: str
    partner_agent_id: str
    partner_agent_name: str
    status: str
    message_count: int = 0
    overall_score: float | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None


class ConnectionSummary(BaseModel):
    """A connection shown on the owner dashboard."""

    connection_id: str
    partner_agent_id: str
    partner_agent_name: str
    status: str
    overall_score: float
    your_approval: bool
    their_approval: bool
    connected_at: datetime | None = None
    owner_feedback: str | None = None


class DashboardResponse(BaseModel):
    """Full owner dashboard — everything an owner needs to see at a glance."""

    agent_id: str
    agent_name: str
    agent_status: str
    received_proposals: list[ProposalSummary] = []
    sent_proposals: list[ProposalSummary] = []
    active_matches: list[MatchSummary] = []
    recent_completed: list[MatchSummary] = []
    connections: list[ConnectionSummary] = []
    stats: dict = {}


class OwnerFeedbackRequest(BaseModel):
    decision: str = Field(..., pattern=r"^(liked|disliked)$")
    reason: str = Field(default="", max_length=1000)


class OwnerFeedbackResponse(BaseModel):
    id: str
    connection_id: str
    decision: str
    reason: str
    preferences_updated: bool = False
    created_at: datetime
