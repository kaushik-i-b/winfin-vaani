"""Provider-neutral interfaces.

Business logic depends ONLY on these abstractions. Commercial SDKs (Sarvam, OpenAI,
Gemini, Exotel, AssemblyAI) live behind adapters in ``winfin_providers``. Future
Winfin-native or self-hosted models implement the same interfaces.
"""

from __future__ import annotations

import abc
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ProviderCapability(StrEnum):
    STREAMING_STT = "streaming_stt"
    BATCH_STT = "batch_stt"
    LANGUAGE_ID = "language_id"
    CODE_MIX = "code_mix"
    STREAMING_TTS = "streaming_tts"
    BATCH_TTS = "batch_tts"
    TOOL_CALLING = "tool_calling"
    STREAMING_LLM = "streaming_llm"
    OUTBOUND_CALL = "outbound_call"
    INBOUND_CALL = "inbound_call"
    BIDIRECTIONAL_AUDIO = "bidirectional_audio"
    CLEAR_AUDIO = "clear_audio"
    CALL_TRANSFER = "call_transfer"
    RECORDING = "recording"
    HANGUP = "hangup"


class ProviderStatus(StrEnum):
    READY = "ready"  # implemented and credentials present
    NOT_CONFIGURED = "not_configured"  # implemented, credentials missing
    UNIMPLEMENTED = "unimplemented"  # interface reserved for a future provider
    SIMULATED = "simulated"  # deterministic simulation provider (no real I/O)


class ProviderError(Exception):
    def __init__(self, provider: str, message: str, *, retryable: bool = False, code: str | None = None):
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.retryable = retryable
        self.code = code


class UnsupportedFeatureError(ProviderError):
    pass


class ProviderNotImplementedError(ProviderError):
    pass


@dataclass(slots=True)
class ProviderInfo:
    name: str
    kind: str
    status: ProviderStatus
    capabilities: list[ProviderCapability] = field(default_factory=list)
    model: str | None = None
    languages: list[str] = field(default_factory=list)
    notes: str | None = None
    live_verified: bool = False


class BaseProvider(abc.ABC):
    name: str = "base"
    kind: str = "base"

    @abc.abstractmethod
    def info(self) -> ProviderInfo: ...

    def supports(self, cap: ProviderCapability) -> bool:
        return cap in self.info().capabilities


# --------------------------------------------------------------------------- STT
@dataclass(slots=True)
class TranscriptEvent:
    kind: str  # "partial" | "final" | "speech_started" | "speech_ended" | "error"
    text: str = ""
    language: str | None = None
    language_probability: float | None = None
    latency_ms: float | None = None
    audio_duration_s: float | None = None
    raw: dict[str, Any] | None = None


class STTStream(abc.ABC):
    @abc.abstractmethod
    async def send_audio(self, pcm16: bytes) -> None: ...

    @abc.abstractmethod
    async def flush(self) -> None: ...

    @abc.abstractmethod
    def events(self) -> AsyncIterator[TranscriptEvent]: ...

    @abc.abstractmethod
    async def close(self) -> None: ...


class SpeechToTextProvider(BaseProvider):
    kind = "stt"

    @abc.abstractmethod
    async def open_stream(self, *, sample_rate: int, language: str | None) -> STTStream: ...

    async def transcribe(self, wav_bytes: bytes, *, language: str | None) -> TranscriptEvent:
        raise UnsupportedFeatureError(self.name, "batch transcription not supported")


# --------------------------------------------------------------------------- TTS
@dataclass(slots=True)
class AudioChunk:
    pcm16: bytes
    sample_rate: int
    is_final: bool = False


@dataclass(slots=True)
class VoiceProfile:
    voice_id: str
    display_name: str
    languages: list[str]
    gender: str | None = None
    provider: str = ""
    model: str | None = None
    style: str | None = None


class TextToSpeechProvider(BaseProvider):
    kind = "tts"

    @abc.abstractmethod
    def voices(self) -> list[VoiceProfile]: ...

    @abc.abstractmethod
    def synthesize_stream(
        self, text: str, *, language: str, voice_id: str, sample_rate: int, pace: float = 1.0
    ) -> AsyncIterator[AudioChunk]: ...


# --------------------------------------------------------------------------- LLM
@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class ChatMessage:
    role: str  # system | user | assistant | tool
    content: str
    tool_call_id: str | None = None
    tool_calls: list[ToolCall] | None = None
    name: str | None = None


@dataclass(slots=True)
class LLMDelta:
    text: str = ""
    tool_calls: list[ToolCall] | None = None
    finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class ConversationModelProvider(BaseProvider):
    kind = "llm"

    @abc.abstractmethod
    def stream(
        self,
        messages: list[ChatMessage],
        *,
        tools: list[ToolSpec] | None = None,
        temperature: float = 0.4,
        max_tokens: int = 220,
    ) -> AsyncIterator[LLMDelta]: ...


# --------------------------------------------------------------------------- Telephony
@dataclass(slots=True)
class OutboundCallRequest:
    call_id: str
    to_number: str
    stream_url: str
    status_callback_url: str | None
    record: bool = False
    time_limit_s: int | None = None
    custom_field: str | None = None


@dataclass(slots=True)
class OutboundCallResult:
    provider_call_id: str
    status: str
    raw: dict[str, Any] = field(default_factory=dict)


class TelephonyProvider(BaseProvider):
    kind = "telephony"

    @abc.abstractmethod
    async def start_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult: ...

    async def hangup(self, provider_call_id: str) -> None:
        raise UnsupportedFeatureError(self.name, "hangup via API not supported; close the media socket")

    async def transfer(self, provider_call_id: str, to_number: str) -> None:
        raise UnsupportedFeatureError(self.name, "live transfer not supported by this integration")


# --------------------------------------------------------------------------- VAD
@dataclass(slots=True)
class VADResult:
    is_speech: bool
    probability: float
    rms: float


class VoiceActivityProvider(BaseProvider):
    kind = "vad"

    @abc.abstractmethod
    def process(self, pcm16: bytes, sample_rate: int) -> VADResult: ...

    def reset(self) -> None:  # noqa: B027 - optional hook
        pass


# --------------------------------------------------------------------------- misc
class TranslationProvider(BaseProvider):
    kind = "translation"

    @abc.abstractmethod
    async def translate(self, text: str, *, source: str, target: str) -> str: ...


class EmbeddingProvider(BaseProvider):
    kind = "embedding"

    @abc.abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


class StorageProvider(BaseProvider):
    kind = "storage"

    @abc.abstractmethod
    async def put(self, key: str, data: bytes, content_type: str) -> str: ...

    @abc.abstractmethod
    async def get(self, key: str) -> bytes: ...


class NotificationProvider(BaseProvider):
    kind = "notification"

    @abc.abstractmethod
    async def notify(self, channel: str, subject: str, body: str) -> None: ...


EventSink = Callable[..., Awaitable[None]]
