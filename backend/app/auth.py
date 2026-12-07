"""Authentication: verify Supabase-issued JWTs and expose the current user.

Supported verification (first that is configured wins):
  1. JWT_SECRET   — HS256 (Supabase legacy JWT secret, or the local dev secret)
  2. SUPABASE_URL — asymmetric keys from <SUPABASE_URL>/auth/v1/.well-known/jwks.json
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import uuid

import jwt
from fastapi import Depends, Header

from app.config import get_settings
from app.database.db import service_tx
from app.errors import ApiError


@dataclass(frozen=True)
class CurrentUser:
    id: str
    phone: str | None = None


@lru_cache
def _jwks_client() -> jwt.PyJWKClient:
    url = get_settings().supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"  # type: ignore[union-attr]
    return jwt.PyJWKClient(url, cache_keys=True)


def decode_token(token: str) -> dict:
    s = get_settings()
    try:
        if s.jwt_secret:
            return jwt.decode(token, s.jwt_secret, algorithms=["HS256"], audience=s.jwt_audience)
        if s.supabase_url:
            key = _jwks_client().get_signing_key_from_jwt(token).key
            return jwt.decode(token, key, algorithms=["RS256", "ES256"], audience=s.jwt_audience)
    except jwt.ExpiredSignatureError as e:
        raise ApiError(401, "TOKEN_EXPIRED", "Session expired, please sign in again") from e
    except jwt.PyJWTError as e:
        raise ApiError(401, "INVALID_TOKEN", "Invalid session token") from e
    raise ApiError(500, "AUTH_NOT_CONFIGURED", "Set JWT_SECRET or SUPABASE_URL")


_known_users: set[str] = set()


def _ensure_profile(user_id: str, phone: str | None) -> None:
    """First request from a new account creates its public.users row."""
    if user_id in _known_users:
        return
    with service_tx() as c:
        c.execute("insert into users (id, phone) values (%s, %s) on conflict (id) do nothing", (user_id, phone))
    _known_users.add(user_id)


def current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "UNAUTHORIZED", "Sign in required")
    claims = decode_token(authorization.split(" ", 1)[1].strip())
    sub = claims.get("sub")
    try:
        uuid.UUID(str(sub))
    except ValueError as e:
        raise ApiError(401, "INVALID_TOKEN", "Token has no valid subject") from e
    _ensure_profile(sub, claims.get("phone"))
    return CurrentUser(id=sub, phone=claims.get("phone"))


CurrentUserDep = Depends(current_user)


def issue_dev_token(user_id: str, phone: str, ttl_days: int = 7) -> str:
    """Only used by /api/dev/login. Same claim shape Supabase uses."""
    s = get_settings()
    if not s.jwt_secret:
        raise ApiError(500, "AUTH_NOT_CONFIGURED", "JWT_SECRET required for dev login")
    now = datetime.now(timezone.utc)
    claims = {"sub": user_id, "phone": phone, "aud": s.jwt_audience, "role": "authenticated",
              "iat": now, "exp": now + timedelta(days=ttl_days)}
    return jwt.encode(claims, s.jwt_secret, algorithm="HS256")
