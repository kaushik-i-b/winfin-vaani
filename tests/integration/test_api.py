"""End-to-end API behaviour on a real database: simulation calls, audit integrity, RBAC, tenant
isolation, consent/opt-out, and the guarantees that real mode never dials or falls back silently."""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine

from .conftest import TEST_DB, login, run_async, wait_call

pytestmark = pytest.mark.db


def start(api: Any, h: dict, scenario: str, **kw: Any) -> str:
    r = api.post("/api/calls", headers=h, json={"mode": "simulation", "scenario_code": scenario, "speed": 0, **kw})
    assert r.status_code == 201, r.text
    return r.json()["call"]["id"]


def test_health(api: Any) -> None:
    r = api.get("/api/health").json()
    assert r["status"] in ("ok", "degraded") and r["checks"]["database"] == "ok"
    assert r["mode"] == "simulation"


def test_login_and_me(api: Any) -> None:
    h = login(api)
    me = api.get("/api/auth/me", headers=h).json()
    assert me["app_mode"] == "simulation" and me["real_calls_enabled"] is False
    assert api.post("/api/auth/login", json={"email": "admin@winfin.demo", "password": "wrong"}).status_code in (401, 429)
    assert api.get("/api/calls").status_code in (401, 403)


def test_simulated_call_end_to_end(api: Any) -> None:
    h = login(api)
    cid = start(api, h, "S08")
    rep = wait_call(api, h, cid)
    assert rep["simulated"] is True and rep["simulation_notice"]
    assert rep["call"]["disposition"] in ("qualified_callback", "callback_scheduled")
    assert rep["fields"]["loan_amount"]["value"] == 1_500_000
    assert rep["corrections"] and rep["corrections"][0]["field"] in ("loan_amount", "indicative_emi")
    assert rep["compliance"]["consent_validated"] and rep["compliance"]["ai_disclosure_delivered"]
    assert rep["compliance"]["audit_integrity"]["valid"]
    assert rep["latency_measured"] is False  # simulated timings are never presented as measured
    assert rep["speech"]["measured"] is False
    v = api.get(f"/api/audit/verify/{cid}", headers=h).json()
    assert v["valid"] and v["events"] > 50
    for fmt, ctype in (("csv", "text/csv"), ("pdf", "application/pdf")):
        r = api.get(f"/api/calls/{cid}/report?format={fmt}", headers=h)
        assert r.status_code == 200 and r.headers["content-type"].startswith(ctype)
    assert api.get(f"/api/calls/{cid}/report?format=pdf", headers=h).content[:4] == b"%PDF"


def test_audit_events_are_append_only(api: Any) -> None:
    async def attempt(sql: str) -> str:
        eng = create_async_engine(TEST_DB)
        try:
            async with eng.begin() as conn:
                await conn.execute(text(sql))
            return "succeeded"
        except Exception as exc:  # noqa: BLE001
            return str(exc).lower()
        finally:
            await eng.dispose()

    for sql in ("UPDATE audit_events SET event_type = event_type WHERE event_id = (SELECT event_id FROM audit_events LIMIT 1)",
                "DELETE FROM audit_events WHERE event_id = (SELECT event_id FROM audit_events LIMIT 1)",
                "TRUNCATE audit_events"):
        out = run_async(attempt(sql))
        assert out != "succeeded" and ("append-only" in out or "immutable" in out), out


def test_opt_out_flow(api: Any) -> None:
    h = login(api)
    cid = start(api, h, "S09")
    rep = wait_call(api, h, cid)
    assert rep["call"]["disposition"] == "opted_out"
    # a simulated opt-out is recorded but does not block future simulations of the demo customer
    rep2 = wait_call(api, h, start(api, h, "S09"))
    assert rep2["call"]["disposition"] == "opted_out"


def test_human_transfer_queues_priority_callback(api: Any) -> None:
    h = login(api)
    rep = wait_call(api, h, start(api, h, "S10"))
    assert rep["call"]["disposition"] == "human_transfer"
    assert any(c["kind"] == "human_executive" for c in rep["callbacks"])


def test_customer_without_consent_is_rejected(api: Any) -> None:
    h = login(api)
    customers = api.get("/api/customers", headers=h).json()
    no_consent = [c for c in customers if not c.get("consent_active")]
    if not no_consent:
        pytest.skip("seed has no customer without consent")
    r = api.post("/api/calls", headers=h, json={"mode": "simulation", "customer_id": no_consent[0]["id"],
                                                 "product_code": "personal_loan", "speed": 0})
    assert r.status_code == 422
    assert any(not c["passed"] for c in r.json()["detail"]["checks"])


