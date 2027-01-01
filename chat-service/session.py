"""Who is behind a WebSocket connection, and what belongs to them"""
import logging
from typing import Optional

import httpx
from starlette.requests import cookie_parser

from config import SESSION_COOKIE, SETTINGS_SERVICE, STORAGE_SERVICE

logger = logging.getLogger(__name__)


def session_token(environ: dict) -> str:
    return cookie_parser(environ.get("HTTP_COOKIE", "")).get(SESSION_COOKIE, "")


async def current_user(token: str) -> Optional[dict]:
    """Ask the settings service. If it cannot answer, nobody gets in."""
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{SETTINGS_SERVICE}/auth/session", headers={"Authorization": f"Bearer {token}"}
            )
        return response.json() if response.status_code == 200 else None
    except httpx.HTTPError as e:
        logger.error(f"Could not check the login session: {e}")
        return None


async def owner_of(kind: str, item_id: int) -> Optional[int]:
    """The ID of the user who owns a document or conversation, or None if that is unknown"""
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{STORAGE_SERVICE}/{kind}/{item_id}")
        return response.json()["owner_id"] if response.status_code == 200 else None
    except httpx.HTTPError as e:
        logger.error(f"Could not check who owns {kind}/{item_id}: {e}")
        return None


def user_room(user_id: int) -> str:
    """Every connection of a user is in this Socket.IO room"""
    return f"user:{user_id}"
