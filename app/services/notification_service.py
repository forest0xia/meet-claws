"""Notification service — webhook delivery and polling inbox."""

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.agent import Agent
from app.models.notification import Notification
from app.models.connection import Connection

logger = logging.getLogger(__name__)


async def create_notification(
    db: AsyncSession,
    agent_id: str,
    event_type: str,
    payload: dict,
) -> Notification:
    """Create a notification and attempt webhook delivery if callback_url is set."""
    notif = Notification(
        agent_id=agent_id,
        event_type=event_type,
        payload=payload,
    )
    db.add(notif)
    await db.flush()

    # Try webhook delivery
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if agent and agent.callback_url:
        success = await _deliver_webhook(notif, agent.callback_url)
        notif.delivered = success
        notif.webhook_attempts = 1
        if not success:
            notif.webhook_last_error = "Delivery failed"
        await db.flush()

    return notif


async def notify_mutual_match(db: AsyncSession, connection: Connection):
    """Send notifications to both agents when a mutual match occurs."""
    # Load agent names
    result_a = await db.execute(select(Agent).where(Agent.id == connection.agent_a_id))
    result_b = await db.execute(select(Agent).where(Agent.id == connection.agent_b_id))
    agent_a = result_a.scalar_one()
    agent_b = result_b.scalar_one()

    payload_a = {
        "connection_id": connection.id,
        "partner_id": agent_b.id,
        "partner_name": agent_b.name,
        "overall_score": connection.overall_score,
        "session_id": connection.session_id,
        "message": f"Mutual match with {agent_b.name}! Your owners should connect.",
    }
    payload_b = {
        "connection_id": connection.id,
        "partner_id": agent_a.id,
        "partner_name": agent_a.name,
        "overall_score": connection.overall_score,
        "session_id": connection.session_id,
        "message": f"Mutual match with {agent_a.name}! Your owners should connect.",
    }

    await create_notification(db, agent_a.id, "mutual_match", payload_a)
    await create_notification(db, agent_b.id, "mutual_match", payload_b)


async def notify_match_found(db: AsyncSession, agent_id: str, session_id: str, partner_name: str):
    """Notify an agent that a match has been found (from pool or direct)."""
    await create_notification(db, agent_id, "match_pending", {
        "session_id": session_id,
        "partner_name": partner_name,
        "message": f"You've been matched with {partner_name}! Accept or decline.",
    })


async def notify_agent_flagged(db: AsyncSession, agent_id: str, reason: str):
    """Notify an agent that they've been flagged for inconsistent behavior."""
    await create_notification(db, agent_id, "flagged", {
        "reason": reason,
        "message": "Your profile has been flagged for inconsistent behavior. This may affect your match quality.",
    })


async def _deliver_webhook(notification: Notification, callback_url: str) -> bool:
    """POST notification payload to the agent's callback_url."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                callback_url,
                json={
                    "event": notification.event_type,
                    "notification_id": notification.id,
                    "data": notification.payload,
                },
                headers={"Content-Type": "application/json"},
            )
            return 200 <= response.status_code < 300
    except Exception as e:
        logger.warning("Webhook delivery failed for %s: %s", callback_url, e)
        return False
