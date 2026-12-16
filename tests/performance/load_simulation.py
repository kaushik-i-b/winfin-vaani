"""Load harness: N concurrent SIMULATED calls through the running API.

Measures what can honestly be measured without providers: API latency for call creation, conversation
engine processing time per turn (engine_ms, measured), end-to-end completion, audit-chain integrity and
the async writer queue. Speech/telephony timings in simulation are synthetic and are NOT reported as
provider latency.

    python tests/performance/load_simulation.py --base http://localhost:8000 --calls 20 --concurrency 10

Never uses real providers: it refuses to run unless the API reports APP_MODE=simulation.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import statistics
import time
from pathlib import Path
from typing import Any

import httpx


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    f, c = int(k), min(int(k) + 1, len(v) - 1)
    return round(v[f] + (v[c] - v[f]) * (k - f), 2)


RATE_LIMITED = 0


async def req(client: httpx.AsyncClient, method: str, url: str, **kw: Any) -> httpx.Response:
    """One request; backs off on HTTP 429 (the API rate-limits per token) instead of failing the call."""
    global RATE_LIMITED
    for attempt in range(30):
        r = await client.request(method, url, **kw)
        if r.status_code != 429:
            return r
        RATE_LIMITED += 1
        await asyncio.sleep(min(5.0, 0.5 * (attempt + 1)))
    return r


async def one_call(client: httpx.AsyncClient, headers: dict[str, str], scenario: str, timeout: float) -> dict[str, Any]:
    t0 = time.perf_counter()
    r = await req(client, "POST", "/api/calls", headers=headers,
                  json={"mode": "simulation", "scenario_code": scenario, "speed": 0})
    create_ms = (time.perf_counter() - t0) * 1000
    if r.status_code != 201:
        return {"ok": False, "error": f"create {r.status_code}: {r.text[:200]}", "create_ms": create_ms}
    cid = r.json()["call"]["id"]
    end = time.time() + timeout
    c: dict[str, Any] = {}
    while time.time() < end:
        g = await req(client, "GET", f"/api/calls/{cid}", headers=headers)
        if g.status_code == 200:
            c = g.json()["call"]
            if c["status"] in ("completed", "failed") and c.get("disposition"):
                break
        await asyncio.sleep(1.0)
    else:
        return {"ok": False, "error": "timeout", "call_id": cid, "create_ms": create_ms}
    total_s = time.perf_counter() - t0
    rj: dict[str, Any] = {}
    for _ in range(60):
        rep = await req(client, "GET", f"/api/calls/{cid}/report", headers=headers)
        if rep.status_code == 200 and rep.json().get("call", {}).get("disposition"):
            rj = rep.json()
            break
        await asyncio.sleep(1.0)
    verify = (await req(client, "GET", f"/api/audit/verify/{cid}", headers=headers)).json()
    engine = [t["engine_ms"] for t in c.get("metrics", {}).get("turns", []) if t.get("engine_ms") is not None]
    return {"ok": c["status"] == "completed", "call_id": cid, "scenario": scenario, "create_ms": create_ms,
            "total_s": total_s, "disposition": c.get("disposition"), "audit_valid": verify.get("valid"),
            "audit_events": verify.get("events"), "report_generated": bool(rj), "engine_ms": engine}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("API_BASE", "http://localhost:8000"))
    ap.add_argument("--calls", type=int, default=20)
    ap.add_argument("--concurrency", type=int, default=10)
    ap.add_argument("--scenarios", default="S01,S02,S03,S04,S05,S06,S07,S08,S10,S11")
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--email", default="admin@winfin.demo")
    ap.add_argument("--password", default=os.environ.get("DEMO_PASSWORD", "Vaani@2026"))
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    async with httpx.AsyncClient(base_url=a.base, timeout=30) as client:
        health = (await client.get("/api/health")).json()
        if health.get("mode") != "simulation":
            raise SystemExit(f"refusing to load-test: API mode is {health.get('mode')!r}, not 'simulation'")
        tok = (await client.post("/api/auth/login", json={"email": a.email, "password": a.password})).json()
        headers = {"authorization": f"Bearer {tok['access_token']}"}
        scen = a.scenarios.split(",")
        sem = asyncio.Semaphore(a.concurrency)
        max_queue = 0

        async def watch() -> None:
            nonlocal max_queue
            while True:
                h = (await client.get("/api/health")).json()
                max_queue = max(max_queue, int(h["checks"].get("writer_pending", h["checks"].get("writer_queue", 0))))
                await asyncio.sleep(0.5)

        async def guarded(i: int) -> dict[str, Any]:
            async with sem:
                return await one_call(client, headers, scen[i % len(scen)], a.timeout)

        watcher = asyncio.create_task(watch())
        t0 = time.perf_counter()
        results = await asyncio.gather(*(guarded(i) for i in range(a.calls)))
        wall = time.perf_counter() - t0
        watcher.cancel()
        final_health = (await client.get("/api/health")).json()["checks"]

    ok = [r for r in results if r["ok"]]
    engine = [x for r in ok for x in r["engine_ms"]]
    summary = {
        "mode": "simulation (synthetic speech timings; engine_ms and API latencies are measured)",
        "calls": a.calls, "concurrency": a.concurrency, "completed": len(ok),
        "failed": [r.get("error") for r in results if not r["ok"]],
        "audit_chains_valid": sum(1 for r in ok if r["audit_valid"]),
        "reports_generated": sum(1 for r in ok if r["report_generated"]),
        "rate_limited_retries": RATE_LIMITED,
        "wall_s": round(wall, 2), "calls_per_minute": round(len(ok) / wall * 60, 1) if wall else None,
        "create_call_ms": {"p50": pct([r["create_ms"] for r in results], 50),
                           "p95": pct([r["create_ms"] for r in results], 95),
                           "p99": pct([r["create_ms"] for r in results], 99)},
        "engine_ms_per_turn": {"n": len(engine), "p50": pct(engine, 50), "p95": pct(engine, 95),
                               "p99": pct(engine, 99), "mean": round(statistics.mean(engine), 2) if engine else None},
        "max_writer_pending": max_queue,
        "writer_dropped": final_health.get("writer_dropped"),
        "dispositions": {d: sum(1 for r in ok if r["disposition"] == d) for d in {r["disposition"] for r in ok}},
    }
    print(json.dumps(summary, indent=2))
    if a.out:
        payload = json.dumps({"summary": summary, "results": results}, indent=2, default=str)
        await asyncio.to_thread(Path(a.out).write_text, payload)


if __name__ == "__main__":
    asyncio.run(main())
