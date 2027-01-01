"""Login endpoints, called by the gateway and the chat service"""
from fastapi import APIRouter, Header, HTTPException
import auth
from models import Credentials

router = APIRouter(prefix="/auth", tags=["auth"])

# These are plain functions, so hashing a password runs in a thread and blocks nobody else.


def _token(authorization: str) -> str:
    return authorization.removeprefix("Bearer ")


def _start(action, credentials: Credentials) -> dict:
    try:
        token = action(credentials.username, credentials.password)
    except auth.AuthError as e:
        raise HTTPException(status_code=e.status, detail=e.message)
    return {"token": token, "username": auth.account_name(), "max_age": auth.SESSION_SECONDS}


@router.get("/status")
def status():
    return {"setup_needed": auth.account_name() is None}


@router.post("/setup")
def setup(credentials: Credentials):
    """Create the owner account. Works once."""
    return _start(auth.create_account, credentials)


@router.post("/login")
def login(credentials: Credentials):
    return _start(auth.login, credentials)


@router.get("/session")
def session(authorization: str = Header("")):
    username = auth.session_user(_token(authorization))
    if username is None:
        raise HTTPException(status_code=401, detail="Please log in.")
    return {"username": username}


@router.post("/logout")
def logout(authorization: str = Header("")):
    auth.logout(_token(authorization))
    return {"success": True}
