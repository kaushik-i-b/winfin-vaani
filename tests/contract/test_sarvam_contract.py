"""Sarvam AI contract tests: our wire messages validated against the official ``sarvamai`` SDK models.

Live verification needs SARVAM_API_KEY; these tests never contact Sarvam (HTTP mocked with respx).
"""
from __future__ import annotations

import base64
import inspect
import io
import json
import struct
import wave
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from sarvamai.types import AudioMessage, ConfigureConnection, SpeechToTextStreamingResponse
from sarvamai.types.configure_connection_data import ConfigureConnectionData

from winfin_providers.sarvam import (
    SarvamTranslationProvider,
    SarvamVoiceProvider,
    build_stt_url,
    parse_stt_message,
    stt_audio_message,
    tts_config_message,
)


def _sdk_source(module: str) -> str:
    import importlib

    return inspect.getsource(importlib.import_module(module))


def test_stt_url_uses_sdk_query_parameters() -> None:
    url = build_stt_url(language=None, model="saaras:v4", sample_rate=16000)
    u = urlparse(url)
    assert u.scheme == "wss" and u.netloc == "api.sarvam.ai" and u.path == "/speech-to-text/ws"
    sdk = _sdk_source("sarvamai.speech_to_text_streaming.client")
    for key in parse_qs(u.query):
        assert f'"{key}"' in sdk, f"query parameter {key!r} not used by the official SDK"
    q = parse_qs(u.query)
    assert q["model"] == ["saaras:v4"] and q["mode"] == ["codemix"]


def test_stt_audio_message_validates_against_sdk() -> None:
    msg = stt_audio_message(b"\x00\x01" * 160, 16000)
    parsed = AudioMessage.model_validate(msg)
    assert parsed.audio.sample_rate == 16000
    assert base64.b64decode(parsed.audio.data) == b"\x00\x01" * 160


def test_parse_sdk_transcript_response() -> None:
    sdk_msg = SpeechToTextStreamingResponse.model_validate({
        "type": "data",
        "data": {"request_id": "r1", "transcript": "ನನಗೆ ಹತ್ತು ಲಕ್ಷ ಬೇಕು", "language_code": "kn-IN",
                 "language_probability": 0.97, "metrics": {"audio_duration": 2.1, "processing_latency": 0.21}},
    })
    ev = parse_stt_message(json.loads(sdk_msg.model_dump_json()))
    assert ev is not None and ev.kind == "final"
    assert ev.text == "ನನಗೆ ಹತ್ತು ಲಕ್ಷ ಬೇಕು" and ev.language == "kn-IN"
    assert ev.latency_ms == pytest.approx(210)


@pytest.mark.parametrize(("signal", "kind"), [("START_SPEECH", "speech_started"), ("END_SPEECH", "speech_ended")])
def test_parse_vad_events(signal: str, kind: str) -> None:
    sdk_msg = SpeechToTextStreamingResponse.model_validate({"type": "events", "data": {"signal_type": signal}})
    ev = parse_stt_message(json.loads(sdk_msg.model_dump_json()))
    assert ev is not None and ev.kind == kind


def test_parse_error_message() -> None:
    ev = parse_stt_message({"type": "error", "data": {"message": "invalid key"}})
    assert ev is not None and ev.kind == "error" and "invalid key" in ev.text


def test_tts_ws_config_validates_against_sdk() -> None:
    msg = tts_config_message(language="hi-IN", voice_id="anushka", sample_rate=16000, pace=1.0,
                             model="bulbul:v4-flash")
    ConfigureConnection.model_validate(msg)
    unknown = set(msg["data"]) - set(ConfigureConnectionData.model_fields)
    assert not unknown, f"fields not in SDK ConfigureConnectionData: {unknown}"


def _wav(pcm: bytes, rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


@respx.mock
async def test_tts_rest_request_and_response() -> None:
    pcm = struct.pack("<4h", 1, -1, 2, -2)
    route = respx.post("https://api.sarvam.ai/text-to-speech").mock(
        return_value=httpx.Response(200, json={"request_id": "x", "audios": [base64.b64encode(_wav(pcm)).decode()]}))
    out = await SarvamVoiceProvider("test-key").synthesize_rest("नमस्ते", language="hi-IN", voice_id="anushka",
                                                                sample_rate=16000)
    assert out == pcm
    req = route.calls.last.request
    assert req.headers["api-subscription-key"] == "test-key"
    body = json.loads(req.content)
    sdk = _sdk_source("sarvamai.text_to_speech.raw_client")
    for key in body:
        assert f'"{key}"' in sdk, f"TTS body field {key!r} not in official SDK request"
    assert body["model"] == "bulbul:v4-flash"


@respx.mock
async def test_translate_request_and_response() -> None:
    route = respx.post("https://api.sarvam.ai/translate").mock(
        return_value=httpx.Response(200, json={"request_id": "x", "translated_text": "I need ten lakh",
                                               "source_language_code": "kn-IN"}))
    out = await SarvamTranslationProvider("k").translate("ನನಗೆ ಹತ್ತು ಲಕ್ಷ ಬೇಕು", source="kn-IN", target="en-IN")
    assert out == "I need ten lakh"
    body = json.loads(route.calls.last.request.content)
    sdk = _sdk_source("sarvamai.text.raw_client")
    for key in body:
        assert f'"{key}"' in sdk
    assert body["model"] == "mayura:v1"


@respx.mock
async def test_http_errors_surface_as_provider_errors() -> None:
    from winfin_contracts.providers import ProviderError

    respx.post("https://api.sarvam.ai/text-to-speech").mock(return_value=httpx.Response(403, json={"error": "x"}))
    with pytest.raises(ProviderError):
        await SarvamVoiceProvider("k").synthesize_rest("hi", language="en-IN", voice_id="v", sample_rate=16000)


async def test_missing_key_is_not_configured_never_simulated() -> None:
    from winfin_contracts.providers import ProviderError, ProviderStatus

    p = SarvamVoiceProvider(None)
    assert p.info().status == ProviderStatus.NOT_CONFIGURED
    with pytest.raises(ProviderError):
        await p.synthesize_rest("hi", language="en-IN", voice_id="v", sample_rate=16000)
