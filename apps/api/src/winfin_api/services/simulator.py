"""Mode A — deterministic simulation runner.

Customer speech is scripted; the AI side is the REAL conversation engine. Audio is
not synthesised: speaking time and waveform levels are simulated and flagged so the
dashboard never presents them as measurements. Engine processing time is measured.
"""

from __future__ import annotations

import asyncio
import logging
import math
import random
import re
import time
from collections.abc import AsyncIterator
from typing import Any

from winfin_contracts.events import AuditEventType
from winfin_contracts.providers import (
    ChatMessage,
    ConversationModelProvider,
    LLMDelta,
    ProviderInfo,
    ProviderStatus,
    ToolSpec,
)

from .live import LiveCall
from .scenarios import Scenario

MS_PER_CHAR = 62


log = logging.getLogger(__name__)


class SimulatedLLM(ConversationModelProvider):
    """Scripted LLM stand-in for scenario S12. Request #1 stalls (to exercise the real
    timeout/recovery path); later requests stream the plan's approved wording token by
    token. Clearly reported as SIMULATED."""

    name = "simulated-llm"

    def __init__(self, stall_s: float = 8.0):
        self.calls = 0
        self.stall_s = stall_s

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.SIMULATED, [], "scripted-stream-v1",
                            notes="SIMULATED provider used only in demo scenario S12.")

    async def stream(self, messages: list[ChatMessage], *, tools: list[ToolSpec] | None = None,
                     temperature: float = 0.4, max_tokens: int = 220) -> AsyncIterator[LLMDelta]:  # type: ignore[override]
        self.calls += 1
        if self.calls == 1:
            await asyncio.sleep(self.stall_s)
        directive = messages[-1].content
        texts = re.findall(r"keep every number exact\): (.*)", directive)
        out = " ".join(texts)
        for tok in re.findall(r"\S+\s*", out):
            await asyncio.sleep(0.005)
            yield LLMDelta(text=tok)
        yield LLMDelta(input_tokens=sum(len(m.content) for m in messages) // 4, output_tokens=len(out) // 4,
                       finish_reason="stop")


