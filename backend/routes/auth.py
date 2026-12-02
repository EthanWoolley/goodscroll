"""Sign up, sign in, password reset and account management."""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from backend import mailer
from backend.db.models import AuthSession, PasswordResetCode, User
from backend.db.session import get_db
from backend.ratelimit import client_ip, login_limiter, reset_limiter, signup_limiter
from backend.schemas import (
    AccountDelete,
    AuthOut,
    Credentials,
    PasswordChange,
    ResetConfirm,
    ResetRequest,
    UserOut,
    UserUpdate,
)
from backend.security import (
    anthropic_key,
    create_session,
    current_user,
    hash_password,
    revoke_sessions,
    verify_password,
)
from backend.services import llm

router = APIRouter(prefix="/auth", tags=["auth"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8
RESET_MINUTES = 15
RESET_MAX_ATTEMPTS = 5


def _bad_request(code: str, message: str, status: int = 400) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _normalise_email(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        raise _bad_request("invalid_email", "Enter a valid email address.")
    return email


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise _bad_request(
            "weak_password", f"Use a password of at least {MIN_PASSWORD} characters."
        )


def user_out(user: User) -> UserOut:
    return UserOut(
        id=str(user.id),
        email=user.email,
        ai_consent=user.ai_consent_at is not None,
        onboarded=user.onboarded_at is not None,
        created_at=user.created_at.isoformat(),
    )


_dummy: list[str] = []


async def _dummy_hash() -> str:
    if not _dummy:
        _dummy.append(await hash_password(secrets.token_urlsafe(16)))
    return _dummy[0]


def _code_hash(user_id, code: str) -> str:
    return hashlib.sha256(f"{user_id}:{code}".encode()).hexdigest()


@router.post("/signup", response_model=AuthOut, status_code=201)
async def signup(body: Credentials, request: Request, db: AsyncSession = Depends(get_db)):
    signup_limiter.hit(f"ip:{client_ip(request)}")
    email = _normalise_email(body.email)
    _check_password(body.password)
    user = User(
        email=email,
        password_hash=await hash_password(body.password),
        created_at=datetime.now(timezone.utc),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise _bad_request(
            "email_taken", "An account with that email already exists. Try signing in.", 409
        ) from None
    token = await create_session(db, user.id)
    await db.commit()
    return AuthOut(token=token, user=user_out(user))


@router.post("/login", response_model=AuthOut)
async def login(body: Credentials, request: Request, db: AsyncSession = Depends(get_db)):
    email = body.email.strip().lower()
    login_limiter.hit(f"ip:{client_ip(request)}:{email}")
    user = await db.scalar(select(User).where(User.email == email))
    # Check a password even when the account doesn't exist, so response time
    # doesn't reveal which emails have accounts.
    stored = user.password_hash if user else await _dummy_hash()
    if not await verify_password(body.password, stored) or user is None:
        raise _bad_request("bad_credentials", "Wrong email or password.", 401)
    token = await create_session(db, user.id)
    await db.commit()
    return AuthOut(token=token, user=user_out(user))


@router.post("/logout")
async def logout(
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(AuthSession).where(AuthSession.token_hash == request.state.token_hash))
    await db.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):
    return user_out(user)


@router.patch("/me", response_model=UserOut)
async def update_me(
    body: UserUpdate,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    values = {}
    if body.ai_consent is not None:
        values["ai_consent_at"] = now if body.ai_consent else None
    if body.onboarded is not None:
        values["onboarded_at"] = now if body.onboarded else None
    if values:
        await db.execute(update(User).where(User.id == user.id).values(**values))
        await db.commit()
        await db.refresh(user)
    return user_out(user)


@router.post("/change-password")
async def change_password(
    body: PasswordChange,
    request: Request,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    login_limiter.hit(f"change:{user.id}")
    if not await verify_password(body.current_password, user.password_hash):
        raise _bad_request("bad_credentials", "Your current password is wrong.", 401)
    _check_password(body.new_password)
    await db.execute(
        update(User)
        .where(User.id == user.id)
        .values(password_hash=await hash_password(body.new_password))
    )
    # Sign out every other device.
    await revoke_sessions(db, user.id, keep_token_hash=request.state.token_hash)
    await db.commit()
    return {"ok": True}


@router.post("/password-reset/request")
async def request_reset(body: ResetRequest, request: Request, db: AsyncSession = Depends(get_db)):
    email = body.email.strip().lower()
    reset_limiter.hit(f"request:{email}")
    reset_limiter.hit(f"request-ip:{client_ip(request)}")
    user = await db.scalar(select(User).where(User.email == email))
    # Same reply whether or not the account exists, so this can't be used to
    # find out who has an account.
    if user is not None:
        code = f"{secrets.randbelow(10**6):06d}"
        now = datetime.now(timezone.utc)
        await db.execute(
            delete(PasswordResetCode).where(PasswordResetCode.user_id == user.id)
        )
        db.add(
            PasswordResetCode(
                user_id=user.id,
                code_hash=_code_hash(user.id, code),
                attempts=0,
                created_at=now,
                expires_at=now + timedelta(minutes=RESET_MINUTES),
            )
        )
        await db.commit()
        await mailer.send(
            user.email,
            "Your GoodScroll reset code",
            f"Your code to reset your GoodScroll password is {code}.\n\n"
            f"It works for {RESET_MINUTES} minutes. If you didn't ask for this, ignore "
            "this email; your password hasn't changed.",
        )
    return {"ok": True}


@router.post("/password-reset/confirm", response_model=AuthOut)
async def confirm_reset(body: ResetConfirm, request: Request, db: AsyncSession = Depends(get_db)):
    email = body.email.strip().lower()
    reset_limiter.hit(f"confirm-ip:{client_ip(request)}")
    invalid = _bad_request("invalid_code", "That code is wrong or has expired.")
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        raise invalid
    now = datetime.now(timezone.utc)
    reset = await db.scalar(
        select(PasswordResetCode).where(
            PasswordResetCode.user_id == user.id,
            PasswordResetCode.used_at.is_(None),
            PasswordResetCode.expires_at > now,
        )
    )
    if reset is None or reset.attempts >= RESET_MAX_ATTEMPTS:
        raise invalid
    if not secrets.compare_digest(reset.code_hash, _code_hash(user.id, body.code.strip())):
        reset.attempts += 1
        await db.commit()
        raise invalid
    _check_password(body.new_password)
    reset.used_at = now
    user.password_hash = await hash_password(body.new_password)
    await revoke_sessions(db, user.id)
    token = await create_session(db, user.id)
    await db.commit()
    return AuthOut(token=token, user=user_out(user))


@router.delete("/me")
async def delete_account(
    body: AccountDelete,
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await verify_password(body.password, user.password_hash):
        raise _bad_request("bad_credentials", "Your password is wrong.", 401)
    # Foreign keys cascade, so this removes every project, card, answer,
    # feed, saved item and session the user had.
    await db.execute(delete(User).where(User.id == user.id))
    await db.commit()
    return {"ok": True}


@router.post("/check-key")
async def check_key(request: Request, user: User = Depends(current_user)):
    """Check the Anthropic key in X-Anthropic-Key works, without spending tokens."""
    key = anthropic_key(request)
    if not key:
        raise llm.MissingKeyError()
    await llm.check_key(key)
    return {"ok": True}
