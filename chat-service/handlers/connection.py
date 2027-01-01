"""Connection and disconnection event handlers"""
import logging

from socketio.exceptions import ConnectionRefusedError

from session import current_user, session_token, user_room

logger = logging.getLogger(__name__)


async def handle_connect(sio, sid, environ):
    """Handle client connection. Refused without a valid login."""
    token = session_token(environ)
    user = await current_user(token)
    if user is None:
        raise ConnectionRefusedError("Please log in.")
    await sio.save_session(sid, {"token": token})
    await sio.enter_room(sid, user_room(user["id"]))
    logger.info(f"Client connected: {sid}")
    await sio.emit('connected', {
        'message': 'Connected to chat service',
        'sid': sid
    }, to=sid)


async def handle_disconnect(sio, sid):
    """Handle client disconnection"""
    logger.info(f"Client disconnected: {sid}")
