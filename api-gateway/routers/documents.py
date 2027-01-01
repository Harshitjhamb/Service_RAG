"""Document management endpoints"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Depends
import logging
from dependencies import get_service_registry, logged_in_user, owned_document, ServiceRegistry, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/documents", tags=["documents"])


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    user: User = Depends(logged_in_user),
    registry: ServiceRegistry = Depends(get_service_registry)
):
    """Upload PDF document with retry logic"""
    try:
        client = registry.get("documents")
        if not client:
            raise HTTPException(status_code=503, detail="Document service unavailable")

        # Read file content
        content = await file.read()
        files = {"file": (file.filename, content, file.content_type)}

        # Make request with automatic retries
        response = await client.post("/upload", params={"owner_id": user.id}, files=files)
        return response.json()

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Upload failed: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@router.get("")
async def list_documents(
    user: User = Depends(logged_in_user),
    registry: ServiceRegistry = Depends(get_service_registry)
):
    """List the user's documents"""
    try:
        client = registry.get("storage")
        response = await client.get("/documents", params={"owner_id": user.id})
        return response.json()
    except Exception as e:
        logger.error(f"Failed to list documents: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{doc_id}")
async def get_document(document: dict = Depends(owned_document)):
    """Get document details"""
    return document


@router.delete("/{doc_id}", dependencies=[Depends(owned_document)])
async def delete_document(doc_id: int, registry: ServiceRegistry = Depends(get_service_registry)):
    """Delete document"""
    try:
        client = registry.get("storage")
        response = await client.delete(f"/documents/{doc_id}")
        return response.json()
    except Exception as e:
        logger.error(f"Failed to delete document {doc_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))
