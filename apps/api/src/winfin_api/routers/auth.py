from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import models as m
from ..db.session import get_db
from ..deps import current_user, get_state
from ..security import Principal, RateLimiter, create_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])
_login_limiter = RateLimiter(10, 60)


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/login")
async def login(body: LoginIn, request: Request, db: AsyncSession = Depends(get_db)) -> dict:
    ip = request.client.host if request.client else "?"
    if not _login_limiter.allow(f"{ip}:{body.email.lower()}"):
        raise HTTPException(429, "too many login attempts; wait a minute")
    user = (await db.execute(select(m.User).where(m.User.email == body.email.lower().strip(),
                                                  m.User.is_active.is_(True)))).scalars().first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "invalid email or password")
    user.last_login_at = datetime.now(UTC)
    await db.commit()
    p = Principal(user.id, user.tenant_id, user.email, user.full_name, user.role.name,
                  frozenset(pm.code for pm in user.role.permissions))
    return {"access_token": create_token(p), "token_type": "bearer", "user": _me(p)}


def _me(p: Principal) -> dict:
    return {"id": p.user_id, "tenant_id": p.tenant_id, "email": p.email, "name": p.name, "role": p.role,
            "permissions": sorted(p.permissions)}


@router.get("/me")
async def me(request: Request, user: Principal = Depends(current_user)) -> dict:
    s = get_state(request).settings
    return {**_me(user), "app_mode": s.app_mode, "real_calls_enabled": s.enable_real_calls,
            "bulk_calls_enabled": s.enable_bulk_calls}
