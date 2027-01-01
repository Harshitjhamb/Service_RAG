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
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # no characters that look alike
CODE_GROUPS, CODE_GROUP_LENGTH = 5, 4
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
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                recovery_hash TEXT
            )
        """)
        # Added later, so older databases do not have it yet
        if "recovery_hash" not in [column[1] for column in conn.execute("PRAGMA table_info(account)")]:
            conn.execute("ALTER TABLE account ADD COLUMN recovery_hash TEXT")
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
    """Pauses attempts after repeated failures, so passwords cannot be guessed quickly."""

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
                raise AuthError(429, f"Too many failed attempts. Try again in {wait} seconds.")
            self._failures += 1
            if self._failures >= MAX_FAILURES:
                self._failures = 0
                self._locked_until = now + LOCK_SECONDS

    def succeeded(self) -> None:
        with self._lock:
            self._failures = 0
            self._locked_until = 0.0


throttle = LoginThrottle()
recovery_throttle = LoginThrottle()  # separate, so failed logins do not block "Forgot password?"


# ----------------------------------------------------------------------------
# Account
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
    if not _credentials_match(username, password):
        raise AuthError(401, "Wrong username or password.")
    throttle.succeeded()
    return _start_session()


def _credentials_match(username: str, password: str) -> bool:
    with closing(sqlite3.connect(DATABASE)) as conn:
        row = conn.execute("SELECT username, password_hash FROM account").fetchone()
    # Check both every time, so the response does not reveal which one was wrong.
    name_ok = bool(row) and hmac.compare_digest(username.strip().lower().encode(), row[0].lower().encode())
    password_ok = bool(row) and len(password) <= MAX_PASSWORD and password_matches(password, row[1])
    return name_ok and password_ok


def reset_password(password: str) -> None:
    """Set a new password and log out everywhere. The next login gets a new recovery code."""
    check_new_password(password)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        if not conn.execute("UPDATE account SET password_hash = ?, recovery_hash = NULL",
                            (hash_password(password),)).rowcount:
            raise AuthError(404, "There is no account yet. Open the app to create one.")
        conn.execute("DELETE FROM sessions")


def change_password(token: str, current: str, new: str) -> None:
    """Set a new password and log out every other session."""
    _confirm_password(token, current)
    check_new_password(new)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("UPDATE account SET password_hash = ?", (hash_password(new),))
        conn.execute("DELETE FROM sessions WHERE token_hash != ?", (_token_hash(token),))


def _confirm_password(token: str, password: str) -> None:
    """Ask for the password again, so an unlocked computer is not enough to take over the account."""
    username = session_user(token)
    if username is None:
        raise AuthError(401, "Please log in.")
    throttle.attempt()
    if not _credentials_match(username, password):
        raise AuthError(403, "The current password is wrong.")
    throttle.succeeded()


# ----------------------------------------------------------------------------
# Recovery code: sets a new password when the old one is forgotten
# ----------------------------------------------------------------------------

def recover(code: str, password: str) -> str:
    """Use the recovery code to set a new password. Logs out everywhere and returns a session token."""
    check_new_password(password)
    recovery_throttle.attempt()
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        # Checking and clearing the code in one step means it works only once.
        if not conn.execute("UPDATE account SET password_hash = ?, recovery_hash = NULL WHERE recovery_hash = ?",
                            (hash_password(password), _code_hash(code))).rowcount:
            raise AuthError(400, "That recovery code is not right.")
        conn.execute("DELETE FROM sessions")
    recovery_throttle.succeeded()
    throttle.succeeded()
    return _start_session()


def missing_recovery_code() -> Optional[str]:
    """Create the recovery code if the account has none. Only its hash is kept, so it is shown once."""
    groups = ["".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_GROUP_LENGTH)) for _ in range(CODE_GROUPS)]
    code = "-".join(groups)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        created = conn.execute("UPDATE account SET recovery_hash = ? WHERE recovery_hash IS NULL",
                               (_code_hash(code),)).rowcount
    return code if created else None


def replace_recovery_code(token: str, password: str) -> Optional[str]:
    _confirm_password(token, password)
    with closing(sqlite3.connect(DATABASE)) as conn, conn:
        conn.execute("UPDATE account SET recovery_hash = NULL")
    return missing_recovery_code()


def _code_hash(code: str) -> str:
    """The code is long and random, so a plain hash is enough. Spaces, dashes and case do not matter."""
    return _token_hash("".join(character for character in code.upper() if character.isalnum()))


# ----------------------------------------------------------------------------
# Sessions
# ----------------------------------------------------------------------------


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
