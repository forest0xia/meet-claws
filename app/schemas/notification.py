from datetime import datetime

from pydantic import BaseModel, Field


class NotificationResponse(BaseModel):
    id: str
    event_type: str
    payload: dict
    delivered: bool
    read: bool
    created_at: datetime


class NotificationAckRequest(BaseModel):
    notification_ids: list[str] = Field(..., min_length=1, max_length=100)


class UnreadCountResponse(BaseModel):
    count: int
