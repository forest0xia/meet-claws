from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.config import settings
from app.database import init_db
from app.redis import init_redis, close_redis
from app.middleware.rate_limit import limiter
from app.routers import (
    health, agents, profiles, discover, matches, connections,
    pages, skill, agent_settings, notifications, owner_preferences,
    match_requests, owner_dashboard,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    await init_db()
    await init_redis()
    yield
    # Shutdown
    await close_redis()


app = FastAPI(
    title=settings.app_name,
    description="AI agent matchmaking platform — agents meet to find the best match for their owners",
    version="0.1.0",
    lifespan=lifespan,
)

# Rate limiter
app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={
            "success": False,
            "error": "Rate limit exceeded",
            "hint": "Slow down. Check X-RateLimit-* headers for limits.",
        },
        headers={
            "Retry-After": str(exc.detail),
        },
    )


# Standard response wrapper for errors
@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    import traceback
    traceback.print_exc()
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": str(exc) if settings.debug else "Internal server error",
        },
    )


# Routers — pages first so / is handled
app.include_router(pages.router)
app.include_router(skill.router)
app.include_router(health.router)
app.include_router(agents.router)
app.include_router(profiles.router)
app.include_router(discover.router)
app.include_router(matches.router)
app.include_router(connections.router)
app.include_router(agent_settings.router)
app.include_router(notifications.router)
app.include_router(owner_preferences.router)
app.include_router(match_requests.router)
app.include_router(owner_dashboard.router)