class SimulationRunner:
    def __init__(self, live: LiveCall, scenario: Scenario, *, speed: float = 1.0, on_finish=None):  # noqa: ANN001
        self.live = live
        self.sc = scenario
        self.speed = speed
        self.on_finish = on_finish
        self._speak_task: asyncio.Task[Any] | None = None
        self._speaking_reply: Any = None
        self.rng = random.Random(scenario.code)
        self.usage = {"tts_characters": 0, "customer_speech_s": 0.0, "ai_speech_s": 0.0, "silence_s": 0.0, "interruptions": 0}

    async def sleep(self, ms: float) -> None:
        await asyncio.sleep(ms / 1000 * self.speed if self.speed > 0 else 0)

    async def run(self) -> None:
        live, eng = self.live, self.live.engine
        assert eng is not None
        failure: str | None = None
        try:
            await live.emit(AuditEventType.CALL_INITIATED, component="telephony", provider="simulation",
                            data={"provider_call_id": live.provider_call_id})
            live.status = "ringing"
            await self.sleep(600)
            await live.emit(AuditEventType.CALL_RINGING, component="telephony", provider="simulation")
            await live.publish("call", {"status": "ringing"})
            await self.sleep(1500)
            live.status = "connected"
            from datetime import UTC, datetime

            live.connected_at = datetime.now(UTC)
            await live.emit(AuditEventType.CALL_CONNECTED, component="telephony", provider="simulation")
            await live.publish("call", {"status": "connected"})
            await live.emit(AuditEventType.AUDIO_STREAM_CONNECTED, component="voice-pipeline", provider="simulation",
                            data={"note": "simulated media stream (no audio)"})
            await live.publish_state()
            replies = await eng.opening()
            self._speak_task = asyncio.create_task(self._speak_list(replies, disclosure=True))
            for idx, line in enumerate(self.sc.lines):
                if eng.state.ended:
                    break
                if line.interrupt:
                    await self.sleep(line.interrupt_after_ms)
                    await self._barge_in()
                else:
                    await self._await_speech()
                    self.usage["silence_s"] += line.pause_ms / 1000  # nominal (scripted) silence
                    await self.sleep(line.pause_ms)
                await self._customer_says(line, idx)
                t0 = time.perf_counter()
                # Commit the customer's turn before starting the (cancellable) reply, as the voice pipeline does.
                moves, said = await eng.ingest(line.text, utterance_id=self._last_uid, stt_language=None)
                self._speak_task = asyncio.create_task(self._speak_gen(eng.speak(moves, said), t0, idx + 1))
                if idx + 1 < len(self.sc.lines) and self.sc.lines[idx + 1].interrupt:
                    continue
                await self._await_speech()
            await self._await_speech()
            await self.sleep(500)
        except asyncio.CancelledError:
            if self._speak_task:
                self._speak_task.cancel()
            raise
        except Exception as exc:  # an engine bug must surface, never masquerade as a completed call
            log.exception("simulation %s failed", live.id)
            failure = "internal_error"
            live.status = "failed"
            await live.emit(AuditEventType.PROVIDER_ERROR, component="simulation-runner", provider="winfin-engine",
                            status="error", error_details=f"{type(exc).__name__}: {str(exc)[:300]}")
        finally:
            live.sim_usage = self.usage
            if self.on_finish:
                await self.on_finish(live, failure) if failure else await self.on_finish(live)

    async def _await_speech(self) -> None:
        if self._speak_task:
            try:
                await self._speak_task
            except asyncio.CancelledError:
                pass

    async def _barge_in(self) -> None:
        live = self.live
        if not self._speak_task or self._speak_task.done():
            return
        reply = self._speaking_reply
        deferred = False
        if reply is not None and "disclosure" in getattr(reply, "tags", set()):
            # AI disclosure is a protected prompt: finish it, then yield the floor.
            deferred = True
            while self._speaking_reply is reply and not self._speak_task.done():
                await asyncio.sleep(0.02)
            reply = self._speaking_reply
            if self._speak_task.done():
                return
        t0 = time.perf_counter()
        self.usage["interruptions"] += 1
        await live.emit(AuditEventType.CUSTOMER_SPEECH_STARTED, component="vad", provider="simulation")
        await live.emit(AuditEventType.CUSTOMER_INTERRUPTED, component="voice-pipeline",
                        evidence_reference=getattr(reply, "utterance_id", None),
                        data={"deferred_until_disclosure_complete": deferred})
        self._speak_task.cancel()
        await self._await_speech()
        cancel_ms = (time.perf_counter() - t0) * 1000
        await live.emit(AuditEventType.RESPONSE_CANCELLED, component="voice-pipeline", duration_ms=round(cancel_ms, 2),
                        evidence_reference=getattr(reply, "utterance_id", None),
                        data={"reason": "barge_in", "queued_audio_cleared": True, "measured": True})
        if reply is not None:
            await live.publish("interrupted", {"utterance_id": reply.utterance_id, "cancel_ms": round(cancel_ms, 2)})
            for t in reversed(live.engine.state.turns):  # type: ignore[union-attr]
                if t.utterance_id == reply.utterance_id:
                    t.interrupted = True
        if live.turn_metrics:
            live.turn_metrics[-1]["interrupted"] = True
            live.turn_metrics[-1]["cancel_ms"] = round(cancel_ms, 2)
        await live.publish("speaking", {"customer": True, "ai": False})

    async def _customer_says(self, line: Any, idx: int) -> None:
        live = self.live
        import uuid

        uid = str(uuid.uuid4())
        self._last_uid = uid
        if not line.interrupt:
            await live.emit(AuditEventType.CUSTOMER_SPEECH_STARTED, component="vad", provider="simulation")
            await live.publish("speaking", {"customer": True, "ai": False})
        words = line.text.split()
        partial: list[str] = []
        for i, w in enumerate(words):
            partial.append(w)
            await self._levels("customer", 280)
            if i % 2 == 1 and i < len(words) - 1:
                text = " ".join(partial)
                await live.emit(AuditEventType.TRANSCRIPT_PARTIAL, component="stt", provider="simulation",
                                redacted_output=text)
                await live.publish("transcript", {"speaker": "customer", "text": text, "final": False,
                                                  "utterance_id": uid})
        dur = 0.28 * len(words)
        self.usage["customer_speech_s"] += dur
        await live.emit(AuditEventType.CUSTOMER_SPEECH_ENDED, component="vad", provider="simulation",
                        duration_ms=round(dur * 1000), data={"simulated_timing": True})
        await live.publish("speaking", {"customer": False, "ai": False, "processing": True})
        from winfin_compliance import redact
        from winfin_contracts.languages import detect_language

        safe = redact(line.text).text
        lang, conf, mixed = detect_language(safe, hint=live.engine.state.language)  # type: ignore[union-attr]
        await live.emit(AuditEventType.TRANSCRIPT_FINAL, component="stt", provider="simulation",
                        evidence_reference=uid, redacted_output=safe,
                        data={"language": lang, "speaker": "customer", "code_mixed": mixed})
        await live.publish("transcript", {"speaker": "customer", "utterance_id": uid, "text": safe, "final": True,
                                          "language": lang, "translation": line.en if lang != "en-IN" else None})

    async def _speak_gen(self, gen: AsyncIterator[Any], t0: float, turn: int) -> None:
        first = True
        metric = {"turn": turn, "simulated": True, "engine_ms": None, "stt_ms": None, "llm_first_token_ms": None,
                  "tts_first_audio_ms": None, "e2e_ms": None, "interrupted": False, "cancel_ms": None,
                  "language": self.live.engine.state.language}  # type: ignore[union-attr]
        self.live.turn_metrics.append(metric)
        async for reply in gen:
            if first:
                first = False
                metric["engine_ms"] = round((time.perf_counter() - t0) * 1000, 2)
                m = getattr(self.live.engine, "metrics", None)
                if m and m.llm_first_token_ms:
                    metric["llm_first_token_ms"] = round(m.llm_first_token_ms, 1)
            await self._speak(reply)
        await self.live.publish("metrics", {"turn": metric})

    async def _speak_list(self, replies: list[Any], disclosure: bool = False) -> None:
        for r in replies:
            await self._speak(r)
        if disclosure:
            await self.live.emit(AuditEventType.AI_DISCLOSURE_DELIVERED, component="voice-pipeline",
                                 policy_reference="Winfin AI Transparency Policy AI-1",
                                 redacted_output=" ".join(r.text for r in replies if "disclosure" in r.tags))

    async def _speak(self, reply: Any) -> None:
        live = self.live
        self._speaking_reply = reply
        await live.publish("transcript", {"speaker": "ai", "utterance_id": reply.utterance_id, "text": reply.text,
                                          "final": True, "language": reply.language, "translation": reply.translation,
                                          "source": reply.source})
        await live.emit(AuditEventType.TTS_GENERATION_STARTED, component="tts", provider="simulation",
                        evidence_reference=reply.utterance_id, data={"chars": len(reply.text), "simulated": True})
        self.usage["tts_characters"] += len(reply.text)
        await live.emit(AuditEventType.AUDIO_PLAYBACK_STARTED, component="playback", provider="simulation",
                        evidence_reference=reply.utterance_id)
        await live.publish("speaking", {"customer": False, "ai": True})
        dur_ms = max(900, len(reply.text) * MS_PER_CHAR)
        await self._levels("ai", dur_ms)
        self.usage["ai_speech_s"] += dur_ms / 1000
        await live.emit(AuditEventType.AUDIO_PLAYBACK_COMPLETED, component="playback", provider="simulation",
                        evidence_reference=reply.utterance_id)
        await live.publish("speaking", {"customer": False, "ai": False})
        self._speaking_reply = None
        await self.sleep(120)

    async def _levels(self, who: str, ms: float) -> None:
        steps = max(1, int(ms / 100))
        for i in range(steps):
            v = abs(math.sin(i * 0.9 + self.rng.random())) * (0.18 + 0.12 * self.rng.random())
            if self.speed > 0:
                await self.live.publish("level", {who: round(v, 3), "customer" if who == "ai" else "ai": 0.0,
                                                  "synthetic": True})
            await self.sleep(100)
