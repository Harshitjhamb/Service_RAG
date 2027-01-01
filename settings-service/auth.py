"""
User accounts and their login sessions.

Anyone who can open the app can sign up, unless .env sets a SIGNUP_CODE. The first account is the admin: only it may see or
change the settings everyone shares, such as the model.
"""
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from typing import Optional

import config
from common_passwords import is_easy_to_guess

DATABASE = "data/settings.db"
ADMIN_ID = 1
SESSION_SECONDS = 7 * 24 * 3600
MIN_PASSWORD, MAX_PASSWORD, MAX_USERNAME = 8, 128, 64
MIN_ANSWER, MAX_ANSWER, MAX_QUESTION = 2, 128, 200
MAX_FAILURES = 5
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 3


class AuthError(Exception):
    """A refused request; the message is safe to show to the user."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def init_auth_tables() -> None:
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                security_question TEXT,
                answer_hash TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Earlier versions had a single account. It becomes the admin and logs in again.
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'account'").fetchone():
            conn.execute("""
                INSERT INTO users (id, username, password_hash, created_at)
                SELECT id, username, password_hash, created_at FROM account
            """)
            conn.execute("DROP TABLE account")
            conn.execute("DROP TABLE IF EXISTS sessions")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                expires_at REAL NOT NULL
            )
        """)


# ----------------------------------------------------------------------------
# Passwords and security answers
# ----------------------------------------------------------------------------

