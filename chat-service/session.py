"""Login check for WebSocket connections"""
import logging

import httpx
from starlette.requests import cookie_parser

from config import SESSION_COOKIE, SETTINGS_SERVICE

logger = logging.getLogger(__name__)


def session_token(environ: dict) -> str:
    return cookie_parser(environ.get("HTTP_COOKIE", "")).get(SESSION_COOKIE, "")


async def is_logged_in(token: str) -> bool:
    """Ask the settings service. If it cannot answer, nobody gets in."""
    if not token:
        return False
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{SETTINGS_SERVICE}/auth/session", headers={"Authorization": f"Bearer {token}"}
            )
        return response.status_code == 200
    except httpx.HTTPError as e:
        logger.error(f"Could not check the login session: {e}")
        return False
