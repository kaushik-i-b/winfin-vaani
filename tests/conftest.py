"""Shared fixtures. Unit/contract tests need no network, credentials or database."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from winfin_api.services.catalog import PRODUCTS_BY_CODE
from winfin_api.services.scenarios import SCENARIOS
from winfin_audit import AuditChain
from winfin_contracts.events import AuditEvent
from winfin_conversation.engine import ConversationEngine, EngineConfig
from winfin_conversation.state import ConversationState

IST = ZoneInfo("Asia/Kolkata")
FIXED_NOW = datetime(2026, 12, 16, 11, 0, tzinfo=IST)  # Wednesday 11:00 IST


class Harness:
    """Runs the real conversation engine without telephony, collecting audit events and replies."""

    def __init__(self, product_code: str = "personal_loan", language: str = "en-IN", name: str = "Test Customer",
                 llm: Any = None, use_llm: bool = False, recording: bool = False, **config: Any):
        self.events: list[AuditEvent] = []
        self.chain = AuditChain()
        self.state = ConversationState(call_id="call-test", customer_name=name, product_code=product_code,
                                       language=language)
        self.engine = ConversationEngine(
            state=self.state, product=PRODUCTS_BY_CODE[product_code], emit=self._emit, llm=llm,
            config=EngineConfig(use_llm=use_llm, recording_enabled=recording, **config),
            products_by_code=PRODUCTS_BY_CODE, now=lambda: FIXED_NOW)

    async def _emit(self, event_type: Any, **fields: Any) -> None:
        fields.setdefault("component", "test")
        ev = AuditEvent(call_id="call-test", tenant_id="t", session_id="s", event_type=event_type, **fields)
        self.events.append(self.chain.seal(ev))

    async def open(self) -> list[Any]:
        return await self.engine.opening()

    async def say(self, text: str) -> list[Any]:
        return [r async for r in self.engine.respond(text)]

    def types(self) -> list[str]:
        return [str(e.event_type) for e in self.events]


@pytest.fixture
def harness() -> type[Harness]:
    return Harness


@pytest.fixture
def scenarios() -> dict[str, Any]:
    return {s.code: s for s in SCENARIOS}


@pytest.fixture(autouse=True)
def _no_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Automated tests must never reach real providers (and never place paid calls).

    Only loopback connections (local PostgreSQL/Redis/API) are allowed.
    """
    import socket

    for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(var, raising=False)  # a loopback proxy would otherwise tunnel past the guard
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex

    def _check(addr: Any) -> None:
        host = addr[0] if isinstance(addr, tuple) else addr
        if isinstance(host, str) and (host.startswith("127.") or host in ("::1", "localhost") or host.startswith("/")):
            return
        if not isinstance(addr, tuple):  # unix sockets
            return
        raise RuntimeError(f"external network access blocked in tests: {addr!r}")

    def guarded_connect(self: socket.socket, addr: Any) -> Any:
        _check(addr)
        return real_connect(self, addr)

    def guarded_connect_ex(self: socket.socket, addr: Any) -> Any:
        _check(addr)
        return real_connect_ex(self, addr)

    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
