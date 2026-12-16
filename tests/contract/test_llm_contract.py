"""OpenAI / Gemini / AssemblyAI request-shape contract tests (HTTP mocked; no keys, no network)."""
from __future__ import annotations

import json

import httpx
import pytest

from winfin_contracts.providers import ChatMessage, ProviderError, ToolCall, ToolSpec
from winfin_conversation.tools import LLM_TOOL_SPECS
from winfin_providers.assemblyai import build_url, parse_message
from winfin_providers.llm import GeminiProvider, OpenAIProvider

MSGS = [ChatMessage("system", "You are Vaani, an AI voice assistant."), ChatMessage("user", "I need 5 lakh")]


def _offline_openai(handler) -> OpenAIProvider:  # noqa: ANN001
    """OpenAI provider whose HTTP client can never reach the network."""
    return OpenAIProvider("sk-test", "gpt-5.4-mini",
                          http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def _sse(chunks: list[dict]) -> bytes:
    return b"".join(f"data: {json.dumps(c)}\n\n".encode() for c in chunks) + b"data: [DONE]\n\n"


def _chunk(delta: dict, finish: str | None = None, usage: dict | None = None) -> dict:
    c = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
         "choices": [{"index": 0, "delta": delta, "finish_reason": finish}] if delta is not None else []}
    if usage:
        c["usage"] = usage
    return c


async def test_openai_streaming_request_and_parsing() -> None:
    body = _sse([
        _chunk({"role": "assistant", "content": "Sure, "}),
        _chunk({"content": "let me calculate."}),
        _chunk({"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                                "function": {"name": "calculate_emi", "arguments": '{"principal": 5'}}]}),
        _chunk({"tool_calls": [{"index": 0, "function": {"arguments": '00000, "tenure_months": 60}'}}]}),
        _chunk({}, finish="tool_calls"),
        _chunk(None, usage={"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150}),
    ])
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})

    p = _offline_openai(handler)
    deltas = [d async for d in p.stream(MSGS, tools=[ToolSpec(**t) if isinstance(t, dict) else t
                                                     for t in LLM_TOOL_SPECS])]
    assert str(seen[0].url) == "https://api.openai.com/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer sk-test"
    req = json.loads(seen[0].content)
    assert req["model"] == "gpt-5.4-mini" and req["stream"] is True
    assert req["stream_options"] == {"include_usage": True}
    assert "max_completion_tokens" in req and "temperature" not in req  # reasoning-family models
    assert req["tools"][0]["type"] == "function"
    assert "".join(d.text or "" for d in deltas) == "Sure, let me calculate."
    calls = [c for d in deltas for c in (d.tool_calls or [])]
    assert calls[0].name == "calculate_emi" and calls[0].arguments == {"principal": 500000, "tenure_months": 60}
    assert sum(d.input_tokens or 0 for d in deltas) == 120


def test_openai_tool_round_trip_messages() -> None:
    msgs = [ChatMessage("assistant", "", tool_calls=[ToolCall("call_1", "calculate_emi", {"principal": 1})]),
            ChatMessage("tool", '{"emi": 1}', tool_call_id="call_1", name="calculate_emi")]
    out = OpenAIProvider.to_openai_messages(msgs)
    assert out[0]["tool_calls"][0]["function"]["arguments"] == '{"principal": 1}'
    assert out[1] == {"role": "tool", "tool_call_id": "call_1", "content": '{"emi": 1}'}


async def test_openai_http_error_is_provider_error() -> None:
    p = _offline_openai(lambda r: httpx.Response(401, json={"error": {"message": "bad key"}}))
    with pytest.raises(ProviderError, match="401|bad key|Authentication"):
        _ = [d async for d in p.stream(MSGS)]


async def test_llm_missing_key_raises() -> None:
    with pytest.raises(ProviderError):
        _ = [d async for d in OpenAIProvider(None, "gpt-5.4-mini").stream(MSGS)]
    with pytest.raises(ProviderError):
        _ = [d async for d in GeminiProvider(None, "gemini-2.5-flash").stream(MSGS)]


def test_gemini_request_built_with_sdk_types() -> None:
    from google.genai import types

    tools = [ToolSpec(**t) if isinstance(t, dict) else t for t in LLM_TOOL_SPECS]
    msgs = MSGS + [ChatMessage("assistant", "", tool_calls=[ToolCall("1", "calculate_emi", {"principal": 1})]),
                   ChatMessage("tool", '{"emi": 1}', tool_call_id="1", name="calculate_emi")]
    system, contents, decls = GeminiProvider.build_request(msgs, tools)
    assert system.startswith("You are Vaani")
    assert all(isinstance(c, types.Content) for c in contents)
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert contents[1].parts[0].function_call.name == "calculate_emi"
    assert isinstance(decls[0], types.Tool) and decls[0].function_declarations
    types.GenerateContentConfig(system_instruction=system, tools=decls)  # validates with the SDK


def test_assemblyai_url_and_messages() -> None:
    url = build_url(16000, "universal-streaming-english")
    assert url.startswith("wss://streaming.assemblyai.com/v3/ws?") and "encoding=pcm_s16le" in url
    assert parse_message({"type": "Turn", "transcript": "hello", "end_of_turn": True}).kind == "final"  # type: ignore[union-attr]
    assert parse_message({"type": "Turn", "transcript": "hel", "end_of_turn": False}).kind == "partial"  # type: ignore[union-attr]
    assert parse_message({"type": "Begin"}) is None
