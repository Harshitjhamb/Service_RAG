"""Login endpoints. The session token lives in a cookie that page scripts cannot read."""
from fastapi import APIRouter, HTTPException, Request, Response
import httpx

from dependencies import SESSION_COOKIE, auth_client, current_user
from pydantic import BaseModel

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str
    password: str


class Recovery(BaseModel):
    code: str
    password: str


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


class PasswordConfirmation(BaseModel):
    password: str


async def _forward(path: str, body: BaseModel, request: Request) -> dict:
    """Send to the settings service, which checks the login itself where one is needed"""
    token = request.cookies.get(SESSION_COOKIE)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        reply = await auth_client.post(path, json=body.model_dump(), headers=headers)
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Login is unavailable right now. Try again in a moment.")
    if reply.status_code != 200:
        raise HTTPException(status_code=reply.status_code, detail=reply.json().get("detail"))
    return reply.json()


async def _start_session(path: str, body: BaseModel, request: Request, response: Response):
    session = await _forward(path, body, request)
    response.set_cookie(
        SESSION_COOKIE, session["token"], max_age=session["max_age"],
        httponly=True, samesite="strict", secure=request.url.scheme == "https",
    )
    return {"username": session["username"], "recovery_code": session["recovery_code"]}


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


@router.post("/recover")
async def recover(recovery: Recovery, request: Request, response: Response):
    """Forgotten password: set a new one with the recovery code"""
    return await _start_session("/auth/recover", recovery, request, response)


@router.post("/change-password")
async def change_password(change: PasswordChange, request: Request):
    return await _forward("/auth/change-password", change, request)


@router.post("/recovery-code")
async def replace_recovery_code(confirmation: PasswordConfirmation, request: Request):
    return await _forward("/auth/recovery-code", confirmation, request)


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
