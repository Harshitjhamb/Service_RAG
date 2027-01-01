"""Shared dependencies for API Gateway"""
from typing import Optional

from fastapi import Request
import httpx

from service_client import ServiceRegistry

SESSION_COOKIE = "service_rag_session"  # also read by the chat service
ALLOWED_ORIGINS = ["http://localhost:3000", "http://frontend:3000"]

# Global service registry instance
service_registry = ServiceRegistry()

# Separate from the registry: a wrong password must not be retried or open the circuit breaker.
auth_client = httpx.AsyncClient(base_url="http://settings-service:8007", timeout=10.0)

def get_service_registry() -> ServiceRegistry:
    """Dependency to inject service registry"""
    return service_registry

async def current_user(request: Request) -> Optional[str]:
    """Username of the logged-in user, or None"""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    reply = await auth_client.get("/auth/session", headers={"Authorization": f"Bearer {token}"})
    if reply.status_code == 401:
        return None
    reply.raise_for_status()
    return reply.json()["username"]
