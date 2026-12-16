"""Authentication, RBAC, field encryption, phone hashing, webhook signing, rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

PERMISSIONS: dict[str, str] = {
    "calls:read": "View calls, transcripts and live sessions",
    "calls:start": "Start simulated or browser conversations",
    "calls:real": "Start real telephone calls",
    "calls:control": "Operator controls on live calls",
    "campaigns:manage": "Create and run campaigns",
    "customers:read": "View customers and leads (masked)",
    "customers:pii": "View unmasked customer phone numbers",
    "products:manage": "Edit loan products",
    "agents:manage": "Configure AI agents and providers",
    "recordings:play": "Play authorised call recordings (access is audited)",
    "audit:read": "Read audit events",
    "audit:export": "Export audit events",
    "compliance:manage": "Manage consent and suppression lists",
    "reports:read": "View reports and analytics",
    "costs:read": "View cost analytics",
    "admin:manage": "Administer users and settings",
}

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "admin": list(PERMISSIONS),
    "supervisor": ["calls:read", "calls:start", "calls:real", "calls:control", "campaigns:manage", "customers:read",
                   "reports:read", "costs:read", "audit:read", "products:manage", "recordings:play"],
    "operator": ["calls:read", "calls:start", "calls:control", "customers:read", "reports:read"],
    "compliance_officer": ["calls:read", "customers:read", "audit:read", "audit:export", "compliance:manage",
                           "reports:read", "recordings:play"],
    "viewer": ["calls:read", "reports:read"],
}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt(rounds=10)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


@dataclass(slots=True)
class Principal:
    user_id: str
    tenant_id: str
    email: str
    name: str
    role: str
    permissions: frozenset[str]

    def can(self, perm: str) -> bool:
        return perm in self.permissions


def create_token(p: Principal) -> str:
    s = get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": p.user_id, "tid": p.tenant_id, "email": p.email, "name": p.name, "role": p.role,
        "perms": sorted(p.permissions), "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=s.jwt_ttl_minutes)).timestamp()), "iss": "winfin-vaani",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> Principal:
    s = get_settings()
    d = jwt.decode(token, s.jwt_secret, algorithms=["HS256"], issuer="winfin-vaani")
    return Principal(d["sub"], d["tid"], d["email"], d["name"], d["role"], frozenset(d.get("perms", [])))


# --------------------------------------------------------------- field encryption
def _fernet() -> Fernet:
    s = get_settings()
    key = s.field_encryption_key
    if not key:
        if s.is_production:
            raise RuntimeError("FIELD_ENCRYPTION_KEY is required in production")
        # Development: derive a stable key from the JWT secret (documented; never used in production).
        key = base64.urlsafe_b64encode(hashlib.sha256(("fek:" + s.jwt_secret).encode()).digest()).decode()
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt_field(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_field(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("cannot decrypt field (wrong FIELD_ENCRYPTION_KEY?)") from exc


def phone_hash(msisdn_e164: str) -> str:
    """Keyed hash so suppression/consent lookups work without storing plaintext numbers."""
    s = get_settings()
    return hmac.new(("phone:" + s.jwt_secret).encode(), msisdn_e164.encode(), hashlib.sha256).hexdigest()


# --------------------------------------------------------------- webhook signatures
def sign_webhook(call_id: str) -> str:
    s = get_settings()
    secret = (s.webhook_secret or s.jwt_secret).encode()
    return hmac.new(secret, f"wh:{call_id}".encode(), hashlib.sha256).hexdigest()[:32]


def verify_webhook(call_id: str, sig: str) -> bool:
    return hmac.compare_digest(sign_webhook(call_id), sig or "")


def media_token(call_id: str, ttl_s: int = 900) -> str:
    s = get_settings()
    exp = int(time.time()) + ttl_s
    mac = hmac.new(s.jwt_secret.encode(), f"media:{call_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:24]
    return f"{exp}.{mac}"


def verify_media_token(call_id: str, token: str) -> bool:
    try:
        exp_s, mac = token.split(".", 1)
        exp = int(exp_s)
    except (ValueError, AttributeError):
        return False
    if exp < time.time():
        return False
    s = get_settings()
    good = hmac.new(s.jwt_secret.encode(), f"media:{call_id}:{exp}".encode(), hashlib.sha256).hexdigest()[:24]
    return hmac.compare_digest(good, mac)


# --------------------------------------------------------------- rate limiting
class RateLimiter:
    """Sliding-window limiter per key (in-process; put a shared limiter in Nginx/Redis for multi-instance)."""

    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit = limit
        self.window = window_s
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True
