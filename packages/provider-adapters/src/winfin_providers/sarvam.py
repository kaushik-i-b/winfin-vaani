"""Sarvam AI adapters: streaming STT (Saaras), streaming TTS (Bulbul), translation (Mayura).

Wire contracts were taken from the official ``sarvamai`` Python SDK (v0.1.50,
Fern-generated from Sarvam's API definition) because docs.sarvam.ai was not
reachable from the build environment:

STT  wss://api.sarvam.ai/speech-to-text/ws  header ``Api-Subscription-Key``
     query: language-code, model (saaras:v4), mode, sample_rate (8000|16000),
            input_audio_codec (pcm_s16le), vad_signals, flush_signal, high_vad_sensitivity
     send : {"audio": {"data": <b64>, "sample_rate": <int>, "encoding": "audio/wav"}}
            {"type": "flush"}
     recv : {"type": "data", "data": {"transcript", "language_code", "language_probability", "metrics"}}
            {"type": "events", "data": {"signal_type": "START_SPEECH" | "END_SPEECH"}}
            {"type": "error", "data": {...}}
TTS  wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash&send_completion_event=true
     send : {"type": "config", "data": {language_code, speaker, pace, speech_sample_rate,
             output_audio_codec: "linear16", min_buffer_size, max_chunk_length}}
            {"type": "text", "data": {"text": ...}}  {"type": "flush"}
     recv : {"type": "audio", "data": {"audio": <b64>, "content_type"}}
            {"type": "event", "data": {"event_type": "final"}}
REST POST https://api.sarvam.ai/text-to-speech  -> {"audios": [<b64 wav>]}
     POST https://api.sarvam.ai/translate        -> {"translated_text"}
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import websockets

from winfin_contracts.providers import (
    AudioChunk,
    ProviderCapability,
    ProviderError,
    ProviderInfo,
    ProviderStatus,
    SpeechToTextProvider,
    STTStream,
    TextToSpeechProvider,
    TranscriptEvent,
    TranslationProvider,
    VoiceProfile,
)

SARVAM_WS = "wss://api.sarvam.ai"
SARVAM_HTTP = "https://api.sarvam.ai"
LANGS = ["kn-IN", "gu-IN", "hi-IN", "mr-IN", "en-IN"]

# Curated subset of bulbul:v4-flash persona voices (names verified against the SDK's speaker enum).
BULBUL_V4_FLASH_VOICES: list[VoiceProfile] = [
    VoiceProfile("chaitra_kn_conversation", "Chaitra (Kannada, conversational)", ["kn-IN"], "female", "sarvam", "bulbul:v4-flash", "conversation"),
    VoiceProfile("chetan_kn_conversation", "Chetan (Kannada, conversational)", ["kn-IN"], "male", "sarvam", "bulbul:v4-flash", "conversation"),
    VoiceProfile("pooja_gu_customer", "Pooja (Gujarati, customer service)", ["gu-IN"], "female", "sarvam", "bulbul:v4-flash", "customer"),
    VoiceProfile("bhavik_gu_conversation", "Bhavik (Gujarati, conversational)", ["gu-IN"], "male", "sarvam", "bulbul:v4-flash", "conversation"),
    VoiceProfile("ishita_hi_banking", "Ishita (Hindi, banking)", ["hi-IN"], "female", "sarvam", "bulbul:v4-flash", "banking"),
    VoiceProfile("ritu_hi_sales", "Ritu (Hindi, sales)", ["hi-IN"], "female", "sarvam", "bulbul:v4-flash", "sales"),
    VoiceProfile("aditya_hi_sales", "Aditya (Hindi, sales)", ["hi-IN"], "male", "sarvam", "bulbul:v4-flash", "sales"),
    VoiceProfile("ishita_mr_conversational", "Ishita (Marathi, conversational)", ["mr-IN"], "female", "sarvam", "bulbul:v4-flash", "conversation"),
    VoiceProfile("nilesh_mr_conversation", "Nilesh (Marathi, conversational)", ["mr-IN"], "male", "sarvam", "bulbul:v4-flash", "conversation"),
    VoiceProfile("simran_en_customer", "Simran (English, customer service)", ["en-IN"], "female", "sarvam", "bulbul:v4-flash", "customer"),
    VoiceProfile("simran_enhi_banking_expressive", "Simran (Hinglish, banking)", ["en-IN", "hi-IN"], "female", "sarvam", "bulbul:v4-flash", "banking"),
    VoiceProfile("shubh_enhi_banking", "Shubh (Hinglish, banking)", ["en-IN", "hi-IN"], "male", "sarvam", "bulbul:v4-flash", "banking"),
]
BULBUL_V3_VOICES: list[VoiceProfile] = [
    VoiceProfile(v, v.title(), LANGS, None, "sarvam", "bulbul:v3")
    for v in ("shubh", "priya", "neha", "ritu", "rahul", "kavya", "aditya", "shreya")
]
DEFAULT_VOICE_BY_LANG = {
    "kn-IN": "chaitra_kn_conversation",
    "gu-IN": "pooja_gu_customer",
    "hi-IN": "ishita_hi_banking",
    "mr-IN": "ishita_mr_conversational",
    "en-IN": "simran_en_customer",
}


def _headers(api_key: str) -> dict[str, str]:
    return {"Api-Subscription-Key": api_key}


def build_stt_url(*, language: str | None, model: str, sample_rate: int, mode: str = "codemix",
                  vad_signals: bool = True, high_vad_sensitivity: bool = True) -> str:
    from urllib.parse import urlencode

    params = {
        "language-code": language or "unknown",
        "model": model,
        "mode": mode,
        "sample_rate": str(sample_rate),
        "input_audio_codec": "pcm_s16le",
        "vad_signals": "true" if vad_signals else "false",
        "flush_signal": "true",
        "high_vad_sensitivity": "true" if high_vad_sensitivity else "false",
    }
    return f"{SARVAM_WS}/speech-to-text/ws?{urlencode(params)}"


def stt_audio_message(pcm16: bytes, sample_rate: int) -> dict[str, Any]:
    return {"audio": {"data": base64.b64encode(pcm16).decode("ascii"), "sample_rate": sample_rate,
                      "encoding": "audio/wav"}}


def parse_stt_message(msg: dict[str, Any]) -> TranscriptEvent | None:
    mtype = msg.get("type")
    data = msg.get("data") or {}
    if mtype == "data":
        metrics = data.get("metrics") or {}
        return TranscriptEvent(
            kind="final",
            text=data.get("transcript", ""),
            language=data.get("language_code"),
            language_probability=data.get("language_probability"),
            latency_ms=(metrics.get("processing_latency") or 0) * 1000 if metrics.get("processing_latency") is not None else None,
            audio_duration_s=metrics.get("audio_duration"),
            raw=msg,
        )
    if mtype == "events":
        sig = data.get("signal_type")
        if sig == "START_SPEECH":
            return TranscriptEvent(kind="speech_started", raw=msg)
        if sig == "END_SPEECH":
            return TranscriptEvent(kind="speech_ended", raw=msg)
        return None
    if mtype == "error":
        return TranscriptEvent(kind="error", text=str(data.get("message") or data), raw=msg)
    return None


class SarvamSTTStream(STTStream):
    def __init__(self, ws: Any, sample_rate: int):
        self._ws = ws
        self._sr = sample_rate
        self._closed = False

    async def send_audio(self, pcm16: bytes) -> None:
        if self._closed:
            return
        await self._ws.send(json.dumps(stt_audio_message(pcm16, self._sr)))

    async def flush(self) -> None:
        if not self._closed:
            await self._ws.send(json.dumps({"type": "flush"}))

    async def events(self) -> AsyncIterator[TranscriptEvent]:  # type: ignore[override]
        try:
            async for raw in self._ws:
                if isinstance(raw, bytes):
                    continue
                ev = parse_stt_message(json.loads(raw))
                if ev:
                    yield ev
        except websockets.ConnectionClosed as exc:
            if not self._closed:
                yield TranscriptEvent(kind="error", text=f"connection closed: {exc.code}")

    async def close(self) -> None:
        self._closed = True
        with contextlib.suppress(Exception):
            await self._ws.close()


class SarvamSpeechProvider(SpeechToTextProvider):
    name = "sarvam"

    def __init__(self, api_key: str | None, model: str = "saaras:v4", mode: str = "codemix"):
        self.api_key = api_key
        self.model = model
        self.mode = mode

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            self.name, self.kind,
            ProviderStatus.READY if self.api_key else ProviderStatus.NOT_CONFIGURED,
            [ProviderCapability.STREAMING_STT, ProviderCapability.BATCH_STT, ProviderCapability.LANGUAGE_ID,
             ProviderCapability.CODE_MIX],
            self.model, LANGS,
            notes="Contract verified against sarvamai SDK 0.1.50; live verification pending credentials.",
        )

    async def open_stream(self, *, sample_rate: int, language: str | None) -> STTStream:
        if not self.api_key:
            raise ProviderError(self.name, "SARVAM_API_KEY not configured")
        if sample_rate not in (8000, 16000):
            raise ProviderError(self.name, f"unsupported streaming sample rate {sample_rate}")
        url = build_stt_url(language=language, model=self.model, sample_rate=sample_rate, mode=self.mode)
        try:
            ws = await websockets.connect(url, additional_headers=_headers(self.api_key), open_timeout=5,
                                          max_size=2**22)
        except Exception as exc:
            raise ProviderError(self.name, f"STT connect failed: {exc}", retryable=True) from exc
        return SarvamSTTStream(ws, sample_rate)

    async def transcribe(self, wav_bytes: bytes, *, language: str | None) -> TranscriptEvent:
        if not self.api_key:
            raise ProviderError(self.name, "SARVAM_API_KEY not configured")
        started = time.perf_counter()
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                f"{SARVAM_HTTP}/speech-to-text", headers=_headers(self.api_key),
                data={"model": self.model, "mode": self.mode, "language_code": language or "unknown"},
                files={"file": ("audio.wav", wav_bytes, "audio/wav")},
            )
        if r.status_code >= 400:
            raise ProviderError(self.name, f"HTTP {r.status_code}: {r.text[:300]}", retryable=r.status_code >= 500)
        d = r.json()
        return TranscriptEvent("final", d.get("transcript", ""), d.get("language_code"), d.get("language_probability"),
                               (time.perf_counter() - started) * 1000, raw=d)


def tts_config_message(*, language: str, voice_id: str, sample_rate: int, pace: float, model: str) -> dict[str, Any]:
    return {
        "type": "config",
        "data": {
            "language_code": language,
            "speaker": voice_id,
            "pace": pace,
            "speech_sample_rate": sample_rate,
            "output_audio_codec": "linear16",
            "enable_preprocessing": True,
            "min_buffer_size": 30,
            "max_chunk_length": 150,
            "model": model,
        },
    }


def strip_wav_header(data: bytes) -> bytes:
    if len(data) > 44 and data[:4] == b"RIFF":
        # find "data" chunk
        idx = data.find(b"data")
        if idx != -1 and idx + 8 <= len(data):
            return data[idx + 8:]
        return data[44:]
    return data


class SarvamVoiceProvider(TextToSpeechProvider):
    name = "sarvam"

    def __init__(self, api_key: str | None, model: str = "bulbul:v4-flash"):
        self.api_key = api_key
        self.model = model

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            self.name, self.kind,
            ProviderStatus.READY if self.api_key else ProviderStatus.NOT_CONFIGURED,
            [ProviderCapability.STREAMING_TTS, ProviderCapability.BATCH_TTS], self.model, LANGS,
            notes="Contract verified against sarvamai SDK 0.1.50; live verification pending credentials.",
        )

    def voices(self) -> list[VoiceProfile]:
        return BULBUL_V4_FLASH_VOICES if self.model.startswith("bulbul:v4") else BULBUL_V3_VOICES

    def default_voice(self, language: str) -> str:
        if self.model.startswith("bulbul:v4"):
            return DEFAULT_VOICE_BY_LANG.get(language, "simran_en_customer")
        return "priya"

    async def synthesize_stream(  # type: ignore[override]
        self, text: str, *, language: str, voice_id: str, sample_rate: int, pace: float = 1.0
    ) -> AsyncIterator[AudioChunk]:
        if not self.api_key:
            raise ProviderError(self.name, "SARVAM_API_KEY not configured")
        if sample_rate not in (8000, 16000, 22050, 24000):
            raise ProviderError(self.name, f"unsupported streaming sample rate {sample_rate}")
        url = f"{SARVAM_WS}/text-to-speech/ws?model={self.model}&send_completion_event=true"
        try:
            ws = await websockets.connect(url, additional_headers=_headers(self.api_key), open_timeout=5,
                                          max_size=2**23)
        except Exception as exc:
            raise ProviderError(self.name, f"TTS connect failed: {exc}", retryable=True) from exc
        try:
            await ws.send(json.dumps(tts_config_message(language=language, voice_id=voice_id,
                                                        sample_rate=sample_rate, pace=pace, model=self.model)))
            await ws.send(json.dumps({"type": "text", "data": {"text": text}}))
            await ws.send(json.dumps({"type": "flush"}))
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=10)
                if isinstance(raw, bytes):
                    yield AudioChunk(raw, sample_rate)
                    continue
                msg = json.loads(raw)
                if msg.get("type") == "audio":
                    yield AudioChunk(strip_wav_header(base64.b64decode(msg["data"]["audio"])), sample_rate)
                elif msg.get("type") == "event" and (msg.get("data") or {}).get("event_type") == "final":
                    yield AudioChunk(b"", sample_rate, is_final=True)
                    return
                elif msg.get("type") == "error":
                    raise ProviderError(self.name, f"TTS error: {(msg.get('data') or {}).get('message')}")
        except TimeoutError as exc:
            raise ProviderError(self.name, "TTS stream timed out", retryable=True) from exc
        finally:
            with contextlib.suppress(Exception):
                await ws.close()

    async def synthesize_rest(self, text: str, *, language: str, voice_id: str, sample_rate: int,
                              pace: float = 1.0) -> bytes:
        """Non-streaming synthesis (Voice Playground). Returns raw PCM16 mono."""
        if not self.api_key:
            raise ProviderError(self.name, "SARVAM_API_KEY not configured")
        async with httpx.AsyncClient(timeout=30) as client:
            r = await client.post(
                f"{SARVAM_HTTP}/text-to-speech", headers=_headers(self.api_key),
                json={"text": text, "language_code": language, "speaker": voice_id, "pace": pace,
                      "speech_sample_rate": sample_rate, "model": self.model, "output_audio_codec": "wav",
                      "enable_preprocessing": True},
            )
        if r.status_code >= 400:
            raise ProviderError(self.name, f"HTTP {r.status_code}: {r.text[:300]}", retryable=r.status_code >= 500)
        audios = r.json().get("audios") or []
        return b"".join(strip_wav_header(base64.b64decode(a)) for a in audios)


class SarvamTranslationProvider(TranslationProvider):
    name = "sarvam"

    def __init__(self, api_key: str | None, model: str = "mayura:v1"):
        self.api_key = api_key
        self.model = model

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind,
                            ProviderStatus.READY if self.api_key else ProviderStatus.NOT_CONFIGURED,
                            [], self.model, LANGS)

    async def translate(self, text: str, *, source: str, target: str) -> str:
        if not self.api_key:
            raise ProviderError(self.name, "SARVAM_API_KEY not configured")
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                f"{SARVAM_HTTP}/translate", headers=_headers(self.api_key),
                json={"input": text, "source_language_code": source, "target_language_code": target,
                      "model": self.model, "mode": "modern-colloquial"},
            )
        if r.status_code >= 400:
            raise ProviderError(self.name, f"HTTP {r.status_code}: {r.text[:300]}")
        return r.json().get("translated_text", "")
