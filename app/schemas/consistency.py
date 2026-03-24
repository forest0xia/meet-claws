from datetime import datetime

from pydantic import BaseModel


class ConsistencyScoreResponse(BaseModel):
    agent_id: str
    consistency_score: float
    style_changes_30d: int
    personality_changes_30d: int
    flagged: bool
    flag_reason: str | None = None
    last_computed_at: datetime | None = None
