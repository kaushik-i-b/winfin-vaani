"""Full-duplex real-time voice pipeline (transport-agnostic).

  transport audio in --> bounded queue --> local VAD (barge-in, end-of-turn)
                                       \\-> streaming STT --> final transcript --> engine.respond()
  engine replies (sentences) --> streaming TTS --> paced playback --> transport audio out

Design points
- Only audio work runs here. Audit persistence, DB writes and reports happen elsewhere
  (events go to an in-memory publisher that batches writes asynchronously).
- Barge-in: when the customer speaks over the AI for >= barge_in_min_speech_ms, the
  response task is cancelled, the transport's queued audio is cleared (Exotel "clear",
  browser "clear"), and the cancellation time is measured.
- Playback is paced at most ``max_lead_ms`` ahead of real time so a clear is effective
  and "AI speaking" state is accurate.
- Bounded input queue with drop-oldest backpressure; per-session isolation.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from winfin_contracts.events import AuditEventType
from winfin_contracts.providers import (
    ProviderError,
    SpeechToTextProvider,
    STTStream,
    TextToSpeechProvider,
    VoiceActivityProvider,
)

from .audio import duration_ms, resample_pcm16, rms_level

log = logging.getLogger("winfin.voice")

Emit = Callable[..., Awaitable[None]]
Publish = Callable[[str, dict[str, Any]], Awaitable[None]]


class AudioTransport(Protocol):
    input_rate: int
    output_rate: int
    name: str

    async def send_audio(self, pcm16: bytes) -> None: ...

    async def clear(self) -> None: ...

    async def close(self, reason: str) -> None: ...


@dataclass(slots=True)
class PipelineConfig:
    stt_rate: int = 16000
    tts_rate: int = 16000
    frame_ms: int = 20
    speech_start_ms: int = 60
    end_of_turn_silence_ms: int = 300
    barge_in_min_speech_ms: int = 120
    barge_in_grace_ms: int = 250
    barge_in_energy_boost: float = 1.6
    silence_timeout_s: float = 9.0
    max_lead_ms: int = 400
    input_queue_frames: int = 250
    tts_retry: int = 1
    voice_id: str = ""
    pace: float = 1.0


@dataclass(slots=True)
class TurnMetric:
    turn: int
    stt_ms: float | None = None
    llm_first_token_ms: float | None = None
    tts_first_audio_ms: float | None = None
    e2e_ms: float | None = None
    interrupted: bool = False
    cancel_ms: float | None = None
    language: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in self.__slots__}  # type: ignore[attr-defined]


@dataclass(slots=True)
class Usage:
    stt_audio_s: float = 0.0
    tts_characters: int = 0
    tts_audio_s: float = 0.0
    customer_speech_s: float = 0.0
    ai_speech_s: float = 0.0
    interruptions: int = 0
    dropped_frames: int = 0
    provider_errors: int = 0


@dataclass
class VoicePipeline:
    transport: AudioTransport
    stt: SpeechToTextProvider
    tts: TextToSpeechProvider
    vad: VoiceActivityProvider
    engine: Any  # winfin_conversation.ConversationEngine (kept untyped to avoid a hard dependency)
    emit: Emit
    publish: Publish
    config: PipelineConfig = field(default_factory=PipelineConfig)
    translator: Callable[[str, str], Awaitable[str | None]] | None = None

    def __post_init__(self) -> None:
        self._queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=self.config.input_queue_frames)
        self._stt_stream: STTStream | None = None
        self._tasks: list[asyncio.Task[Any]] = []
        self._response_task: asyncio.Task[Any] | None = None
        self._speech_ms = 0
        self._silence_ms = 0
        self._in_speech = False
        self._speech_started_at: float | None = None
        self._turn_end_at: float | None = None
        self._playback_until = 0.0
        self._playback_started_at = 0.0
        self._last_activity = time.monotonic()
        self._closed = False
        self.muted = False
        self.paused = False
        self.turn_metrics: list[TurnMetric] = []
        self.usage = Usage()
        self._turn_no = 0
        self._current_ai_utterance: str | None = None
        self._pending_text: list[str] = []
        self._stt_errors = 0
        self._level_tick = 0.0
        self._ai_level = 0.0
        self._protected = False  # AI disclosure in progress: not interruptible

    # ------------------------------------------------------------------ lifecycle
    @property
    def ai_speaking(self) -> bool:
        return time.monotonic() < self._playback_until

    async def start(self) -> None:
        await self._open_stt()
        self._tasks = [
            asyncio.create_task(self._input_loop(), name="vp-input"),
            asyncio.create_task(self._watchdog(), name="vp-watchdog"),
        ]
        await self.emit(AuditEventType.AUDIO_STREAM_CONNECTED, component="voice-pipeline", provider=self.transport.name,
                        data={"input_rate": self.transport.input_rate, "output_rate": self.transport.output_rate,
                              "stt_rate": self.config.stt_rate})
        replies = await self.engine.opening()
        self._response_task = asyncio.create_task(self._speak_all(replies, t_ref=None, disclosure=True))

    async def _open_stt(self) -> None:
        lang = None if getattr(self.engine.state, "language", None) is None else self.engine.state.language
        try:
            self._stt_stream = await self.stt.open_stream(sample_rate=self.config.stt_rate, language=None)
            self._tasks.append(asyncio.create_task(self._stt_loop(self._stt_stream), name="vp-stt"))
            await self.publish("provider", {"stt": self.stt.info().name, "status": "connected", "hint_language": lang})
        except ProviderError as exc:
            self.usage.provider_errors += 1
            await self.emit(AuditEventType.PROVIDER_ERROR, component="stt", provider=self.stt.info().name,
                            status="error", error_details=str(exc))
            raise

    async def stop(self, reason: str = "completed") -> None:
        if self._closed:
            return
        self._closed = True
        if self._response_task:
            self._response_task.cancel()
        for t in self._tasks:
            t.cancel()
        if self._stt_stream:
            await self._stt_stream.close()
        with contextlib.suppress(Exception):
            await self.transport.close(reason)

    # ------------------------------------------------------------------ input path
    def push_audio(self, pcm16: bytes) -> None:
        """Called by the transport for every inbound chunk (non-blocking)."""
        if self._closed:
            return
        if self._queue.full():
            with contextlib.suppress(asyncio.QueueEmpty):
                self._queue.get_nowait()
            self.usage.dropped_frames += 1
        self._queue.put_nowait(pcm16)

    async def _input_loop(self) -> None:
        cfg = self.config
        frame_bytes_in = int(self.transport.input_rate * cfg.frame_ms / 1000) * 2
        buf = b""
        while not self._closed:
            chunk = await self._queue.get()
            buf += chunk
            while len(buf) >= frame_bytes_in:
                frame, buf = buf[:frame_bytes_in], buf[frame_bytes_in:]
                stt_frame = resample_pcm16(frame, self.transport.input_rate, cfg.stt_rate)
                await self._on_frame(stt_frame)

    async def _on_frame(self, frame: bytes) -> None:
        cfg = self.config
        if self._stt_stream:
            try:
                await self._stt_stream.send_audio(frame)
                self.usage.stt_audio_s += cfg.frame_ms / 1000
            except Exception as exc:  # STT socket died: reconnect once per incident
                await self._stt_failure(exc)
        res = self.vad.process(frame, cfg.stt_rate)
        is_speech = res.is_speech
        if is_speech and self.ai_speaking and self.transport.name != "browser":
            # far-end echo guard on telephony: during playback require more energy
            is_speech = res.rms > getattr(self.vad, "noise", 0.003) * 2.8 * cfg.barge_in_energy_boost
        now = time.monotonic()
        if now - self._level_tick > 0.1:
            self._level_tick = now
            await self.publish("level", {"customer": round(res.rms, 4), "ai": round(self._ai_level if self.ai_speaking else 0, 4)})
        if is_speech:
            self._speech_ms += cfg.frame_ms
            self._silence_ms = 0
            if not self._in_speech and self._speech_ms >= cfg.speech_start_ms:
                self._in_speech = True
                self._speech_started_at = now - self._speech_ms / 1000
                self._last_activity = now
                await self.emit(AuditEventType.CUSTOMER_SPEECH_STARTED, component="vad",
                                provider=self.vad.info().name, data={"rms": round(res.rms, 4)})
                await self.publish("speaking", {"customer": True, "ai": self.ai_speaking})
            if (self._in_speech and self.ai_speaking and not self._protected
                    and self._speech_ms >= cfg.barge_in_min_speech_ms
                    and (now - self._playback_started_at) * 1000 > cfg.barge_in_grace_ms):
                await self.barge_in(detect_ms=self._speech_ms)
        else:
            self._silence_ms += cfg.frame_ms
            if self._in_speech and self._silence_ms >= cfg.end_of_turn_silence_ms:
                self._in_speech = False
                spoken = self._speech_ms / 1000
                self.usage.customer_speech_s += spoken
                self._speech_ms = 0
                self._turn_end_at = now - self._silence_ms / 1000 + cfg.end_of_turn_silence_ms / 1000
                self._last_activity = now
                await self.emit(AuditEventType.CUSTOMER_SPEECH_ENDED, component="vad", duration_ms=round(spoken * 1000),
                                data={"end_of_turn_silence_ms": cfg.end_of_turn_silence_ms})
                await self.publish("speaking", {"customer": False, "ai": self.ai_speaking, "processing": True})
                if self._stt_stream:
                    with contextlib.suppress(Exception):
                        await self._stt_stream.flush()
            elif not self._in_speech and self._silence_ms > 200:
                self._speech_ms = 0

    async def _stt_failure(self, exc: Exception) -> None:
        self._stt_errors += 1
        self.usage.provider_errors += 1
        await self.emit(AuditEventType.PROVIDER_ERROR, component="stt", provider=self.stt.info().name,
                        status="error", error_details=f"{type(exc).__name__}: {exc}"[:300],
                        data={"recovery": "reconnect" if self._stt_errors <= 3 else "give_up"})
        if self._stt_stream:
            await self._stt_stream.close()
        self._stt_stream = None
        if self._stt_errors <= 3:
            with contextlib.suppress(ProviderError):
                await self._open_stt()

    async def _stt_loop(self, stream: STTStream) -> None:
        async for ev in stream.events():
            if self._closed:
                return
            if ev.kind == "error":
                await self._stt_failure(RuntimeError(ev.text))
                return
            if ev.kind == "partial" and ev.text:
                await self.emit(AuditEventType.TRANSCRIPT_PARTIAL, component="stt", provider=self.stt.info().name,
                                redacted_output=_redact_preview(ev.text))
                await self.publish("transcript", {"speaker": "customer", "text": _redact_preview(ev.text), "final": False})
            elif ev.kind == "final" and ev.text.strip():
                await self._on_final_transcript(ev.text.strip(), ev.language, ev.language_probability, ev.latency_ms)

    # ------------------------------------------------------------------ turns
    async def _on_final_transcript(self, text: str, language: str | None, prob: float | None,
                                   provider_latency_ms: float | None) -> None:
        now = time.monotonic()
        stt_ms = (now - self._turn_end_at) * 1000 if self._turn_end_at else provider_latency_ms
        self._last_activity = now
        if self._protected and self._response_task and not self._response_task.done():
            # The AI-identity disclosure is a protected prompt: let it finish, then answer.
            await self.emit(AuditEventType.CUSTOMER_INTERRUPTED, component="voice-pipeline",
                            data={"deferred_until_disclosure_complete": True})
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await asyncio.shield(self._response_task)
        if self._response_task and not self._response_task.done():
            if self.ai_speaking:
                # Customer is talking over the AI and the barge-in threshold wasn't met yet: treat as interruption.
                await self.barge_in(detect_ms=None)
            else:
                # A response was still being prepared: merge the new words and restart the turn.
                self._response_task.cancel()
                await self.emit(AuditEventType.RESPONSE_CANCELLED, component="voice-pipeline",
                                data={"reason": "customer_continued_speaking"})
        self._turn_no += 1
        import uuid as _uuid

        utterance_id = str(_uuid.uuid4())
        safe = _redact_preview(text)
        await self.emit(AuditEventType.TRANSCRIPT_FINAL, component="stt", provider=self.stt.info().name,
                        model_version=self.stt.info().model, evidence_reference=utterance_id,
                        duration_ms=round(stt_ms, 1) if stt_ms is not None else None, redacted_output=safe,
                        data={"language": language, "language_probability": prob, "speaker": "customer"})
        await self.publish("transcript", {"speaker": "customer", "utterance_id": utterance_id, "text": safe,
                                          "final": True, "language": language, "stt_ms": stt_ms and round(stt_ms, 1)})
        if self.translator and language and language != "en-IN":
            asyncio.create_task(self._translate(utterance_id, safe, language))
        self._last_customer_utterance = utterance_id
        metric = TurnMetric(self._turn_no, stt_ms=round(stt_ms, 1) if stt_ms is not None else None, language=language)
        self.turn_metrics.append(metric)
        if self.paused:
            await self.publish("notice", {"message": "AI paused by operator; transcript recorded, no response."})
            await self.engine_record_only(text, language, prob)
            return
        self._response_task = asyncio.create_task(self._respond(text, language, prob, metric, self._turn_end_at or now))

    async def engine_record_only(self, text: str, language: str | None, prob: float | None) -> None:
        async for _ in self._iter_engine(text, language, prob, dry=True):
            pass

    async def _iter_engine(self, text: str, language: str | None, prob: float | None, dry: bool = False):  # noqa: ANN202
        gen = self.engine_respond(text, language, prob)
        async for reply in gen:
            if not dry:
                yield reply

    def engine_respond(self, text: str, language: str | None, prob: float | None):  # noqa: ANN201
        return self.engine.respond(text, utterance_id=getattr(self, "_last_customer_utterance", None),
                                   stt_language=language, stt_language_prob=prob)

    async def _translate(self, utterance_id: str, text: str, language: str) -> None:
        assert self.translator is not None
        try:
            tr = await self.translator(text, language)
        except Exception as exc:
            await self.emit(AuditEventType.PROVIDER_ERROR, component="translation", status="error",
                            error_details=str(exc)[:200])
            return
        if tr:
            await self.publish("translation", {"utterance_id": utterance_id, "translation": tr})

    async def _respond(self, text: str, language: str | None, prob: float | None, metric: TurnMetric,
                       t_ref: float) -> None:
        try:
            replies = self._iter_engine(text, language, prob)
            first = True
            async for reply in replies:
                if first:
                    first = False
                    m = getattr(self.engine, "metrics", None)
                    if m is not None and getattr(m, "llm_first_token_ms", None):
                        metric.llm_first_token_ms = round(m.llm_first_token_ms, 1)
                await self._speak(reply, t_ref, metric)
            await self._after_turn()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # never crash the call on a turn failure
            log.exception("turn failed")
            await self.emit(AuditEventType.PROVIDER_ERROR, component="voice-pipeline", status="error",
                            error_details=f"{type(exc).__name__}: {exc}"[:300])
            with contextlib.suppress(Exception):
                for r in await self.engine.recovery_reply():
                    await self._speak(r, None, None)

    async def _speak_all(self, replies: list[Any], t_ref: float | None, disclosure: bool = False) -> None:
        for r in replies:
            await self._speak(r, t_ref, None)
        if disclosure:
            await self._wait_playback()
            await self.emit(AuditEventType.AI_DISCLOSURE_DELIVERED, component="voice-pipeline",
                            policy_reference="Winfin AI Transparency Policy AI-1",
                            redacted_output=" ".join(r.text for r in replies))
        await self._after_turn()

    async def _after_turn(self) -> None:
        if getattr(self.engine.state, "ended", False):
            await self._wait_playback()
            await asyncio.sleep(0.4)
            await self.publish("ended", {"reason": self.engine.state.end_reason})
            await self.stop(self.engine.state.end_reason or "completed")

    async def _wait_playback(self) -> None:
        while self.ai_speaking and not self._closed:  # noqa: ASYNC110 - playback clock, not an event
            await asyncio.sleep(0.05)

    async def _speak(self, reply: Any, t_ref: float | None, metric: TurnMetric | None) -> None:
        cfg = self.config
        self._current_ai_utterance = reply.utterance_id
        self._protected = "disclosure" in getattr(reply, "tags", ())
        await self.publish("transcript", {
            "speaker": "ai", "utterance_id": reply.utterance_id, "text": reply.text, "final": True,
            "language": reply.language, "translation": reply.translation, "source": reply.source,
        })
        voice = cfg.voice_id or getattr(self.tts, "default_voice", lambda _l: "")(reply.language)
        started = time.perf_counter()
        await self.emit(AuditEventType.TTS_GENERATION_STARTED, component="tts", provider=self.tts.info().name,
                        model_version=self.tts.info().model, evidence_reference=reply.utterance_id,
                        data={"chars": len(reply.text), "voice": voice, "language": reply.language})
        self.usage.tts_characters += len(reply.text)
        attempt = 0
        first_chunk = True
        while True:
            try:
                async for chunk in self.tts.synthesize_stream(reply.text, language=reply.language, voice_id=voice,
                                                              sample_rate=cfg.tts_rate, pace=cfg.pace):
                    if not chunk.pcm16:
                        continue
                    if first_chunk:
                        first_chunk = False
                        tts_ms = (time.perf_counter() - started) * 1000
                        if metric and metric.tts_first_audio_ms is None:
                            metric.tts_first_audio_ms = round(tts_ms, 1)
                        if metric and t_ref and metric.e2e_ms is None:
                            metric.e2e_ms = round((time.monotonic() - t_ref) * 1000, 1)
                        if not self.ai_speaking and time.monotonic() - self._playback_until > 0.5:
                            # new AI turn after a real pause: restart the echo grace window (not between
                            # sentences of the same turn, or a customer talking across the gap is never heard)
                            self._playback_started_at = time.monotonic()
                        await self.emit(AuditEventType.AUDIO_PLAYBACK_STARTED, component="playback",
                                        provider=self.transport.name, evidence_reference=reply.utterance_id,
                                        data={"tts_first_audio_ms": round(tts_ms, 1)})
                        await self.publish("speaking", {"customer": self._in_speech, "ai": True})
                    await self._play(resample_pcm16(chunk.pcm16, cfg.tts_rate, self.transport.output_rate))
                break
            except ProviderError as exc:
                self.usage.provider_errors += 1
                attempt += 1
                await self.emit(AuditEventType.PROVIDER_ERROR, component="tts", provider=self.tts.info().name,
                                status="error", error_details=str(exc)[:300],
                                data={"attempt": attempt, "recovery": "retry" if attempt <= cfg.tts_retry else "skip"})
                if attempt > cfg.tts_retry or not first_chunk:
                    return
        await self._wait_playback()
        self.state_turn_done(reply)
        await self.emit(AuditEventType.AUDIO_PLAYBACK_COMPLETED, component="playback", provider=self.transport.name,
                        evidence_reference=reply.utterance_id)
        await self.publish("speaking", {"customer": self._in_speech, "ai": False})
        self._last_activity = time.monotonic()

    def state_turn_done(self, reply: Any) -> None:
        self._current_ai_utterance = None
        self._protected = False

    async def _play(self, pcm16: bytes) -> None:
        if not pcm16:
            return
        dur = duration_ms(pcm16, self.transport.output_rate) / 1000
        self._ai_level = rms_level(pcm16)
        now = time.monotonic()
        lead = self._playback_until - now
        if lead * 1000 > self.config.max_lead_ms:
            await asyncio.sleep(lead - self.config.max_lead_ms / 1000)
            now = time.monotonic()
        if not self.muted:
            await self.transport.send_audio(pcm16)
        self._playback_until = max(self._playback_until, now) + dur
        self.usage.ai_speech_s += dur
        self.usage.tts_audio_s += dur

    async def barge_in(self, detect_ms: float | None) -> None:
        t0 = time.perf_counter()
        self.usage.interruptions += 1
        interrupted = self._current_ai_utterance
        await self.emit(AuditEventType.CUSTOMER_INTERRUPTED, component="voice-pipeline",
                        evidence_reference=interrupted, data={"detect_speech_ms": detect_ms})
        if self._response_task and not self._response_task.done():
            self._response_task.cancel()
        with contextlib.suppress(Exception):
            await self.transport.clear()
        self._playback_until = time.monotonic()
        cancel_ms = (time.perf_counter() - t0) * 1000
        if self.turn_metrics:
            self.turn_metrics[-1].interrupted = True
            self.turn_metrics[-1].cancel_ms = round(cancel_ms, 2)
        await self.emit(AuditEventType.RESPONSE_CANCELLED, component="voice-pipeline", duration_ms=round(cancel_ms, 2),
                        evidence_reference=interrupted, data={"reason": "barge_in"})
        await self.publish("interrupted", {"utterance_id": interrupted, "cancel_ms": round(cancel_ms, 2)})
        for t in reversed(self.engine.state.turns):
            if t.speaker == "ai" and t.utterance_id == interrupted:
                t.interrupted = True
                break
        self._current_ai_utterance = None

    async def _watchdog(self) -> None:
        while not self._closed:
            await asyncio.sleep(0.5)
            idle = time.monotonic() - self._last_activity
            busy = self.ai_speaking or self._in_speech or (self._response_task and not self._response_task.done())
            if not busy and idle > self.config.silence_timeout_s and not self.paused:
                self._last_activity = time.monotonic()
                replies = await self.engine.on_silence()
                self._response_task = asyncio.create_task(self._speak_all(replies, None))

    # ------------------------------------------------------------------ operator controls
    async def speak_replies(self, replies: list[Any]) -> None:
        if self._response_task and not self._response_task.done():
            self._response_task.cancel()
            with contextlib.suppress(Exception):
                await self.transport.clear()
            self._playback_until = time.monotonic()
        self._response_task = asyncio.create_task(self._speak_all(replies, None))


def _redact_preview(text: str) -> str:
    from winfin_compliance import redact

    return redact(text).text
