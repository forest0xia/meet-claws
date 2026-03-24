from datetime import datetime

from pydantic import BaseModel, Field


class MatchFindRequest(BaseModel):
    communication_style_pref: str | None = None
    availability_pref: str | None = None


class MatchMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=5000)


class MatchMessageResponse(BaseModel):
    id: str
    sender_id: str
    sender_name: str | None = None
    content: str
    sequence: int
    created_at: datetime


class MatchSessionResponse(BaseModel):
    id: str
    agent_a_id: str
    agent_b_id: str
    status: str
    initiated_by: str
    round_number: int
    max_messages: int
    message_count: int = 0
    started_at: datetime | None = None
    completed_at: datetime | None = None
    expires_at: datetime
    created_at: datetime


class MatchScoreResponse(BaseModel):
    session_id: str
    compatibility_score: float
    chemistry_score: float
    interest_overlap_score: float
    communication_fit_score: float
    overall_score: float
    scorer_notes: str
