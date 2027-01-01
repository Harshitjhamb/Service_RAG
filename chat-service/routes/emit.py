"""Event emission endpoint for service-to-service communication"""
from fastapi import APIRouter, Depends, HTTPException, Request
import logging

from config import CHAT_SERVICE_HOST
from session import owner_of, user_room

logger = logging.getLogger(__name__)

EVENTS = {
    "tree-started": "tree:started",
    "tree-progress": "tree:progress",
    "tree-completed": "tree:completed",
    "tree-error": "tree:error",
    "document-update": "document:update",
}


def internal_only(request: Request):
    """Other services call CHAT_SERVICE_URL; browsers see another address"""
    if request.url.hostname != CHAT_SERVICE_HOST:
        raise HTTPException(status_code=404, detail="Not Found")


# Router will be created with sio dependency
def create_emit_router(sio):
    """Create emit router with Socket.IO instance"""
    router = APIRouter(prefix="/emit", tags=["emit"], dependencies=[Depends(internal_only)])

    @router.post("/{name}")
    async def emit_document_event(name: str, data: dict):
        """Tell the owner of a document, and nobody else, what is happening to it"""
        if name not in EVENTS:
            raise HTTPException(status_code=404, detail="Unknown event")
        event, doc_id = EVENTS[name], int(data["doc_id"])
        owner = await owner_of("documents", doc_id)
        if owner is None:
            return {"status": "skipped", "event": event}
        logger.info(f"Emitting {event} for document {doc_id}")
        await sio.emit(event, data, room=user_room(owner))
        return {"status": "emitted", "event": event}

    return router
