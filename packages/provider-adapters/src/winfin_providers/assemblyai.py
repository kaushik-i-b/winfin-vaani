"""AssemblyAI Universal Streaming (v3) adapter — optional alternative STT.

Contract from the official ``assemblyai`` SDK (streaming/v3): wss://streaming.assemblyai.com/v3/ws
?sample_rate=&encoding=pcm_s16le&speech_model=&format_turns=true ; header ``Authorization: <api key>``;
binary PCM frames in; JSON events out: Begin, Turn{transcript,end_of_turn,language_code}, Termination,
SpeechStarted; client messages {"type":"ForceEndpoint"} and {"type":"Terminate"}.

Language coverage: AssemblyAI's streaming models do not list Kannada, Gujarati or Marathi; this adapter is
therefore marked compatible for en-IN (and hi-IN only via the multilingual model, unverified). The registry
refuses to route unsupported languages here rather than silently degrading.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlencode

import websockets

from winfin_contracts.providers import (
    ProviderCapability,
    ProviderError,
    ProviderInfo,
    ProviderStatus,
    SpeechToTextProvider,
    STTStream,
    TranscriptEvent,
    UnsupportedFeatureError,
)

SUPPORTED = ["en-IN"]


def build_url(sample_rate: int, speech_model: str) -> str:
    q = urlencode({"sample_rate": sample_rate, "encoding": "pcm_s16le", "speech_model": speech_model,
                   "format_turns": "true"})
    return f"wss://streaming.assemblyai.com/v3/ws?{q}"


def parse_message(msg: dict[str, Any]) -> TranscriptEvent | None:
    t = msg.get("type")
    if t == "Turn":
        return TranscriptEvent("final" if msg.get("end_of_turn") else "partial", msg.get("transcript", ""),
                               msg.get("language_code"), msg.get("language_confidence"), raw=msg)
    if t == "SpeechStarted":
        return TranscriptEvent("speech_started", raw=msg)
    if t == "Error":
        return TranscriptEvent("error", str(msg.get("error") or msg), raw=msg)
    return None


class AssemblyAISTTStream(STTStream):
    def __init__(self, ws: Any):
        self._ws = ws

    async def send_audio(self, pcm16: bytes) -> None:
        await self._ws.send(pcm16)

    async def flush(self) -> None:
        await self._ws.send(json.dumps({"type": "ForceEndpoint"}))

    async def events(self) -> AsyncIterator[TranscriptEvent]:  # type: ignore[override]
        async for raw in self._ws:
            if isinstance(raw, bytes):
                continue
            ev = parse_message(json.loads(raw))
            if ev:
                yield ev

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._ws.send(json.dumps({"type": "Terminate"}))
            await self._ws.close()


class AssemblyAISpeechProvider(SpeechToTextProvider):
    name = "assemblyai"

    def __init__(self, api_key: str | None, speech_model: str = "universal-streaming-english"):
        self.api_key = api_key
        self.speech_model = speech_model

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            self.name, self.kind, ProviderStatus.READY if self.api_key else ProviderStatus.NOT_CONFIGURED,
            [ProviderCapability.STREAMING_STT], self.speech_model, SUPPORTED,
            notes="Optional; English only in this integration. Kannada/Gujarati/Marathi not supported.",
        )

    async def open_stream(self, *, sample_rate: int, language: str | None) -> STTStream:
        if language and language not in SUPPORTED:
            raise UnsupportedFeatureError(self.name, f"language {language} not supported by AssemblyAI adapter")
        if not self.api_key:
            raise ProviderError(self.name, "ASSEMBLYAI_API_KEY not configured")
        try:
            ws = await websockets.connect(build_url(sample_rate, self.speech_model),
                                          additional_headers={"Authorization": self.api_key}, open_timeout=5)
        except Exception as exc:
            raise ProviderError(self.name, f"connect failed: {exc}", retryable=True) from exc
        return AssemblyAISTTStream(ws)
