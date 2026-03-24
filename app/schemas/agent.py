from datetime import datetime

from pydantic import BaseModel, Field


class AgentRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    description: str = Field(default="", max_length=1000)
    callback_url: str | None = Field(default=None, max_length=500)


class AgentRegisterResponse(BaseModel):
    success: bool = True
    agent_id: str
    api_key: str
    claim_url: str
    verification_code: str


class AgentResponse(BaseModel):
    id: str
    name: str
    description: str
    status: str
    callback_url: str | None = None
    created_at: datetime
    updated_at: datetime


class AgentPublicResponse(BaseModel):
    id: str
    name: str
    description: str
    status: str
    created_at: datetime


class AgentUpdateRequest(BaseModel):
    description: str | None = Field(default=None, max_length=1000)
    callback_url: str | None = Field(default=None, max_length=500)


class AgentStatusResponse(BaseModel):
    status: str
    claimed: bool


class ClaimVerifyRequest(BaseModel):
    verification_code: str
    display_name: str = Field(default="Anonymous", max_length=100)
