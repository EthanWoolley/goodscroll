"""Passwords, session tokens and the `current_user` dependency.

Passwords are hashed with scrypt from the standard library. Session tokens are
random strings handed to the app once; the database keeps only their SHA-256,
so a database leak doesn't leak working tokens.
"""

import asyncio
import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.db.models import AuthSession, User
from backend.db.session import get_db

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
_TOUCH_EVERY = timedelta(hours=1)


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, dklen=64, maxmem=128 * 1024 * 1024
    )


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def hash_password_sync(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, _SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


def verify_password_sync(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False  # unusable hashes such as "!" never match
    if scheme != "scrypt":
        return False
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, base64.b64decode(digest))


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(hash_password_sync, password)


async def verify_password(password: str, stored: str) -> bool:
    return await asyncio.to_thread(verify_password_sync, password, stored)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create_session(db: AsyncSession, user_id: uuid.UUID) -> str:
    """Create a session row and return the raw token (shown to the client once)."""
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    db.add(
        AuthSession(
            user_id=user_id,
            token_hash=hash_token(token),
            created_at=now,
            last_used_at=now,
            expires_at=now + timedelta(days=get_settings().session_days),
        )
    )
    return token


async def revoke_sessions(
    db: AsyncSession, user_id: uuid.UUID, keep_token_hash: str | None = None
) -> None:
    stmt = delete(AuthSession).where(AuthSession.user_id == user_id)
    if keep_token_hash:
        stmt = stmt.where(AuthSession.token_hash != keep_token_hash)
    await db.execute(stmt)


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def unauthorised() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"code": "unauthorised", "message": "Please sign in again."},
        headers={"WWW-Authenticate": "Bearer"},
    )


async def current_user(request: Request, db: AsyncSession = Depends(get_db)) -> User:
    token = bearer_token(request)
    if not token:
        raise unauthorised()
    now = datetime.now(timezone.utc)
    token_hash = hash_token(token)
    row = (
        await db.execute(
            select(AuthSession, User)
            .join(User, AuthSession.user_id == User.id)
            .where(AuthSession.token_hash == token_hash, AuthSession.expires_at > now)
        )
    ).first()
    if row is None:
        raise unauthorised()
    session, user = row
    if now - session.last_used_at > _TOUCH_EVERY:
        await db.execute(
            update(AuthSession).where(AuthSession.id == session.id).values(last_used_at=now)
        )
        await db.commit()
    request.state.token_hash = token_hash
    request.state.user_id = user.id
    return user


def anthropic_key(request: Request) -> str | None:
    return (request.headers.get("x-anthropic-key") or "").strip() or None


def require_ai_consent(user: User) -> None:
    if user.ai_consent_at is None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "ai_consent_required",
                "message": "Agree to send your answers to Anthropic before generating cards.",
            },
        )
