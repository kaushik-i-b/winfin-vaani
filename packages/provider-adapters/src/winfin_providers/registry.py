"""Provider registry: builds adapters from configuration. Business logic asks the
registry for an interface (``stt()``, ``tts()``, ``llm()``...) and never imports SDKs."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from winfin_contracts.providers import (
    BaseProvider,
    ConversationModelProvider,
    ProviderError,
    ProviderStatus,
    SpeechToTextProvider,
    TelephonyProvider,
    TextToSpeechProvider,
    TranslationProvider,
    VoiceActivityProvider,
)

from .assemblyai import AssemblyAISpeechProvider
from .exotel import ExotelProvider
from .llm import GeminiProvider, OpenAIProvider
from .misc import (
    FUTURE_PROVIDERS,
    BrowserAudioProvider,
    LocalStorageProvider,
    LogNotificationProvider,
    RulesConversationModel,
    SimulationProvider,
)
from .sarvam import SarvamSpeechProvider, SarvamTranslationProvider, SarvamVoiceProvider
from .vad import EnergyVAD, SileroVAD


@dataclass(slots=True)
class ProviderConfig:
    stt_provider: str = "sarvam"
    tts_provider: str = "sarvam"
    llm_provider: str = "openai"
    telephony_provider: str = "exotel"
    vad_provider: str = "energy"
    sarvam_api_key: str | None = None
    sarvam_stt_model: str = "saaras:v4"
    sarvam_tts_model: str = "bulbul:v4-flash"
    assemblyai_api_key: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    openai_base_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    exotel_account_sid: str | None = None
    exotel_api_key: str | None = None
    exotel_api_token: str | None = None
    exotel_caller_id: str | None = None
    exotel_region: str | None = "in"
    exotel_api_base_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class ProviderRegistry:
    def __init__(self, cfg: ProviderConfig):
        self.cfg = cfg
        self._stt: dict[str, SpeechToTextProvider] = {
            "sarvam": SarvamSpeechProvider(cfg.sarvam_api_key, cfg.sarvam_stt_model),
            "assemblyai": AssemblyAISpeechProvider(cfg.assemblyai_api_key),
        }
        self._tts: dict[str, TextToSpeechProvider] = {"sarvam": SarvamVoiceProvider(cfg.sarvam_api_key, cfg.sarvam_tts_model)}
        self._llm: dict[str, ConversationModelProvider] = {
            "openai": OpenAIProvider(cfg.openai_api_key, cfg.openai_model or "", cfg.openai_base_url),
            "gemini": GeminiProvider(cfg.gemini_api_key, cfg.gemini_model or ""),
            "rules": RulesConversationModel(),
        }
        self._telephony: dict[str, TelephonyProvider] = {
            "exotel": ExotelProvider(account_sid=cfg.exotel_account_sid, api_key=cfg.exotel_api_key,
                                     api_token=cfg.exotel_api_token, caller_id=cfg.exotel_caller_id,
                                     region=cfg.exotel_region, api_base_url=cfg.exotel_api_base_url),
            "browser": BrowserAudioProvider(),
            "simulation": SimulationProvider(),
        }
        self._translation: dict[str, TranslationProvider] = {"sarvam": SarvamTranslationProvider(cfg.sarvam_api_key)}
        self.storage = LocalStorageProvider()
        self.notifications = LogNotificationProvider()
        self.future = [cls() for cls in FUTURE_PROVIDERS]

    # -- selection -------------------------------------------------------
    def stt(self, name: str | None = None) -> SpeechToTextProvider:
        return self._pick(self._stt, name or self.cfg.stt_provider, "stt")

    def tts(self, name: str | None = None) -> TextToSpeechProvider:
        return self._pick(self._tts, name or self.cfg.tts_provider, "tts")

    def llm(self, name: str | None = None) -> ConversationModelProvider:
        return self._pick(self._llm, name or self.cfg.llm_provider, "llm")

    def telephony(self, name: str | None = None) -> TelephonyProvider:
        return self._pick(self._telephony, name or self.cfg.telephony_provider, "telephony")

    def translation(self, name: str = "sarvam") -> TranslationProvider:
        return self._pick(self._translation, name, "translation")

    def vad(self) -> VoiceActivityProvider:
        if self.cfg.vad_provider == "silero":
            v = SileroVAD()
            if v.info().status == ProviderStatus.READY:
                return v
            raise ProviderError("silero", f"Silero VAD selected but unavailable: {v.info().notes}")
        return EnergyVAD()

    def _pick(self, table: dict[str, Any], name: str, kind: str) -> Any:
        future = {p.name: p for p in self.future if p.kind == kind}
        if name in future:
            return future[name]
        if name not in table:
            raise ProviderError(name, f"unknown {kind} provider '{name}'")
        return table[name]

    # -- status ----------------------------------------------------------
    def all_providers(self) -> list[BaseProvider]:
        out: list[BaseProvider] = []
        for t in (self._stt, self._tts, self._llm, self._telephony, self._translation):
            out.extend(t.values())
        out.extend([EnergyVAD(), SileroVAD(), self.storage, self.notifications])
        out.extend(self.future)
        return out

    def status(self) -> list[dict[str, Any]]:
        active = {("stt", self.cfg.stt_provider), ("tts", self.cfg.tts_provider), ("llm", self.cfg.llm_provider),
                  ("telephony", self.cfg.telephony_provider), ("vad", self.cfg.vad_provider)}
        rows = []
        for p in self.all_providers():
            i = p.info()
            rows.append({
                "name": i.name, "kind": i.kind, "status": str(i.status), "model": i.model,
                "capabilities": [str(c) for c in i.capabilities], "languages": i.languages, "notes": i.notes,
                "active": (i.kind, i.name) in active, "live_verified": i.live_verified,
            })
        return rows
