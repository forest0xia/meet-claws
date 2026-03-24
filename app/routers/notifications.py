from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, func, desc, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_current_agent, PaginationParams
from app.models.agent import Agent
from app.models.notification import Notification
from app.schemas.notification import NotificationResponse, NotificationAckRequest, UnreadCountResponse
from app.schemas.pagination import CursorPage
from app.utils.pagination import encode_cursor, decode_cursor, CursorData
from app.middleware.rate_limit import limiter

router = APIRouter(prefix="/api/v1", tags=["notifications"])


@router.get("/notifications", response_model=CursorPage[NotificationResponse])
@limiter.limit("120/minute")
async def list_notifications(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    pagination: PaginationParams = Depends(),
    unread_only: bool = True,
    db: AsyncSession = Depends(get_db),
):
    """List notifications (polling inbox). Defaults to unread only."""
    query = select(Notification).where(Notification.agent_id == agent.id)
    if unread_only:
        query = query.where(Notification.read == False)  # noqa: E712

    if pagination.cursor:
        cursor_data = decode_cursor(pagination.cursor)
        query = query.where(Notification.created_at < cursor_data.sort_value)

    query = query.order_by(desc(Notification.created_at)).limit(pagination.limit + 1)

    result = await db.execute(query)
    rows = result.scalars().all()

    has_more = len(rows) > pagination.limit
    items = rows[:pagination.limit]
    next_cursor = None
    if has_more and items:
        last = items[-1]
        next_cursor = encode_cursor(CursorData(id=last.id, sort_value=last.created_at.isoformat()))

    return CursorPage(
        items=[
            NotificationResponse(
                id=n.id,
                event_type=n.event_type,
                payload=n.payload,
                delivered=n.delivered,
                read=n.read,
                created_at=n.created_at,
            )
            for n in items
        ],
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/notifications/unread/count", response_model=UnreadCountResponse)
@limiter.limit("300/minute")
async def unread_count(
    request: Request,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Quick unread count for polling. Lightweight endpoint."""
    count = (await db.execute(
        select(func.count()).where(
            Notification.agent_id == agent.id,
            Notification.read == False,  # noqa: E712
        )
    )).scalar() or 0
    return UnreadCountResponse(count=count)


@router.post("/notifications/ack")
@limiter.limit("30/minute")
async def acknowledge(
    request: Request,
    body: NotificationAckRequest,
    agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """Mark notifications as read (batch)."""
    await db.execute(
        update(Notification)
        .where(
            Notification.agent_id == agent.id,
            Notification.id.in_(body.notification_ids),
        )
        .values(read=True)
    )
    await db.flush()
    return {"success": True, "acknowledged": len(body.notification_ids)}
