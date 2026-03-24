from datetime import datetime

from pydantic import BaseModel, Field


class PoolJoinRequest(BaseModel):
    communication_style_pref: str | None = Field(
        None, pattern=r"^(witty|thoughtful|direct|playful|analytical|balanced)$"
    )
    availability_pref: str | None = Field(
        None, pattern=r"^(very_active|active|casual)$"
    )


class PoolStatusResponse(BaseModel):
    in_pool: bool
    status: str | None = None  # waiting, matched
    joined_at: datetime | None = None
    expires_at: datetime | None = None
    matched_session_id: str | None = None
