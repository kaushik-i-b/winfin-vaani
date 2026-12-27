"""Conversation-model adapters: OpenAI and Gemini (streaming + tool calling)."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

from winfin_contracts.providers import (
    ChatMessage,
    ConversationModelProvider,
    LLMDelta,
    ProviderCapability,
    ProviderError,
    ProviderInfo,
    ProviderStatus,
    ToolCall,
    ToolSpec,
)


class OpenAIProvider(ConversationModelProvider):
    """OpenAI Chat Completions streaming with function tools (official ``openai`` SDK)."""

    name = "openai"

    def __init__(self, api_key: str | None, model: str, base_url: str | None = None, timeout_s: float = 15.0,
                 http_client: Any = None):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
        self._client = None
        self.timeout_s = timeout_s
        self._http_client = http_client  # injectable for offline contract tests

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            self.name, self.kind,
            ProviderStatus.READY if (self.api_key and self.model) else ProviderStatus.NOT_CONFIGURED,
            [ProviderCapability.STREAMING_LLM, ProviderCapability.TOOL_CALLING], self.model,
            notes="Uses openai SDK chat.completions streaming; live verification pending credentials.",
        )

    def _get_client(self):  # noqa: ANN202
        if self._client is None:
            from openai import AsyncOpenAI

            self._client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url, timeout=self.timeout_s,
                                       max_retries=0, http_client=self._http_client)
        return self._client

    @staticmethod
    def to_openai_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "tool":
                out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content})
            elif m.role == "assistant" and m.tool_calls:
                out.append({
                    "role": "assistant", "content": m.content or None,
                    "tool_calls": [{"id": tc.id, "type": "function",
                                    "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)}}
                                   for tc in m.tool_calls],
                })
            else:
                out.append({"role": m.role, "content": m.content})
        return out

    @staticmethod
    def to_openai_tools(tools: list[ToolSpec] | None) -> list[dict[str, Any]] | None:
        if not tools:
            return None
        return [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                  "parameters": t.parameters}} for t in tools]

    async def stream(  # type: ignore[override]
        self, messages: list[ChatMessage], *, tools: list[ToolSpec] | None = None, temperature: float = 0.4,
        max_tokens: int = 220,
    ) -> AsyncIterator[LLMDelta]:
        if not (self.api_key and self.model):
            raise ProviderError(self.name, "OPENAI_API_KEY / OPENAI_MODEL not configured")
        client = self._get_client()
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": self.to_openai_messages(messages),
            "stream": True,
            "stream_options": {"include_usage": True},
            "max_completion_tokens": max_tokens,
        }
        if not self.model.startswith(("gpt-5", "o")):
            kwargs["temperature"] = temperature
        oa_tools = self.to_openai_tools(tools)
        if oa_tools:
            kwargs["tools"] = oa_tools
        try:
            stream = await client.chat.completions.create(**kwargs)
        except Exception as exc:
            raise ProviderError(self.name, f"request failed: {exc}", retryable=True) from exc
        pending: dict[int, dict[str, Any]] = {}
        async for chunk in stream:
            if getattr(chunk, "usage", None):
                yield LLMDelta(input_tokens=chunk.usage.prompt_tokens, output_tokens=chunk.usage.completion_tokens)
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            delta = choice.delta
            if delta and delta.content:
                yield LLMDelta(text=delta.content)
            if delta and delta.tool_calls:
                for tc in delta.tool_calls:
                    slot = pending.setdefault(tc.index, {"id": None, "name": "", "args": ""})
                    if tc.id:
                        slot["id"] = tc.id
                    if tc.function and tc.function.name:
                        slot["name"] += tc.function.name
                    if tc.function and tc.function.arguments:
                        slot["args"] += tc.function.arguments
            if choice.finish_reason:
                if pending:
                    calls = []
                    for slot in pending.values():
                        try:
                            args = json.loads(slot["args"] or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        calls.append(ToolCall(slot["id"] or str(uuid.uuid4()), slot["name"], args))
                    yield LLMDelta(tool_calls=calls, finish_reason=choice.finish_reason)
                    pending = {}
                else:
                    yield LLMDelta(finish_reason=choice.finish_reason)


class GeminiProvider(ConversationModelProvider):
    """Google Gemini via the official ``google-genai`` SDK (streaming + function calling)."""

    name = "gemini"

    def __init__(self, api_key: str | None, model: str):
        self.api_key = api_key
        self.model = model
        self._client = None

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            self.name, self.kind,
            ProviderStatus.READY if (self.api_key and self.model) else ProviderStatus.NOT_CONFIGURED,
            [ProviderCapability.STREAMING_LLM, ProviderCapability.TOOL_CALLING], self.model,
            notes="Uses google-genai generate_content_stream; live verification pending credentials.",
        )

    def _get_client(self):  # noqa: ANN202
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    @staticmethod
    def build_request(messages: list[ChatMessage], tools: list[ToolSpec] | None) -> tuple[str, list[Any], list[Any]]:
        from google.genai import types

        system_parts = [m.content for m in messages if m.role == "system"]
        contents: list[Any] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "tool":
                contents.append(types.Content(role="user", parts=[types.Part.from_function_response(
                    name=m.name or "tool", response={"result": m.content})]))
            elif m.role == "assistant" and m.tool_calls:
                contents.append(types.Content(role="model", parts=[
                    types.Part.from_function_call(name=tc.name, args=tc.arguments) for tc in m.tool_calls]))
            else:
                contents.append(types.Content(role="model" if m.role == "assistant" else "user",
                                              parts=[types.Part.from_text(text=m.content)]))
        decls = []
        if tools:
            decls = [types.Tool(function_declarations=[types.FunctionDeclaration(
                name=t.name, description=t.description, parameters_json_schema=t.parameters) for t in tools])]
        return "\n\n".join(system_parts), contents, decls

    async def stream(  # type: ignore[override]
        self, messages: list[ChatMessage], *, tools: list[ToolSpec] | None = None, temperature: float = 0.4,
        max_tokens: int = 220,
    ) -> AsyncIterator[LLMDelta]:
        if not (self.api_key and self.model):
            raise ProviderError(self.name, "GEMINI_API_KEY / GEMINI_MODEL not configured")
        from google.genai import types

        system, contents, decls = self.build_request(messages, tools)
        config = types.GenerateContentConfig(
            system_instruction=system or None, temperature=temperature, max_output_tokens=max_tokens,
            tools=decls or None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        try:
            stream = await self._get_client().aio.models.generate_content_stream(
                model=self.model, contents=contents, config=config)
        except Exception as exc:
            raise ProviderError(self.name, f"request failed: {exc}", retryable=True) from exc
        last_usage = None
        async for chunk in stream:
            last_usage = getattr(chunk, "usage_metadata", None) or last_usage
            calls = []
            for cand in chunk.candidates or []:
                for part in (cand.content.parts if cand.content else None) or []:
                    if getattr(part, "function_call", None):
                        fc = part.function_call
                        calls.append(ToolCall(fc.id or str(uuid.uuid4()), fc.name, dict(fc.args or {})))
                    elif getattr(part, "text", None):
                        yield LLMDelta(text=part.text)
            if calls:
                yield LLMDelta(tool_calls=calls, finish_reason="tool_calls")
        # usage_metadata is cumulative per stream: report it once
        if last_usage is not None:
            yield LLMDelta(input_tokens=last_usage.prompt_token_count or 0,
                           output_tokens=last_usage.candidates_token_count or 0)
