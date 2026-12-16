"""API integration tests run the real FastAPI app (lifespan, seed, writer, simulation runner) against a
dedicated PostgreSQL test database. Skipped automatically when TEST_DATABASE_URL is unreachable.

    createdb winfin_vaani_test && (cd apps/api && DATABASE_URL=... alembic upgrade head)
"""
from __future__ import annotations

import asyncio
import os
import socket
import time
from collections.abc import Iterator
from typing import Any
from urllib.parse import urlparse

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL",
                         "postgresql+asyncpg://winfin:winfin@localhost:5432/winfin_vaani_test")


def _db_reachable() -> bool:
    u = urlparse(TEST_DB.replace("+asyncpg", ""))
    try:
        with socket.create_connection((u.hostname or "localhost", u.port or 5432), timeout=1):
            return True
    except OSError:
        return False


@pytest.fixture(scope="session")
def api() -> Iterator[Any]:
    if not _db_reachable():
        pytest.skip("PostgreSQL test database not reachable")
    os.environ.update({
        "DATABASE_URL": TEST_DB, "APP_ENV": "test", "APP_MODE": "simulation", "SEED_DEMO_DATA": "true",
        "RATE_LIMIT_PER_MINUTE": "100000", "ENABLE_REAL_CALLS": "false", "ENABLE_BULK_CALLS": "false",
        "WEBHOOK_SECRET": "test-webhook-secret",
    })
    for k in ("REDIS_URL", "TEMPORAL_ADDRESS", "SARVAM_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY",
              "EXOTEL_API_KEY", "EXOTEL_API_TOKEN", "EXOTEL_ACCOUNT_SID", "ASSEMBLYAI_API_KEY"):
        os.environ.pop(k, None)
    from winfin_api.config import get_settings

    get_settings.cache_clear()
    from fastapi.testclient import TestClient

    from winfin_api.main import app

    with TestClient(app) as client:
        yield client


_TOKENS: dict[str, dict[str, str]] = {}


def login(api: Any, who: str = "admin") -> dict[str, str]:
    """Tokens are cached per user: the login endpoint is rate limited (10/min) by design."""
    if who in _TOKENS:
        return _TOKENS[who]
    r = api.post("/api/auth/login", json={"email": f"{who}@winfin.demo", "password": "Vaani@2026"})
    assert r.status_code == 200, r.text
    _TOKENS[who] = {"authorization": f"Bearer {r.json()['access_token']}"}
    return _TOKENS[who]


def wait_call(api: Any, headers: dict, call_id: str, timeout: float = 60) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        r = api.get(f"/api/calls/{call_id}", headers=headers)
        c = r.json()["call"]
        if c["status"] in ("completed", "failed", "rejected") and c.get("disposition"):
            # allow the async writer + post-call report to land
            for _ in range(50):
                rep = api.get(f"/api/calls/{call_id}/report", headers=headers)
                if rep.status_code == 200 and rep.json().get("call", {}).get("disposition") == c["disposition"]:
                    return rep.json()
                time.sleep(0.2)
            return rep.json()
        time.sleep(0.25)
    raise AssertionError(f"call {call_id} did not finish")


def run_async(coro: Any) -> Any:
    return asyncio.new_event_loop().run_until_complete(coro)
