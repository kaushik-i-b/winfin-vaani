"""Full-duplex voice pipeline with fake STT/TTS/VAD/transport: turn order, barge-in, protected
disclosure, provider failures. Uses the real conversation engine and real timing (no network)."""
from __future__ import annotations

import asyncio
import math
import struct
from collections.abc import AsyncIterator
from typing import Any

import pytest

from winfin_contracts.providers import (
    AudioChunk,
    ProviderError,
    ProviderInfo,
    ProviderStatus,
    SpeechToTextProvider,
    STTStream,
    TextToSpeechProvider,
    TranscriptEvent,
    VADResult,
    VoiceActivityProvider,
)
from winfin_voice.pipeline import PipelineConfig, VoicePipeline

RATE = 16000
FRAME = int(RATE * 0.02) * 2  # 20 ms PCM16


def tone(ms: int) -> bytes:
    n = int(RATE * ms / 1000)
    return b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * 220 * i / RATE))) for i in range(n))


def silence(ms: int) -> bytes:
    return b"\x00\x00" * int(RATE * ms / 1000)


class FakeTransport:
    name = "fake"
    input_rate = RATE
    output_rate = RATE

    def __init__(self) -> None:
        self.sent = 0
        self.clears = 0
        self.closed: str | None = None

    async def send_audio(self, pcm16: bytes) -> None:
        self.sent += len(pcm16)

    async def clear(self) -> None:
        self.clears += 1

    async def close(self, reason: str) -> None:
        self.closed = reason


class FakeVAD(VoiceActivityProvider):
    name = "fake-vad"
    noise = 0.001

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "fake")

    def process(self, pcm16: bytes, sample_rate: int) -> VADResult:
        peak = max((abs(v) for (v,) in struct.iter_unpack("<h", pcm16)), default=0)
        return VADResult(peak > 1000, 1.0 if peak > 1000 else 0.0, peak / 32768)


class FakeSTTStream(STTStream):
    def __init__(self) -> None:
        self.q: asyncio.Queue[TranscriptEvent | None] = asyncio.Queue()
        self.audio = 0

    async def send_audio(self, pcm16: bytes) -> None:
        self.audio += len(pcm16)

    async def flush(self) -> None:
        pass

    async def events(self) -> AsyncIterator[TranscriptEvent]:  # type: ignore[override]
        while (ev := await self.q.get()) is not None:
            yield ev

    async def close(self) -> None:
        await self.q.put(None)


class FakeSTT(SpeechToTextProvider):
    name = "fake-stt"

    def __init__(self) -> None:
        self.streams: list[FakeSTTStream] = []

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "fake")

    async def open_stream(self, *, sample_rate: int, language: str | None) -> STTStream:
        s = FakeSTTStream()
        self.streams.append(s)
        return s

    async def transcribe(self, wav_bytes: bytes, *, language: str | None) -> TranscriptEvent:
        raise NotImplementedError

    async def say(self, text: str, lang: str = "en-IN") -> None:
        await self.streams[-1].q.put(TranscriptEvent("final", text, lang, 0.99, latency_ms=50))


class FakeTTS(TextToSpeechProvider):
    name = "fake-tts"

    def __init__(self, ms_per_char: float = 4.0, fail: int = 0) -> None:
        self.ms_per_char, self.fail, self.calls = ms_per_char, fail, 0

    def info(self) -> ProviderInfo:
        return ProviderInfo(self.name, self.kind, ProviderStatus.READY, [], "fake")

    def voices(self) -> list[Any]:
        return []

    def default_voice(self, language: str) -> str:
        return "v"

    async def synthesize_stream(self, text: str, *, language: str, voice_id: str, sample_rate: int,  # type: ignore[override]
                                pace: float = 1.0) -> AsyncIterator[AudioChunk]:
        self.calls += 1
        if self.fail:
            self.fail -= 1
            raise ProviderError(self.name, "synthetic failure")
        total = int(len(text) * self.ms_per_char)
        for _ in range(0, total, 100):
            await asyncio.sleep(0.005)
            yield AudioChunk(pcm16=tone(100), sample_rate=sample_rate)


async def build(harness: Any, tts: FakeTTS | None = None, **cfg: Any) -> tuple[VoicePipeline, Any, FakeSTT,
                                                                                FakeTransport, list[str]]:
    h = harness("personal_loan", "en-IN")
    published: list[str] = []

    async def publish(kind: str, payload: dict) -> None:
        published.append(kind)

    stt, transport = FakeSTT(), FakeTransport()
    pipe = VoicePipeline(transport=transport, stt=stt, tts=tts or FakeTTS(), vad=FakeVAD(), engine=h.engine,
                         emit=h._emit, publish=publish, config=PipelineConfig(silence_timeout_s=30, **cfg))
    return pipe, h, stt, transport, published


