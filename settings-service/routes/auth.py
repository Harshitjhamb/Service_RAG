"""Login endpoints, called by the gateway and the chat service"""
from fastapi import APIRouter, Header, HTTPException
import auth
from models import Credentials, PasswordChange, PasswordConfirmation, Recovery

router = APIRouter(prefix="/auth", tags=["auth"])

# These are plain functions, so hashing a password runs in a thread and blocks nobody else.


def _token(authorization: str) -> str:
    return authorization.removeprefix("Bearer ")


def _run(action, *args):
    try:
        return action(*args)
    except auth.AuthError as e:
        raise HTTPException(status_code=e.status, detail=e.message)


def _start(action, *args) -> dict:
    """Start a session. Includes a recovery code when the account has none yet."""
    return {
        "token": _run(action, *args),
        "username": auth.account_name(),
        "max_age": auth.SESSION_SECONDS,
        "recovery_code": auth.missing_recovery_code(),
    }


@router.get("/status")
def status():
    return {"setup_needed": auth.account_name() is None}


@router.post("/setup")
def setup(credentials: Credentials):
    """Create the owner account. Works once."""
    return _start(auth.create_account, credentials.username, credentials.password)


@router.post("/login")
def login(credentials: Credentials):
    return _start(auth.login, credentials.username, credentials.password)


@router.post("/recover")
def recover(recovery: Recovery):
    """Set a new password with the recovery code"""
    return _start(auth.recover, recovery.code, recovery.password)


@router.post("/change-password")
def change_password(change: PasswordChange, authorization: str = Header("")):
    _run(auth.change_password, _token(authorization), change.current_password, change.new_password)
    return {"success": True}


@router.post("/recovery-code")
def replace_recovery_code(confirmation: PasswordConfirmation, authorization: str = Header("")):
    """Create a new recovery code. The old one stops working."""
    return {"recovery_code": _run(auth.replace_recovery_code, _token(authorization), confirmation.password)}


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
