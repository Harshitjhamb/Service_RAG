"""Connection and disconnection event handlers"""
import logging

from socketio.exceptions import ConnectionRefusedError

from session import is_logged_in, session_token

logger = logging.getLogger(__name__)


async def handle_connect(sio, sid, environ):
    """Handle client connection. Refused without a valid login."""
    token = session_token(environ)
    if not await is_logged_in(token):
        raise ConnectionRefusedError("Please log in.")
    await sio.save_session(sid, {"token": token})
    logger.info(f"Client connected: {sid}")
    await sio.emit('connected', {
        'message': 'Connected to chat service',
        'sid': sid
    }, to=sid)


async def handle_disconnect(sio, sid):
    """Handle client disconnection"""
    logger.info(f"Client disconnected: {sid}")
