"""Account endpoints. The session token lives in a cookie that page scripts cannot read."""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request, Response
import httpx

from dependencies import SESSION_COOKIE, auth_client, current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])

UNAVAILABLE = "Login is unavailable right now. Try again in a moment."


async def _forward(path: str, form: Dict[str, Any], request: Request) -> dict:
    """Send to the settings service, which checks the form, and the login where one is needed"""
    token = request.cookies.get(SESSION_COOKIE)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        reply = await auth_client.post(path, json=form, headers=headers)
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail=UNAVAILABLE)
    if reply.status_code != 200:
        raise HTTPException(status_code=reply.status_code, detail=reply.json().get("detail"))
    return reply.json()


async def _start_session(path: str, form: Dict[str, Any], request: Request, response: Response) -> dict:
    session = await _forward(path, form, request)
    response.set_cookie(
        SESSION_COOKIE, session["token"], max_age=session["max_age"],
        httponly=True, samesite="strict", secure=request.url.scheme == "https",
    )
    return session["user"]


@router.get("/status")
async def status(request: Request):
    """Tells the frontend which screen to show"""
    try:
        reply = await auth_client.get("/auth/status")
        reply.raise_for_status()
        return {**reply.json(), "user": await current_user(request)}
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail=UNAVAILABLE)


@router.post("/signup")
async def sign_up(form: Dict[str, Any], request: Request, response: Response):
    return await _start_session("/auth/signup", form, request, response)


@router.post("/check")
async def check_sign_up(form: Dict[str, Any], request: Request):
    """Whether a username is taken and a password easy to guess"""
    return await _forward("/auth/check", form, request)


@router.post("/login")
async def login(form: Dict[str, Any], request: Request, response: Response):
    return await _start_session("/auth/login", form, request, response)


@router.post("/forgot-password")
async def forgot_password(form: Dict[str, Any], request: Request):
    """The security question to answer"""
    return await _forward("/auth/forgot-password", form, request)


@router.post("/reset-password")
async def reset_password(form: Dict[str, Any], request: Request, response: Response):
    """Forgotten password: answer the question, set a new password and log in"""
    return await _start_session("/auth/reset-password", form, request, response)


@router.post("/change-password")
async def change_password(form: Dict[str, Any], request: Request):
    return await _forward("/auth/change-password", form, request)


@router.post("/security-question")
async def set_security_question(form: Dict[str, Any], request: Request):
    return await _forward("/auth/security-question", form, request)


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
