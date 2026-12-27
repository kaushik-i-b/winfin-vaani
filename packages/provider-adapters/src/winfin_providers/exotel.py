"""Exotel AgentStream / Connect Voice AI adapter.

Contract sources (developer.exotel.com was unreachable from the build host, so these
were taken from Exotel's own public repository github.com/exotel/Agent-Stream, its
OpenAPI spec docs/openapi/exotel-connect-voice-ai.yaml, and Pipecat's Exotel serializer):

Outbound:  POST {base}/v1/Accounts/{AccountSid}/Calls/connect.json   (HTTP Basic api_key:api_token)
           form: From (number to dial), CallerId (ExoPhone), StreamUrl (wss, <600 chars),
                 StreamType=bidirectional, StatusCallback, StatusCallbackEvents[], Record, TimeLimit, CustomField
           base: https://api.in.exotel.com (Mumbai) | https://api.exotel.com (Singapore)
           resp: {"Call": {"Sid": ..., "Status": "queued|in-progress|completed|failed|busy|no-answer"}}
Media WS:  Exotel connects to StreamUrl; ?sample-rate=8000|16000|24000
           in : {"event":"connected"} {"event":"start","start":{stream_sid,call_sid,account_sid,from,to,
                 custom_parameters,media_format}} {"event":"media","media":{"payload":b64 PCM16LE mono}}
                 {"event":"dtmf","dtmf":{"digit"}} {"event":"mark"} {"event":"stop"}
           out: {"event":"media","stream_sid":..,"media":{"payload":b64}}
                {"event":"mark","stream_sid":..,"mark":{"name":..}}  {"event":"clear","stream_sid":..}
           Closing the WebSocket ends the call. Field names vary (stream_sid vs streamSid); tolerate both.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass, field
from typing import Any

import httpx

from winfin_contracts.providers import (
    OutboundCallRequest,
    OutboundCallResult,
    ProviderCapability,
    ProviderError,
    ProviderInfo,
    ProviderStatus,
    TelephonyProvider,
)

REGION_BASE = {"in": "https://api.in.exotel.com", "mumbai": "https://api.in.exotel.com",
               "sg": "https://api.exotel.com", "singapore": "https://api.exotel.com"}

# Exotel expects outbound media in chunks that are multiples of 320 bytes (20 ms @ 8 kHz PCM16);
# Exotel's sample bridges send 20 ms-multiple chunks. We send 100 ms frames.
def chunk_bytes(sample_rate: int, ms: int = 100) -> int:
    n = int(sample_rate * 2 * ms / 1000)
    return n - (n % 320) if n >= 320 else 320


class ExotelProvider(TelephonyProvider):
    name = "exotel"

    def __init__(self, *, account_sid: str | None, api_key: str | None, api_token: str | None,
                 caller_id: str | None, region: str | None = "in", api_base_url: str | None = None):
        self.account_sid = account_sid
        self.api_key = api_key
        self.api_token = api_token
        self.caller_id = caller_id
        self.base = (api_base_url or REGION_BASE.get((region or "in").lower(), REGION_BASE["in"])).rstrip("/")

    @property
    def configured(self) -> bool:
        return all([self.account_sid, self.api_key, self.api_token, self.caller_id])

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            self.name, self.kind, ProviderStatus.READY if self.configured else ProviderStatus.NOT_CONFIGURED,
            [ProviderCapability.OUTBOUND_CALL, ProviderCapability.INBOUND_CALL,
             ProviderCapability.BIDIRECTIONAL_AUDIO, ProviderCapability.CLEAR_AUDIO, ProviderCapability.HANGUP,
             ProviderCapability.RECORDING],
            "Connect Voice AI (Calls/connect, StreamType=bidirectional)", ["kn-IN", "gu-IN", "hi-IN", "mr-IN", "en-IN"],
            notes="Request format verified against Exotel's public Agent-Stream repo/OpenAPI; live verification "
                  "pending credentials and AgentStream enablement on the account. Live transfer to a human is not "
                  "exposed by this API: transfers are queued as priority callbacks.",
        )

    def connect_form(self, req: OutboundCallRequest) -> list[tuple[str, str]]:
        form = [
            ("From", req.to_number),
            ("CallerId", self.caller_id or ""),
            ("StreamUrl", req.stream_url),
            ("StreamType", "bidirectional"),
            ("Record", "true" if req.record else "false"),
        ]
        if req.status_callback_url:
            form.append(("StatusCallback", req.status_callback_url))
            form.append(("StatusCallbackEvents[]", "answered"))
            form.append(("StatusCallbackEvents[]", "terminal"))
        if req.time_limit_s:
            form.append(("TimeLimit", str(req.time_limit_s)))
        if req.custom_field:
            form.append(("CustomField", req.custom_field))
        return form

    def form_data(self, req: OutboundCallRequest) -> dict[str, str | list[str]]:
        """httpx form encoding: repeated keys (StatusCallbackEvents[]) become lists."""
        out: dict[str, str | list[str]] = {}
        for k, v in self.connect_form(req):
            if k in out:
                prev = out[k]
                out[k] = [*prev, v] if isinstance(prev, list) else [prev, v]
            else:
                out[k] = v
        return out

    async def start_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult:
        if not self.configured:
            raise ProviderError(self.name, "Exotel credentials not configured")
        if len(req.stream_url) >= 600:
            raise ProviderError(self.name, "StreamUrl must be under 600 characters")
        url = f"{self.base}/v1/Accounts/{self.account_sid}/Calls/connect.json"
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(url, data=self.form_data(req), auth=(self.api_key or "", self.api_token or ""))
        except httpx.HTTPError as exc:
            raise ProviderError(self.name, f"network error: {exc}", retryable=True) from exc
        if r.status_code not in (200, 201):
            raise ProviderError(self.name, f"Calls/connect HTTP {r.status_code}: {r.text[:300]}",
                                retryable=r.status_code >= 500)
        try:
            body = r.json()
        except ValueError as exc:
            raise ProviderError(self.name, f"non-JSON response: {r.text[:200]}") from exc
        call = body.get("Call") or body
        sid = str(call.get("Sid") or "")
        if not sid:
            raise ProviderError(self.name, f"response missing Call.Sid: {body}")
        return OutboundCallResult(sid, str(call.get("Status") or "queued"), body)


# ------------------------------------------------------------------ media protocol codec
@dataclass(slots=True)
class ExotelInbound:
    event: str
    stream_sid: str | None = None
    call_sid: str | None = None
    from_number: str | None = None
    to_number: str | None = None
    custom_parameters: Any = None
    audio: bytes | None = None
    dtmf: str | None = None
    mark: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def parse_inbound(message: str | bytes) -> ExotelInbound | None:
    try:
        data = json.loads(message)
    except (json.JSONDecodeError, TypeError):
        return None
    ev = data.get("event")
    if not ev:
        return None
    sid = data.get("stream_sid") or data.get("streamSid")
    if ev == "start":
        st = data.get("start") or {}
        return ExotelInbound(
            "start", st.get("stream_sid") or st.get("streamSid") or sid, st.get("call_sid") or st.get("callSid"),
            st.get("from"), st.get("to"), st.get("custom_parameters") or st.get("customParameters"), raw=data,
        )
    if ev == "media":
        payload = (data.get("media") or {}).get("payload")
        return ExotelInbound("media", sid, audio=base64.b64decode(payload) if payload else b"", raw=data)
    if ev == "dtmf":
        return ExotelInbound("dtmf", sid, dtmf=(data.get("dtmf") or {}).get("digit"), raw=data)
    if ev == "mark":
        return ExotelInbound("mark", sid, mark=(data.get("mark") or {}).get("name"), raw=data)
    return ExotelInbound(ev, sid, raw=data)


def media_message(stream_sid: str, pcm16: bytes) -> str:
    return json.dumps({"event": "media", "stream_sid": stream_sid,
                       "media": {"payload": base64.b64encode(pcm16).decode("ascii")}})


def clear_message(stream_sid: str) -> str:
    return json.dumps({"event": "clear", "stream_sid": stream_sid})


def mark_message(stream_sid: str, name: str) -> str:
    return json.dumps({"event": "mark", "stream_sid": stream_sid, "mark": {"name": name}})
