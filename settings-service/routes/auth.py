"""Account endpoints, called by the gateway and the chat service"""
from fastapi import APIRouter, Header, HTTPException
import auth
from models import Credentials, ForgottenPassword, PasswordChange, PasswordReset, SecurityQuestion, SignUp, SignUpCheck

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
    token = _run(action, *args)
    return {"token": token, "max_age": auth.SESSION_SECONDS, "user": auth.session_user(token)}


@router.get("/status")
def status():
    return {"has_accounts": auth.has_accounts(), "needs_signup_code": auth.needs_signup_code()}


@router.post("/signup")
def sign_up(form: SignUp):
    return _start(auth.sign_up, form.username, form.password, form.question, form.answer, form.code)


@router.post("/check")
def check_sign_up(form: SignUpCheck):
    return auth.check_sign_up(form.username, form.password)


@router.post("/login")
def login(form: Credentials):
    return _start(auth.login, form.username, form.password)


@router.post("/forgot-password")
def forgot_password(form: ForgottenPassword):
    """The security question to answer"""
    return {"question": _run(auth.security_question, form.username)}


@router.post("/reset-password")
def reset_password(form: PasswordReset):
    return _start(auth.reset_forgotten_password, form.username, form.answer, form.password)


@router.post("/change-password")
def change_password(form: PasswordChange, authorization: str = Header("")):
    _run(auth.change_password, _token(authorization), form.current_password, form.new_password)
    return {"success": True}


@router.post("/security-question")
def set_security_question(form: SecurityQuestion, authorization: str = Header("")):
    _run(auth.set_security_question, _token(authorization), form.question, form.answer, form.password)
    return {"success": True}


@router.get("/session")
def session(authorization: str = Header("")):
    user = auth.session_user(_token(authorization))
    if user is None:
        raise HTTPException(status_code=401, detail="Please log in.")
    return user


@router.post("/logout")
def logout(authorization: str = Header("")):
    auth.logout(_token(authorization))
    return {"success": True}
