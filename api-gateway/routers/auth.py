"""Login endpoints. The session token lives in a cookie that page scripts cannot read."""
from fastapi import APIRouter, HTTPException, Request, Response
import httpx

from dependencies import SESSION_COOKIE, auth_client, current_user
from pydantic import BaseModel

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str
    password: str


async def _start_session(path: str, credentials: Credentials, request: Request, response: Response):
    try:
        reply = await auth_client.post(path, json=credentials.model_dump())
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Login is unavailable right now. Try again in a moment.")
    if reply.status_code != 200:
        raise HTTPException(status_code=reply.status_code, detail=reply.json().get("detail"))
    session = reply.json()
    response.set_cookie(
        SESSION_COOKIE, session["token"], max_age=session["max_age"],
        httponly=True, samesite="strict", secure=request.url.scheme == "https",
    )
    return {"username": session["username"]}


@router.get("/status")
async def status(request: Request):
    """Tells the frontend which screen to show"""
    try:
        reply = await auth_client.get("/auth/status")
        reply.raise_for_status()
        return {**reply.json(), "username": await current_user(request)}
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Login is unavailable right now. Try again in a moment.")


@router.post("/setup")
async def setup(credentials: Credentials, request: Request, response: Response):
    return await _start_session("/auth/setup", credentials, request, response)


@router.post("/login")
async def login(credentials: Credentials, request: Request, response: Response):
    return await _start_session("/auth/login", credentials, request, response)


@router.post("/logout")
async def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        try:
            reply = await auth_client.post("/auth/logout", headers={"Authorization": f"Bearer {token}"})
            reply.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(status_code=503, detail="Could not log out. Try again in a moment.")
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict")
    return {"success": True}