def test_real_call_never_dials_when_disabled(api: Any) -> None:
    h = login(api)
    r = api.post("/api/calls", headers=h, json={"mode": "phone", "phone_number": "+919000000101",
                                                 "product_code": "personal_loan", "confirm_real_call": True})
    assert r.status_code == 403
    r = api.post("/api/calls", headers=h, json={"mode": "phone", "phone_number": "+919000000101",
                                                 "product_code": "personal_loan"})
    assert r.status_code in (400, 403)


def test_browser_mode_without_providers_is_409_not_simulated(api: Any) -> None:
    h = login(api)
    r = api.post("/api/calls", headers=h, json={"mode": "browser", "scenario_code": "S01"})
    assert r.status_code == 409
    assert "simulat" not in str(r.json()).lower() or "not" in str(r.json()).lower()


def test_playground_tts_needs_real_provider(api: Any) -> None:
    h = login(api)
    r = api.post("/api/playground/tts", headers=h, json={"text": "नमस्ते", "language": "hi-IN"})
    assert r.status_code in (409, 422)


@pytest.mark.parametrize(("who", "method", "path", "body"), [
    ("viewer", "post", "/api/calls", {"mode": "simulation", "scenario_code": "S01", "speed": 0}),
    ("operator", "get", "/api/audit/export", None),
    ("viewer", "get", "/api/users", None),
    ("operator", "put", "/api/products/personal_loan", {}),
])
def test_rbac(api: Any, who: str, method: str, path: str, body: Any) -> None:
    h = login(api, who)
    r = getattr(api, method)(path, headers=h, **({"json": body} if body is not None else {}))
    assert r.status_code == 403


def test_recording_unavailable_for_simulated_call(api: Any) -> None:
    h = login(api)
    calls = api.get("/api/calls", headers=h).json()
    cid = (calls["items"] if isinstance(calls, dict) else calls)[0]["id"]
    assert api.get(f"/api/calls/{cid}/recording", headers=h).status_code == 404
    assert api.get(f"/api/calls/{cid}/recording", headers=login(api, "viewer")).status_code == 403


def test_webhook_signature_required(api: Any) -> None:
    r = api.post("/api/webhooks/exotel/status/some-call?sig=bad", data={"Status": "completed"})
    assert r.status_code == 403


def test_tenant_isolation(api: Any) -> None:
    from winfin_api.db import models as m
    from winfin_api.security import hash_password

    email = f"admin-{uuid.uuid4().hex[:6]}@other.test"

    async def make_tenant() -> None:
        eng = create_async_engine(TEST_DB)
        async with eng.begin() as conn:
            from sqlalchemy.ext.asyncio import AsyncSession

            async with AsyncSession(bind=conn) as db:
                role = (await db.execute(select(m.Role).where(m.Role.name == "admin"))).scalar_one()
                t = m.Tenant(name="Other Bank", slug=f"other-{uuid.uuid4().hex[:6]}", settings={})
                db.add(t)
                await db.flush()
                db.add(m.User(tenant_id=t.id, email=email, full_name="Other Admin",
                              password_hash=hash_password("Other@2026"), role_id=role.id))
                await db.flush()
        await eng.dispose()

    run_async(make_tenant())
    other = api.post("/api/auth/login", json={"email": email, "password": "Other@2026"})
    assert other.status_code == 200, other.text
    oh = {"authorization": f"Bearer {other.json()['access_token']}"}
    h = login(api)
    calls = api.get("/api/calls", headers=h).json()
    cid = (calls["items"] if isinstance(calls, dict) else calls)[0]["id"]
    assert api.get(f"/api/calls/{cid}", headers=oh).status_code == 404
    assert api.get(f"/api/calls/{cid}/report", headers=oh).status_code == 404
    oc = api.get("/api/calls", headers=oh).json()
    assert not (oc["items"] if isinstance(oc, dict) else oc)
    assert not api.get("/api/customers", headers=oh).json()


def test_llm_timeout_recovery_scenario(api: Any) -> None:
    """S12: the (clearly simulated) LLM stalls; the real engine times out, audits PROVIDER_ERROR and
    recovers with approved wording instead of going silent."""
    h = login(api)
    cid = start(api, h, "S12")
    rep = wait_call(api, h, cid, timeout=90)
    assert rep["call"]["disposition"] in ("callback_scheduled", "qualified_callback")
    assert rep["event_counts"].get("PROVIDER_ERROR", 0) >= 1
    assert rep["compliance"]["provider_errors"] >= 1
    assert rep["compliance"]["audit_integrity"]["valid"]
