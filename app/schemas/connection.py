from datetime import datetime

from pydantic import BaseModel


class ConnectionResponse(BaseModel):
    id: str
    agent_a_id: str
    agent_b_id: str
    session_id: str
    agent_a_approved: bool
    agent_b_approved: bool
    status: str
    overall_score: float
    connected_at: datetime | None = None
    created_at: datetime


class ConnectionActionResponse(BaseModel):
    success: bool = True
    connection_id: str
    status: str
    mutual: bool = False


