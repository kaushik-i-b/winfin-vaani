"""WebSocket endpoints: live dashboards, browser voice, Exotel media stream."""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from ..db import models as m
from ..deps import ws_user
from ..security import verify_media_token
from ..services.bus import GLOBAL

router = APIRouter(tags=["websocket"])


async def _pump(ws: WebSocket, channel: str, tenant_id: str, first: list[dict] | None = None) -> None:
    st = ws.app.state.winfin
    q = st.bus.subscribe(channel)
    try:
        for msg in first or []:
            await ws.send_json(msg)

        async def reader() -> None:
            while True:
                await ws.receive_text()  # keepalive / ignore client messages

        rtask = asyncio.create_task(reader())
        try:
            while not rtask.done():
                try:
                    msg = await asyncio.wait_for(q.get(), timeout=15)
                except TimeoutError:
                    await ws.send_json({"type": "ping"})
                    continue
                if channel == GLOBAL:
                    call = msg.get("call") or {}
                    cid = msg.get("call_id") or call.get("id")
                    live = st.manager.calls.get(cid) if cid else None
                    if live is not None and live.tenant_id != tenant_id:
                        continue
                await ws.send_json(msg)
        finally:
            rtask.cancel()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        st.bus.unsubscribe(channel, q)


@router.websocket("/ws/live")
async def ws_live(ws: WebSocket) -> None:
    user = ws_user(ws)
    if user is None or not user.can("calls:read"):
        await ws.close(code=4401)
        return
    await ws.accept()
    st = ws.app.state.winfin
    snapshot = [{"type": "snapshot", "calls": [c.summary() for c in st.manager.calls.values()
                                                if c.tenant_id == user.tenant_id and not c.finalized]}]
    await _pump(ws, GLOBAL, user.tenant_id, snapshot)


@router.websocket("/ws/calls/{call_id}")
async def ws_call(ws: WebSocket, call_id: str) -> None:
    user = ws_user(ws)
    if user is None or not user.can("calls:read"):
        await ws.close(code=4401)
        return
    st = ws.app.state.winfin
    live = st.manager.calls.get(call_id)
    if live is not None and live.tenant_id != user.tenant_id:
        await ws.close(code=4404)
        return
    await ws.accept()
    first = []
    if live is not None:
        first.append({"type": "snapshot", "call": live.summary(), "state": live.state_view() if live.engine else None,
                      "events": live.events[-1500:], "transcript": live.transcript, "turn_metrics": live.turn_metrics,
                      "finalized": live.finalized})
    else:
        first.append({"type": "snapshot", "call": None, "finalized": True})
    await _pump(ws, call_id, user.tenant_id, first)


@router.websocket("/ws/voice/{call_id}")
async def ws_voice(ws: WebSocket, call_id: str) -> None:
    """Browser voice (Mode B): binary PCM16 mono 16 kHz in both directions; JSON {"type":"clear"} on barge-in."""
    user = ws_user(ws)
    st = ws.app.state.winfin
    live = st.manager.calls.get(call_id)
    if user is None or live is None or live.tenant_id != user.tenant_id or live.mode != "browser" or live.pipeline:
        await ws.close(code=4403)
        return
    await ws.accept()
    await st.manager.attach_browser(live, ws)


@router.websocket("/ws/exotel/{call_id}")
async def ws_exotel(ws: WebSocket, call_id: str) -> None:
    """Exotel AgentStream bidirectional media for an outbound call we initiated."""
    st = ws.app.state.winfin
    token = ws.query_params.get("token", "")
    live = st.manager.calls.get(call_id)
    if live is None or not verify_media_token(call_id, token) or live.pipeline is not None:
        await ws.close(code=4403)
        return
    rate = int(ws.query_params.get("sample-rate") or st.settings.exotel_sample_rate)
    if rate not in (8000, 16000, 24000):
        rate = 8000
    await ws.accept()
    if live.task and not live.task.done():
        live.task.cancel()  # ring timeout no longer needed
    await st.manager.attach_exotel(live, ws, rate)


@router.websocket("/ws/exotel-inbound/{tenant_slug}")
async def ws_exotel_inbound(ws: WebSocket, tenant_slug: str) -> None:
    """Inbound calls: configure this URL (with ?token=<INBOUND token>) in an Exotel App Bazaar Voicebot applet."""
    st = ws.app.state.winfin
    if not verify_media_token(f"inbound:{tenant_slug}", ws.query_params.get("token", "")):
        await ws.close(code=4403)
        return
    async with st.factory() as db:
        tenant = (await db.execute(select(m.Tenant).where(m.Tenant.slug == tenant_slug))).scalar_one_or_none()
    if tenant is None:
        await ws.close(code=4404)
        return
    if not st.settings.enable_real_calls:
        await ws.close(code=4403)
        return
    rate = int(ws.query_params.get("sample-rate") or st.settings.exotel_sample_rate)
    await ws.accept()
    with contextlib.suppress(Exception):
        await st.manager.attach_exotel(None, ws, rate if rate in (8000, 16000, 24000) else 8000,
                                       inbound_tenant=tenant.id)
