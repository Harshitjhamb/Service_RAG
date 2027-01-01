"""Conversation management endpoints"""
from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional
import logging
from dependencies import get_service_registry, logged_in_user, owned_conversation, ServiceRegistry, User
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/conversations", tags=["conversations"])


class ConversationCreate(BaseModel):
    title: str
    doc_id: Optional[int] = None


@router.get("")
async def list_conversations(
    user: User = Depends(logged_in_user),
    registry: ServiceRegistry = Depends(get_service_registry)
):
    """List the user's conversations"""
    try:
        client = registry.get("storage")
        response = await client.get("/conversations", params={"owner_id": user.id})
        return response.json()
    except Exception as e:
        logger.error(f"Failed to list conversations: {str(e)}")
        raise HTTPException(status_code=500, detail="Could not load your chats")


@router.get("/{conv_id}")
async def get_conversation(conversation: dict = Depends(owned_conversation)):
    """Get conversation with messages"""
    return conversation


@router.post("")
async def create_conversation(
    conversation: ConversationCreate,
    user: User = Depends(logged_in_user),
    registry: ServiceRegistry = Depends(get_service_registry)
):
    """Create new conversation"""
    try:
        client = registry.get("storage")
        response = await client.post("/conversations", json={**conversation.model_dump(), "owner_id": user.id})
        return response.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/{conv_id}", dependencies=[Depends(owned_conversation)])
async def delete_conversation(conv_id: int, registry: ServiceRegistry = Depends(get_service_registry)):
    """Delete conversation"""
    try:
        client = registry.get("storage")
        response = await client.delete(f"/conversations/{conv_id}")
        return response.json()
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