async def feed(pipe: VoicePipeline, pcm: bytes) -> None:
    for i in range(0, len(pcm), FRAME):
        pipe.push_audio(pcm[i:i + FRAME])
        await asyncio.sleep(0.02)


async def wait_for(pred: Any, timeout: float = 8.0) -> None:
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not pred():
        if loop.time() > end:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.02)


async def test_turn_ordering(harness: Any) -> None:
    pipe, h, stt, transport, _ = await build(harness)
    await pipe.start()
    try:
        await wait_for(lambda: "AI_DISCLOSURE_DELIVERED" in h.types())
        assert transport.sent > 0
        await feed(pipe, tone(300) + silence(400))
        await wait_for(lambda: "CUSTOMER_SPEECH_ENDED" in h.types())
        await stt.say("Yes, go ahead.")
        await wait_for(lambda: h.types().count("AUDIO_PLAYBACK_COMPLETED") >= 4)
        t = h.types()
        i_final = t.index("TRANSCRIPT_FINAL")
        after = t[i_final:]
        assert after.index("TTS_GENERATION_STARTED") < after.index("AUDIO_PLAYBACK_STARTED")
        assert pipe.turn_metrics[-1].e2e_ms is not None and pipe.turn_metrics[-1].tts_first_audio_ms is not None
        assert stt.streams[0].audio > 0  # customer audio reached STT
    finally:
        await pipe.stop()


async def test_disclosure_is_not_interruptible(harness: Any) -> None:
    pipe, h, stt, transport, _ = await build(harness, tts=FakeTTS(ms_per_char=8))
    await pipe.start()
    try:
        await wait_for(lambda: "AUDIO_PLAYBACK_STARTED" in h.types())
        await feed(pipe, tone(400))  # customer talks over the disclosure
        await wait_for(lambda: "AI_DISCLOSURE_DELIVERED" in h.types())
        assert "RESPONSE_CANCELLED" not in h.types()
        assert transport.clears == 0
    finally:
        await pipe.stop()


async def test_barge_in_cancels_and_clears(harness: Any) -> None:
    pipe, h, stt, transport, published = await build(harness, tts=FakeTTS(ms_per_char=10))
    await pipe.start()
    try:
        await wait_for(lambda: "AI_DISCLOSURE_DELIVERED" in h.types())
        await feed(pipe, tone(300) + silence(400))
        await stt.say("Yes, go ahead.")
        n = h.types().count("AUDIO_PLAYBACK_STARTED")
        await wait_for(lambda: h.types().count("AUDIO_PLAYBACK_STARTED") > n)
        await feed(pipe, tone(300))  # barge-in
        await wait_for(lambda: "RESPONSE_CANCELLED" in h.types())
        assert "CUSTOMER_INTERRUPTED" in h.types()
        assert transport.clears >= 1
        assert "interrupted" in published
        m = pipe.turn_metrics[-1]
        assert m.interrupted and m.cancel_ms is not None and m.cancel_ms < 50
        assert pipe.usage.interruptions == 1
    finally:
        await pipe.stop()


async def test_tts_failure_is_retried_and_audited(harness: Any) -> None:
    pipe, h, stt, transport, _ = await build(harness, tts=FakeTTS(fail=1))
    await pipe.start()
    try:
        await wait_for(lambda: "AI_DISCLOSURE_DELIVERED" in h.types())
        errs = [e for e in h.events if str(e.event_type) == "PROVIDER_ERROR"]
        assert errs and errs[0].component == "tts" and errs[0].data["recovery"] == "retry"
        assert transport.sent > 0  # the retry produced audio
    finally:
        await pipe.stop()


async def test_stt_error_reconnects(harness: Any) -> None:
    pipe, h, stt, transport, _ = await build(harness)
    await pipe.start()
    try:
        await stt.streams[0].q.put(TranscriptEvent("error", "socket closed"))
        await wait_for(lambda: len(stt.streams) == 2)
        errs = [e for e in h.events if str(e.event_type) == "PROVIDER_ERROR"]
        assert errs and errs[0].component == "stt" and errs[0].data["recovery"] == "reconnect"
    finally:
        await pipe.stop()


async def test_backpressure_drops_oldest(harness: Any) -> None:
    pipe, h, *_ = await build(harness, input_queue_frames=5)
    for _ in range(20):
        pipe.push_audio(silence(20))
    assert pipe.usage.dropped_frames == 15
    await pipe.stop()


@pytest.mark.parametrize("muted", [True])
async def test_mute_sends_no_audio(harness: Any, muted: bool) -> None:
    pipe, h, stt, transport, _ = await build(harness)
    pipe.muted = muted
    await pipe.start()
    try:
        await wait_for(lambda: "AI_DISCLOSURE_DELIVERED" in h.types())
        assert transport.sent == 0
    finally:
        await pipe.stop()
