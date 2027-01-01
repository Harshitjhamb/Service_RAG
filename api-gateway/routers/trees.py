"""Tree generation and management endpoints"""
from fastapi import APIRouter, HTTPException, Depends
import httpx
import logging
from dependencies import get_service_registry, logged_in_user, owned_document, ServiceRegistry, User

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/trees", tags=["trees"])


@router.post("/generate/{doc_id}", dependencies=[Depends(owned_document)])
async def generate_tree(doc_id: int, registry: ServiceRegistry = Depends(get_service_registry)):
    """Generate PageIndex tree for document"""
    try:
        client = registry.get("trees")
        response = await client.post("/generate", json={"doc_id": doc_id})
        return response.json()
    except httpx.HTTPStatusError as e:
        # Such as a scanned PDF without text. The tree service says what to do about it.
        raise HTTPException(status_code=e.response.status_code, detail=e.response.json()["detail"])
    except Exception as e:
        logger.error(f"Tree generation failed for doc {doc_id}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Tree generation failed: {str(e)}")


@router.get("/{tree_id}")
async def get_tree(
    tree_id: int,
    user: User = Depends(logged_in_user),
    registry: ServiceRegistry = Depends(get_service_registry)
):
    """Get tree by ID"""
    try:
        client = registry.get("storage")
        tree = (await client.get(f"/trees/{tree_id}")).json()
        await owned_document(tree["doc_id"], user, registry)
        return tree
    except Exception as e:
        raise HTTPException(status_code=404, detail="Tree not found")


@router.get("/document/{doc_id}", dependencies=[Depends(owned_document)])
async def get_tree_by_document(
    doc_id: int,
    outline: bool = False,
    registry: ServiceRegistry = Depends(get_service_registry)
):
    """Get tree for document. An outline leaves out the text, which a large book has a lot of."""
    try:
        client = registry.get("storage")
        response = await client.get(f"/trees/document/{doc_id}", params={"outline": outline})
        return response.json()
    except Exception as e:
        raise HTTPException(status_code=404, detail="Tree not found for document")
