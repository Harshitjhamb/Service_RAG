"""
The owner account and its login sessions.

There is one account. It is created on first use and sign-up is closed after that, because
anyone with an account can read every document and spend the saved OpenAI key.
"""
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from contextlib import closing
from typing import Optional

DATABASE = "data/settings.db"
SESSION_SECONDS = 7 * 24 * 3600
MIN_PASSWORD, MAX_PASSWORD, MAX_USERNAME = 8, 128, 64
MAX_FAILURES, LOCK_SECONDS = 5, 60
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 3


class AuthError(Exception):
    """A refused request; the message is safe to show to the user."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def init_auth_tables() -> None:
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        # The CHECK keeps it to one account, even if two sign-ups arrive together.
        conn.execute("""
            CREATE TABLE IF NOT EXISTS account (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                username TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                expires_at REAL NOT NULL
            )
        """)


# ----------------------------------------------------------------------------
# Passwords
# ----------------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(digest))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def check_new_password(password: str) -> None:
    if not MIN_PASSWORD <= len(password) <= MAX_PASSWORD:
        raise AuthError(400, f"Use a password of {MIN_PASSWORD} to {MAX_PASSWORD} characters.")


class LoginThrottle:
    """Pauses logins after repeated failures, so passwords cannot be guessed quickly."""

    def __init__(self):
        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0.0

    def attempt(self) -> None:
        """Count the attempt before checking it, so parallel guesses are counted too."""
        with self._lock:
            now = time.monotonic()
            if now < self._locked_until:
                wait = int(self._locked_until - now) + 1
                raise AuthError(429, f"Too many failed logins. Try again in {wait} seconds.")
            self._failures += 1
            if self._failures >= MAX_FAILURES:
                self._failures = 0
                self._locked_until = now + LOCK_SECONDS

    def succeeded(self) -> None:
        with self._lock:
            self._failures = 0
            self._locked_until = 0.0


throttle = LoginThrottle()


# ----------------------------------------------------------------------------
# Account and sessions
# ----------------------------------------------------------------------------

def account_name() -> Optional[str]:
    with closing(sqlite3.connect(DATABASE)) as conn:
        row = conn.execute("SELECT username FROM account").fetchone()
    return row[0] if row else None


def create_account(username: str, password: str) -> str:
    """Create the owner account and log in. Returns a session token."""
    username = username.strip()
    if not 1 <= len(username) <= MAX_USERNAME:
        raise AuthError(400, f"Use a username of 1 to {MAX_USERNAME} characters.")
    check_new_password(password)
    try:
        with closing(sqlite3.connect(DATABASE)) as conn, conn:
            conn.execute("INSERT INTO account (id, username, password_hash) VALUES (1, ?, ?)",
                         (username, hash_password(password)))
    except sqlite3.IntegrityError:
        raise AuthError(409, "An account already exists. Log in instead.")
    return _start_session()


def login(username: str, password: str) -> str:
    """Returns a session token."""
    throttle.attempt()
    with closing(sqlite3.connect(DATABASE)) as conn:
        row = conn.execute("SELECT username, password_hash FROM account").fetchone()
    # Check both every time, so the response does not reveal which one was wrong.
    name_ok = bool(row) and hmac.compare_digest(username.strip().lower().encode(), row[0].lower().encode())
    password_ok = bool(row) and len(password) <= MAX_PASSWORD and password_matches(password, row[1])
    if not (name_ok and password_ok):
        raise AuthError(401, "Wrong username or password.")
    throttle.succeeded()
    return _start_session()


def reset_password(password: str) -> None:
    """Set a new password and log out everywhere."""
    check_new_password(password)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        if not conn.execute("UPDATE account SET password_hash = ?", (hash_password(password),)).rowcount:
            raise AuthError(404, "There is no account yet. Open the app to create one.")
        conn.execute("DELETE FROM sessions")


def session_user(token: str) -> Optional[str]:
    """The username for a valid session, otherwise None."""
    with closing(sqlite3.connect(DATABASE)) as conn:
        row = conn.execute("SELECT username FROM account, sessions WHERE token_hash = ? AND expires_at > ?",
                           (_token_hash(token), time.time())).fetchone()
    return row[0] if row else None


def logout(token: str) -> None:
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def _start_session() -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        conn.execute("INSERT INTO sessions VALUES (?, ?)", (_token_hash(token), now + SESSION_SECONDS))
    return token


def _token_hash(token: str) -> str:
    """Only hashes are stored, so a copy of the database cannot be used to log in."""
    return hashlib.sha256(token.encode()).hexdigest()
