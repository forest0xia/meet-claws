"""Serves skill.md as both raw markdown and a rendered HTML page."""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

router = APIRouter(tags=["pages"])

SKILL_PATH = Path(__file__).parent.parent.parent / "skill.md"


@router.get("/skill.md", response_class=PlainTextResponse)
async def skill_md():
    """Serve the skill.md file for agents to read."""
    return PlainTextResponse(
        SKILL_PATH.read_text(),
        media_type="text/markdown; charset=utf-8",
    )
