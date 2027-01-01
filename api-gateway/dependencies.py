"""Shared dependencies for API Gateway"""
import os
from typing import Optional

from circuitbreaker import CircuitBreakerError
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
import httpx

from service_client import ServiceRegistry

SESSION_COOKIE = "service_rag_session"  # also read by the chat service
ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "http://localhost:3000").split(",")


def service_url(name: str, port: int) -> str:
    """Where a service runs, such as STORAGE_SERVICE_URL. By default, its name in docker-compose.yml."""
    return os.getenv(f"{name.upper()}_SERVICE_URL", f"http://{name}-service:{port}")


# Global service registry instance
service_registry = ServiceRegistry()

# Separate from the registry: a wrong password must not be retried or open the circuit breaker.
auth_client = httpx.AsyncClient(base_url=service_url("settings", 8007), timeout=10.0)

def get_service_registry() -> ServiceRegistry:
    """Dependency to inject service registry"""
    return service_registry

class User(BaseModel):
    id: int
    username: str
    is_admin: bool
    has_security_question: bool

async def current_user(request: Request) -> Optional[User]:
    """The logged-in user, or None"""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    reply = await auth_client.get("/auth/session", headers={"Authorization": f"Bearer {token}"})
    if reply.status_code == 401:
        return None
    reply.raise_for_status()
    return User(**reply.json())

def logged_in_user(request: Request) -> User:
    """The user that AuthMiddleware let through"""
    return request.state.user

def admin_only(user: User = Depends(logged_in_user)) -> None:
    """For settings that everyone shares, such as the model"""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Only the admin account can do this.")

async def owned_document(
    doc_id: int, user: User = Depends(logged_in_user), registry: ServiceRegistry = Depends(get_service_registry)
) -> dict:
    """The document in the URL, if it belongs to the user"""
    return await _owned(f"/documents/{doc_id}", "Document", user, registry)

async def owned_conversation(
    conv_id: int, user: User = Depends(logged_in_user), registry: ServiceRegistry = Depends(get_service_registry)
) -> dict:
    """The conversation in the URL, if it belongs to the user"""
    return await _owned(f"/conversations/{conv_id}", "Conversation", user, registry)

async def _owned(path: str, name: str, user: User, registry: ServiceRegistry) -> dict:
    # Someone else's item gets the same answer as a missing one, so nobody can tell that it exists.
    missing = HTTPException(status_code=404, detail=f"{name} not found")
    try:
        item = (await registry.get("storage").get(path)).json()
    except httpx.HTTPStatusError as e:
        raise missing if e.response.status_code == 404 else HTTPException(status_code=503, detail="Storage is unavailable")
    except (httpx.HTTPError, CircuitBreakerError):
        raise HTTPException(status_code=503, detail="Storage is unavailable")
    if item["owner_id"] != user.id:
        raise missing
    return item
