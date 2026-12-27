"""Browser and simulation telephony providers, local storage, log notifications, and
reserved interfaces for future self-hosted / Winfin-native providers (unimplemented)."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path

from winfin_contracts.providers import (
    AudioChunk,
    ConversationModelProvider,
    LLMDelta,
    NotificationProvider,
    OutboundCallRequest,
    OutboundCallResult,
    ProviderCapability,
    ProviderInfo,
    ProviderNotImplementedError,
    ProviderStatus,
    SpeechToTextProvider,
    StorageProvider,
    STTStream,
    TelephonyProvider,
    TextToSpeechProvider,
    UnsupportedFeatureError,
    VoiceProfile,
)

log = logging.getLogger("winfin.providers")


class BrowserAudioProvider(TelephonyProvider):
    """Mode B transport: the browser microphone/speaker over WebSocket. No PSTN."""

    name = "browser"

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY,
                            [ProviderCapability.BIDIRECTIONAL_AUDIO, ProviderCapability.CLEAR_AUDIO,
                             ProviderCapability.HANGUP], "web-audio-pcm16",
                            notes="Browser microphone streamed as 16 kHz PCM16; playback via Web Audio API.")

    async def start_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult:
        raise UnsupportedFeatureError(self.name, "browser mode does not dial telephone numbers")


class SimulationProvider(TelephonyProvider):
    """Mode A: deterministic scripted calls. Never touches the network."""

    name = "simulation"

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.SIMULATED,
                            [ProviderCapability.OUTBOUND_CALL, ProviderCapability.CLEAR_AUDIO,
                             ProviderCapability.HANGUP, ProviderCapability.CALL_TRANSFER],
                            "scripted-scenarios-v1", notes="SIMULATION — synthetic customers, no real calls.",
                            live_verified=True)

    async def start_outbound_call(self, req: OutboundCallRequest) -> OutboundCallResult:
        return OutboundCallResult(f"SIM-{req.call_id[:8]}", "simulated", {"simulated": True})

    async def hangup(self, provider_call_id: str) -> None:
        return None

    async def transfer(self, provider_call_id: str, to_number: str) -> None:
        return None


class RulesConversationModel(ConversationModelProvider):
    """Deterministic planner + approved templates (no LLM). Used in simulation, or when
    LLM_PROVIDER=rules. The engine phrases responses itself; this provider only reports info."""

    name = "rules"

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "winfin-rules-v1",
                            notes="Deterministic state machine + approved multilingual templates.",
                            live_verified=True)

    async def stream(self, messages, *, tools=None, temperature=0.4, max_tokens=220) -> AsyncIterator[LLMDelta]:  # type: ignore[override]
        raise UnsupportedFeatureError(self.name, "rules model does not generate free text")
        yield LLMDelta()  # pragma: no cover


class LocalStorageProvider(StorageProvider):
    name = "local"

    def __init__(self, root: str | None = None):
        self.root = Path(root or os.environ.get("STORAGE_ROOT", "./var/storage"))

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "filesystem", live_verified=True)

    async def put(self, key: str, data: bytes, content_type: str) -> str:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("invalid storage key")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    async def get(self, key: str) -> bytes:
        path = (self.root / key).resolve()
        if self.root.resolve() not in path.parents:
            raise ValueError("invalid storage key")
        return path.read_bytes()


class LogNotificationProvider(NotificationProvider):
    name = "log"

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "structured-log", live_verified=True)

    async def notify(self, channel: str, subject: str, body: str) -> None:
        log.info("notification", extra={"channel": channel, "subject": subject, "body": body[:500]})


# --------------------------------------------------------------- future / unimplemented
class _Unimplemented:
    name = "unimplemented"
    kind = "unknown"
    description = ""

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.UNIMPLEMENTED, [], None,
                            notes=f"UNIMPLEMENTED — reserved interface. {self.description}")

    def _raise(self):  # noqa: ANN202
        raise ProviderNotImplementedError(self.name, "provider reserved for the self-hosting roadmap; not implemented")


class IndicConformerProvider(_Unimplemented, SpeechToTextProvider):
    name, kind = "indic_conformer", "stt"
    description = "AI4Bharat IndicConformer (self-hosted streaming ASR). See docs/SELF_HOSTED_VOICE_ROADMAP.md."

    async def open_stream(self, *, sample_rate: int, language: str | None) -> STTStream:
        self._raise()
        raise AssertionError


class WhisperProvider(_Unimplemented, SpeechToTextProvider):
    name, kind = "whisper", "stt"
    description = "Self-hosted Whisper / faster-whisper."

    async def open_stream(self, *, sample_rate: int, language: str | None) -> STTStream:
        self._raise()
        raise AssertionError


class IndicParlerTTSProvider(_Unimplemented, TextToSpeechProvider):
    name, kind = "indic_parler_tts", "tts"
    description = "AI4Bharat Indic Parler-TTS (self-hosted)."

    def voices(self) -> list[VoiceProfile]:
        return []

    async def synthesize_stream(self, text, *, language, voice_id, sample_rate, pace=1.0) -> AsyncIterator[AudioChunk]:  # type: ignore[override]
        self._raise()
        yield AudioChunk(b"", sample_rate)  # pragma: no cover


class QwenProvider(_Unimplemented, ConversationModelProvider):
    name, kind = "qwen", "llm"
    description = "Qwen family served on own GPUs."

    async def stream(self, messages, *, tools=None, temperature=0.4, max_tokens=220) -> AsyncIterator[LLMDelta]:  # type: ignore[override]
        self._raise()
        yield LLMDelta()  # pragma: no cover


class VLLMProvider(_Unimplemented, ConversationModelProvider):
    name, kind = "vllm", "llm"
    description = "Any open-weights model behind a vLLM OpenAI-compatible server. Note: an OpenAI-compatible vLLM " \
                  "endpoint can already be used today through OpenAIProvider with OPENAI_BASE_URL."

    async def stream(self, messages, *, tools=None, temperature=0.4, max_tokens=220) -> AsyncIterator[LLMDelta]:  # type: ignore[override]
        self._raise()
        yield LLMDelta()  # pragma: no cover


class WinfinNativeVoiceProvider(_Unimplemented, TextToSpeechProvider):
    name, kind = "winfin_native", "tts"
    description = "Winfin's own multilingual voice models (future)."

    def voices(self) -> list[VoiceProfile]:
        return []

    async def synthesize_stream(self, text, *, language, voice_id, sample_rate, pace=1.0) -> AsyncIterator[AudioChunk]:  # type: ignore[override]
        self._raise()
        yield AudioChunk(b"", sample_rate)  # pragma: no cover


FUTURE_PROVIDERS = [IndicConformerProvider, WhisperProvider, IndicParlerTTSProvider, QwenProvider, VLLMProvider,
                    WinfinNativeVoiceProvider]
