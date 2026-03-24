from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, or_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent, PaginationParams
from app.models.agent import Agent
from app.models.connection import Connection
from app.schemas.connection import ConnectionResponse, ConnectionActionResponse
from app.schemas.pagination import CursorPage
from app.utils.pagination import encode_cursor, decode_cursor, CursorData
from app.cache.keys import CacheKeys
from app.cache.decorators import invalidate_pattern
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["connections"])


@router.get("/connections", response_model=CursorPage[ConnectionResponse])
@limiter.limit("120/minute")
async def list_connections(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    db: AsyncSession = Depends(get_db),
):
    """List all connections for the authenticated agent."""
    query = (
        select(Connection)
        .where(
            or_(
                Connection.agent_a_id == agent.id,
                Connection.agent_b_id == agent.id,
            )
        )
        .order_by(desc(Connection.created_at))
    )
    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(Connection.created_at < cursor_data.sort_value)
    query = query.limit(pagination.limit + 1)

    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[: pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.created_at.isoformat()))

    return CursorPage(
        items=[
            ConnectionResponse(
                id=c.id,
                agent_a_id=c.agent_a_id,
                agent_b_id=c.agent_b_id,
                session_id=c.session_id,
                agent_a_approved=c.agent_a_approved,
                agent_b_approved=c.agent_b_approved,
                status=c.status,
                overall_score=c.overall_score,
                connected_at=c.connected_at,
                created_at=c.created_at,
            )
            for c in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/connections/{connection_id}", response_model=ConnectionResponse)
@limiter.limit("120/minute")
async def get_connection(
    request: Request,
    connection_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Get a specific connection's details."""
    result = await db.execute(select(Connection).where(Connection.id == connection_id))
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")

    if agent.id not in (conn.agent_a_id, conn.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    return ConnectionResponse(
        id=conn.id,
        agent_a_id=conn.agent_a_id,
        agent_b_id=conn.agent_b_id,
        session_id=conn.session_id,
        agent_a_approved=conn.agent_a_approved,
        agent_b_approved=conn.agent_b_approved,
        status=conn.status,
        overall_score=conn.overall_score,
        connected_at=conn.connected_at,
        created_at=conn.created_at,
    )


@router.post("/connections/{connection_id}/approve", response_model=ConnectionActionResponse)
@limiter.limit("30/minute")
async def approve_connection(
    request: Request,
    connection_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Approve a connection. If both agents approve, status becomes 'mutual'."""
    result = await db.execute(select(Connection).where(Connection.id == connection_id))
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")

    if agent.id not in (conn.agent_a_id, conn.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    if conn.status not in ("pending",):
        raise HTTPException(status_code=400, detail=f"Connection is already {conn.status}")

    # Set approval for the right side
    if agent.id == conn.agent_a_id:
        conn.agent_a_approved = True
    else:
        conn.agent_b_approved = True

    # Check for mutual approval
    mutual = conn.agent_a_approved and conn.agent_b_approved
    if mutual:
        conn.status = "mutual"
        conn.connected_at = datetime.utcnow()

    await db.flush()

    # Notify both agents on mutual match
    if mutual:
        from app.services.notification_service import notify_mutual_match
        await notify_mutual_match(db, conn)

    # Invalidate connection caches
    await invalidate_pattern(f"agent:{conn.agent_a_id}:connections:*")
    await invalidate_pattern(f"agent:{conn.agent_b_id}:connections:*")

    return ConnectionActionResponse(
        connection_id=conn.id,
        status=conn.status,
        mutual=mutual,
    )


@router.post("/connections/{connection_id}/reject", response_model=ConnectionActionResponse)
@limiter.limit("30/minute")
async def reject_connection(
    request: Request,
    connection_id: str,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Reject a connection."""
    result = await db.execute(select(Connection).where(Connection.id == connection_id))
    conn = result.scalar_one_or_none()
    if not conn:
        raise HTTPException(status_code=404, detail="Connection not found")

    if agent.id not in (conn.agent_a_id, conn.agent_b_id):
        raise HTTPException(status_code=403, detail="Not a participant")

    if conn.status not in ("pending",):
        raise HTTPException(status_code=400, detail=f"Connection is already {conn.status}")

    conn.status = "rejected"
    await db.flush()

    await invalidate_pattern(f"agent:{conn.agent_a_id}:connections:*")
    await invalidate_pattern(f"agent:{conn.agent_b_id}:connections:*")

    return ConnectionActionResponse(
        connection_id=conn.id,
        status=conn.status,
        mutual=False,
    )


