"""Document management endpoints"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Depends, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask
from urllib.parse import quote
import httpx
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

        files = {"file": (file.filename, file.file, file.content_type)}  # sent in pieces to save memory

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


@router.get("/{doc_id}/pages/{page}/image", dependencies=[Depends(owned_document)])
async def page_image(doc_id: int, page: int, width: int = 1200, registry: ServiceRegistry = Depends(get_service_registry)):
    """A page as it looks in the PDF"""
    try:
        reply = await registry.get("documents").get(f"/documents/{doc_id}/pages/{page}/image", params={"width": width})
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail="This page could not be shown")
    return Response(reply.content, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


class PassageSearch(BaseModel):
    text: str
    start: int
    end: int


@router.post("/{doc_id}/passages", dependencies=[Depends(owned_document)])
async def find_passages(doc_id: int, search: PassageSearch, registry: ServiceRegistry = Depends(get_service_registry)):
    """The lines on these pages that are closest to an answer. Compares words, without an LLM."""
    try:
        reply = await registry.get("documents").post(f"/documents/{doc_id}/passages", json=search.model_dump())
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail="This document could not be searched")
    return reply.json()


@router.get("/{doc_id}/file")
async def get_file(document: dict = Depends(owned_document), registry: ServiceRegistry = Depends(get_service_registry)):
    """The PDF itself, sent in pieces to save memory"""
    client = registry.get("storage").async_client
    reply = await client.send(client.build_request("GET", f"/documents/{document['id']}/file"), stream=True)
    if reply.status_code != 200:
        await reply.aclose()
        raise HTTPException(status_code=404, detail="File not found")
    return StreamingResponse(reply.aiter_bytes(), media_type="application/pdf", background=BackgroundTask(reply.aclose), headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(document['filename'])}",
        "Content-Length": reply.headers["content-length"],
        "X-Content-Type-Options": "nosniff",
    })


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
