"""Authentication and session management using scrypt + SQLite sessions."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Header, HTTPException, status

from .config import settings

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return derived.hex(), salt.hex()


def verify_password(password: str, expected_hash_hex: str, salt_hex: str) -> bool:
    computed, _ = hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash_hex)


def create_session(conn: sqlite3.Connection, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=settings.session_ttl_days)
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, now.isoformat(), expires.isoformat()),
    )
    return token


def register_user(conn: sqlite3.Connection, name: str, email: str, password: str) -> dict:
    clean_name = name.strip()
    clean_email = email.strip().lower()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Name is required.")
    if not EMAIL_RE.match(clean_email):
        raise HTTPException(status_code=400, detail="Enter a valid email address.")
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters.")

    existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
    if existing:
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user_id = f"usr_{uuid.uuid4().hex[:12]}"
    pw_hash, salt_hex = hash_password(password)
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO users (id, name, email, password_hash, salt, is_guest, created_at)
        VALUES (?, ?, ?, ?, ?, 0, ?)
        """,
        (user_id, clean_name, clean_email, pw_hash, salt_hex, now),
    )
    token = create_session(conn, user_id)
    return {
        "token": token,
        "user": {"id": user_id, "name": clean_name, "email": clean_email, "is_guest": False},
    }


def login_user(conn: sqlite3.Connection, email: str, password: str) -> dict:
    clean_email = email.strip().lower()
    row = conn.execute(
        "SELECT id, name, email, password_hash, salt, is_guest FROM users WHERE email = ?",
        (clean_email,),
    ).fetchone()
    if not row or not verify_password(password, row["password_hash"], row["salt"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    token = create_session(conn, row["id"])
    return {
        "token": token,
        "user": {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "is_guest": bool(row["is_guest"]),
        },
    }


def create_guest_session(conn: sqlite3.Connection) -> dict:
    user_id = f"guest_{uuid.uuid4().hex[:12]}"
    guest_num = user_id[-4:].upper()
    pw_hash, salt_hex = hash_password(secrets.token_hex(16))
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO users (id, name, email, password_hash, salt, is_guest, created_at)
        VALUES (?, ?, NULL, ?, ?, 1, ?)
        """,
        (user_id, f"Reader {guest_num}", pw_hash, salt_hex, now),
    )
    token = create_session(conn, user_id)
    return {
        "token": token,
        "user": {"id": user_id, "name": f"Reader {guest_num}", "email": None, "is_guest": True},
    }


def resolve_user_from_token(conn: sqlite3.Connection, token: str | None) -> dict | None:
    if not token:
        return None
    row = conn.execute(
        """
        SELECT u.id, u.name, u.email, u.is_guest, s.expires_at
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token = ?
        """,
        (token,),
    ).fetchone()
    if not row:
        return None
    try:
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
    except ValueError:
        return None
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "is_guest": bool(row["is_guest"]),
    }


def extract_bearer_token(
    x_session_token: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> str | None:
    if x_session_token:
        return x_session_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def require_user(
    conn: sqlite3.Connection,
    x_session_token: str | None,
    authorization: str | None,
) -> dict:
    token = extract_bearer_token(x_session_token, authorization)
    user = resolve_user_from_token(conn, token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or expired session token.",
        )
    return user
