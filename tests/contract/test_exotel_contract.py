"""Exotel AgentStream contract tests (Calls/connect form + bidirectional media WebSocket protocol).

Reference: github.com/exotel/Agent-Stream. No real call is ever placed: HTTP is mocked with respx.
"""
from __future__ import annotations

import base64
import json
from urllib.parse import parse_qsl

import httpx
import pytest
import respx

from winfin_contracts.providers import OutboundCallRequest, ProviderError, ProviderStatus
from winfin_providers.exotel import ExotelProvider, chunk_bytes, clear_message, media_message, parse_inbound


def _provider(**kw: object) -> ExotelProvider:
    args = dict(account_sid="acme1", api_key="KEY", api_token="TOKEN", caller_id="08012345678", region="in")
    args.update(kw)
    return ExotelProvider(**args)  # type: ignore[arg-type]


def _req(**kw: object) -> OutboundCallRequest:
    args = dict(call_id="c1", to_number="+919000000101", stream_url="wss://vaani.example.in/ws/exotel/c1?token=t",
                status_callback_url="https://vaani.example.in/api/webhooks/exotel/status/c1?sig=s", record=False,
                time_limit_s=600)
    args.update(kw)
    return OutboundCallRequest(**args)  # type: ignore[arg-type]


@respx.mock
async def test_connect_request_shape() -> None:
    route = respx.post("https://api.in.exotel.com/v1/Accounts/acme1/Calls/connect.json").mock(
        return_value=httpx.Response(200, json={"Call": {"Sid": "abc123", "Status": "in-progress"}}))
    res = await _provider().start_outbound_call(_req())
    assert res.provider_call_id == "abc123"
    req = route.calls.last.request
    assert req.headers["authorization"].startswith("Basic ")
    assert base64.b64decode(req.headers["authorization"][6:]).decode() == "KEY:TOKEN"
    form = parse_qsl(req.content.decode())
    keys = [k for k, _ in form]
    d = dict(form)
    assert d["From"] == "+919000000101" and d["CallerId"] == "08012345678"
    assert d["StreamType"] == "bidirectional" and d["StreamUrl"].startswith("wss://")
    assert d["Record"] == "false" and d["TimeLimit"] == "600"
    assert keys.count("StatusCallbackEvents[]") == 2


@pytest.mark.parametrize(("region", "base"), [("in", "https://api.in.exotel.com"), ("sg", "https://api.exotel.com")])
def test_region_base(region: str, base: str) -> None:
    assert _provider(region=region).base == base


async def test_stream_url_length_limit() -> None:
    with pytest.raises(ProviderError):
        await _provider().start_outbound_call(_req(stream_url="wss://x/" + "a" * 600))


async def test_not_configured_never_dials() -> None:
    p = _provider(api_key=None)
    assert p.info().status == ProviderStatus.NOT_CONFIGURED
    with respx.mock(assert_all_called=False) as mock:
        route = mock.post(url__regex=r".*exotel.*").mock(return_value=httpx.Response(200))
        with pytest.raises(ProviderError):
            await p.start_outbound_call(_req())
        assert not route.called


@respx.mock
async def test_http_error_is_provider_error() -> None:
    respx.post(url__regex=r".*/Calls/connect.json").mock(return_value=httpx.Response(401, text="unauthorised"))
    with pytest.raises(ProviderError):
        await _provider().start_outbound_call(_req())


@pytest.mark.parametrize("snake", [True, False])
def test_parse_start_and_media(snake: bool) -> None:
    sid_key = "stream_sid" if snake else "streamSid"
    start = {"event": "start", sid_key: "S1", "start": {sid_key: "S1", ("call_sid" if snake else "callSid"): "C1",
                                                       "media_format": {"encoding": "raw/slin", "sample_rate": "8000"}}}
    ev = parse_inbound(json.dumps(start))
    assert ev is not None and ev.event == "start" and ev.stream_sid == "S1" and ev.call_sid == "C1"
    pcm = b"\x01\x00" * 160
    media = {"event": "media", sid_key: "S1", "media": {"payload": base64.b64encode(pcm).decode(), "chunk": 1}}
    ev = parse_inbound(json.dumps(media))
    assert ev is not None and ev.audio == pcm


def test_parse_other_events() -> None:
    assert parse_inbound(json.dumps({"event": "connected"})).event == "connected"  # type: ignore[union-attr]
    assert parse_inbound(json.dumps({"event": "dtmf", "dtmf": {"digit": "5"}})).dtmf == "5"  # type: ignore[union-attr]
    assert parse_inbound(json.dumps({"event": "mark", "mark": {"name": "t1"}})).mark == "t1"  # type: ignore[union-attr]
    assert parse_inbound(json.dumps({"event": "stop", "stream_sid": "S1"})).event == "stop"  # type: ignore[union-attr]
    assert parse_inbound("not json") is None


def test_outbound_messages() -> None:
    m = json.loads(media_message("S1", b"\x00\x00" * 160))
    assert m["event"] == "media" and m["stream_sid"] == "S1"
    assert base64.b64decode(m["media"]["payload"]) == b"\x00\x00" * 160
    assert json.loads(clear_message("S1")) == {"event": "clear", "stream_sid": "S1"}


@pytest.mark.parametrize("rate", [8000, 16000, 24000])
def test_chunks_are_multiples_of_320_bytes(rate: int) -> None:
    n = chunk_bytes(rate)
    assert n % 320 == 0 and n >= 320