def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(secret, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def secret_matches(secret: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(secret, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(digest))


def _scrypt(secret: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(secret.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def _check_new_password(password: str, username: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AuthError(400, f"Use a password of {MIN_PASSWORD} to {MAX_PASSWORD} characters.")
    if is_easy_to_guess(password, username):
        raise AuthError(400, "This password is too easy to guess. Do not use a common password or your username, even "
                             "with numbers or symbols added. A few unrelated words work well.")


def _clean_answer(answer: str) -> str:
    """Capital letters and extra spaces do not matter"""
    return " ".join(answer.casefold().split())


def _check_question(question: str, answer: str) -> None:
    if not 1 <= len(question.strip()) <= MAX_QUESTION:
        raise AuthError(400, "Choose a security question.")
    if not MIN_ANSWER <= len(_clean_answer(answer)) <= MAX_ANSWER:
        raise AuthError(400, f"Use an answer of {MIN_ANSWER} to {MAX_ANSWER} characters.")


class Throttle:
    """Pauses an account's attempts after repeated failures, so secrets cannot be guessed quickly."""

    def __init__(self, pause_seconds: int):
        self._pause_seconds = pause_seconds
        self._lock = threading.Lock()
        self._failures: dict[int, int] = {}
        self._paused_until: dict[int, float] = {}

    def attempt(self, user_id: int) -> None:
        """Count the attempt before checking it, so parallel guesses are counted too."""
        with self._lock:
            now = time.monotonic()
            wait = self._paused_until.get(user_id, 0) - now
            if wait > 0:
                when = f"{int(wait / 60) + 1} minutes" if wait > 90 else f"{int(wait) + 1} seconds"
                raise AuthError(429, f"Too many failed attempts. Try again in {when}.")
            self._failures[user_id] = self._failures.get(user_id, 0) + 1
            if self._failures[user_id] >= MAX_FAILURES:
                self._failures[user_id] = 0
                self._paused_until[user_id] = now + self._pause_seconds

    def succeeded(self, user_id: int) -> None:
        with self._lock:
            self._failures.pop(user_id, None)
            self._paused_until.pop(user_id, None)


password_throttle = Throttle(pause_seconds=60)
answer_throttle = Throttle(pause_seconds=15 * 60)  # longer, because answers are easier to guess


# ----------------------------------------------------------------------------
# Accounts
# ----------------------------------------------------------------------------

def has_accounts() -> bool:
    with closing(sqlite3.connect(DATABASE)) as conn:
        return conn.execute("SELECT 1 FROM users").fetchone() is not None


def needs_signup_code() -> bool:
    return bool(config.SIGNUP_CODE)


def sign_up(username: str, password: str, question: str, answer: str, code: str = "") -> str:
    """Create an account and log in. Returns a session token."""
    if needs_signup_code() and not hmac.compare_digest(code.strip().encode(), config.SIGNUP_CODE.encode()):
        raise AuthError(403, "That invite code is not right.")
    username = username.strip()
    if not 1 <= len(username) <= MAX_USERNAME:
        raise AuthError(400, f"Use a username of 1 to {MAX_USERNAME} characters.")
    _check_new_password(password, username)
    _check_question(question, answer)
    try:
        with closing(sqlite3.connect(DATABASE)) as conn, conn:
            user_id = conn.execute(
                "INSERT INTO users (username, password_hash, security_question, answer_hash) VALUES (?, ?, ?, ?)",
                (username, hash_secret(password), question.strip(), hash_secret(_clean_answer(answer)))).lastrowid
    except sqlite3.IntegrityError:
        raise AuthError(409, "That username is taken.")
    return _start_session(user_id)


def check_sign_up(username: str, password: str) -> dict:
    """What the form can say while someone is still typing. Signing up checks both again."""
    return {"username_taken": _find_user(username) is not None, "easy_to_guess": is_easy_to_guess(password, username)}


def login(username: str, password: str) -> str:
    """Returns a session token."""
    user = _find_user(username)
    if user is None or not _password_is_right(user, password):
        raise AuthError(401, "Wrong username or password.")
    return _start_session(user["id"])


def change_password(token: str, current: str, new: str) -> None:
    """Set a new password and log out this user's other sessions."""
    user = _require_user(token)
    if not _password_is_right(user, current):
        raise AuthError(403, "The current password is wrong.")
    _check_new_password(new, user["username"])
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_secret(new), user["id"]))
        conn.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user["id"], _token_hash(token)))


def set_security_question(token: str, question: str, answer: str, password: str) -> None:
    """Replacing a question needs the password, so an unlocked computer is not enough to take over the account."""
    user = _require_user(token)
    if user["security_question"] and not _password_is_right(user, password):
        raise AuthError(403, "The current password is wrong.")
    _check_question(question, answer)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("UPDATE users SET security_question = ?, answer_hash = ? WHERE id = ?",
                     (question.strip(), hash_secret(_clean_answer(answer)), user["id"]))


def _password_is_right(user: sqlite3.Row, password: str) -> bool:
    password_throttle.attempt(user["id"])
    if len(password) > MAX_PASSWORD or not secret_matches(password, user["password_hash"]):
        return False
    password_throttle.succeeded(user["id"])
    return True


def _find_user(username: str) -> Optional[sqlite3.Row]:
    with closing(sqlite3.connect(DATABASE)) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()


# ----------------------------------------------------------------------------
# Forgotten password
# ----------------------------------------------------------------------------

def security_question(username: str) -> str:
    return _user_with_question(username)["security_question"]


def reset_forgotten_password(username: str, answer: str, password: str) -> str:
    """Answer the security question to set a new password. Logs out everywhere and returns a session token."""
    user = _user_with_question(username)
    _check_new_password(password, username)
    answer_throttle.attempt(user["id"])
    if len(answer) > MAX_ANSWER or not secret_matches(_clean_answer(answer), user["answer_hash"]):
        raise AuthError(400, "That answer is not right.")
    _replace_password(user["id"], password)
    answer_throttle.succeeded(user["id"])
    password_throttle.succeeded(user["id"])
    return _start_session(user["id"])


def reset_password_as_host(username: str, password: str) -> None:
    """For whoever runs the server. Also clears the security question, so the user chooses a new one."""
    _check_new_password(password, username)
    user = _find_user(username)
    if user is None:
        raise AuthError(404, "There is no account with that username.")
    _replace_password(user["id"], password)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("UPDATE users SET security_question = NULL, answer_hash = NULL WHERE id = ?", (user["id"],))


def _user_with_question(username: str) -> sqlite3.Row:
    user = _find_user(username)
    if user is None:
        raise AuthError(404, "There is no account with that username.")
    if not user["security_question"]:
        raise AuthError(409, "This account has no security question yet. Log in to choose one.")
    return user


def _replace_password(user_id: int, password: str) -> None:
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_secret(password), user_id))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


# ----------------------------------------------------------------------------
# Sessions
# ----------------------------------------------------------------------------

def session_user(token: str) -> Optional[dict]:
    """The user of a valid session, otherwise None."""
    user = _session_row(token)
    if user is None:
        return None
    return {
        "id": user["id"],
        "username": user["username"],
        "is_admin": user["id"] == ADMIN_ID,
        "has_security_question": bool(user["security_question"]),
    }


def logout(token: str) -> None:
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def _session_row(token: str) -> Optional[sqlite3.Row]:
    with closing(sqlite3.connect(DATABASE)) as conn:
        conn.row_factory = sqlite3.Row
        return conn.execute("""
            SELECT users.* FROM users JOIN sessions ON sessions.user_id = users.id
            WHERE token_hash = ? AND expires_at > ?
        """, (_token_hash(token), time.time())).fetchone()


def _require_user(token: str) -> sqlite3.Row:
    user = _session_row(token)
    if user is None:
        raise AuthError(401, "Please log in.")
    return user


def _start_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                     (_token_hash(token), user_id, now + SESSION_SECONDS))
    return token


def _token_hash(token: str) -> str:
    """Only hashes are stored, so a copy of the database cannot be used to log in."""
    return hashlib.sha256(token.encode()).hexdigest()
