"""Native httpx.AsyncClient providers for OpenAI-compatible (DeepSeek) and Google Gemini APIs."""

from __future__ import annotations

import json
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

import httpx

from app.router.types import (
    ChatMessage,
    CompletionResult,
    ProviderTarget,
    ToolCall,
    ToolDefinition,
)


class ProviderError(RuntimeError):
    """Raised when an upstream LLM provider returns an HTTP/protocol/stream error."""


def _make_async_http_client(base_url: str, timeout_sec: float = 60.0) -> httpx.AsyncClient:
    """Bypass system HTTP_PROXY for local loopback gateways and align read timeout with slot budget.

    CRITICAL: `httpx.AsyncClient()` defaults to a strict 5.0s `ReadTimeout` if `timeout` is omitted,
    which prematurely kills multimodal screenshot uploads, thinking-model pauses, and WAA cold starts!
    """
    host = (urlparse(base_url).hostname or "").lower()
    is_loopback = host in ("127.0.0.1", "localhost", "::1")
    read_budget = max(45.0, float(timeout_sec))
    timeout = httpx.Timeout(connect=10.0, read=read_budget, write=30.0, pool=10.0)
    return httpx.AsyncClient(timeout=timeout, trust_env=not is_loopback)


def _openai_messages_payload(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "tool":
            payload.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id or "call_0",
                    "content": msg.content,
                }
            )
            continue

        if msg.role == "assistant" and msg.tool_calls:
            payload.append(
                {
                    "role": "assistant",
                    "content": msg.content or None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )
            continue

        if msg.images:
            parts: list[dict[str, Any]] = []
            if msg.content:
                parts.append({"type": "text", "text": msg.content})
            for img in msg.images:
                parts.append(
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{img.mime_type};base64,{img.data_b64}"},
                    }
                )
            payload.append({"role": msg.role, "content": parts})
        else:
            payload.append({"role": msg.role, "content": msg.content})
    return payload


def _strip_additional_properties(node: Any) -> Any:
    """Recursively remove `additionalProperties` for Google Gemini v1beta Protobuf compatibility."""
    if isinstance(node, dict):
        return {
            key: _strip_additional_properties(val)
            for key, val in node.items()
            if key != "additionalProperties"
        }
    if isinstance(node, list):
        return [_strip_additional_properties(item) for item in node]
    return node


def _gemini_contents_payload(
    messages: list[ChatMessage],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    system_texts: list[str] = []
    contents: list[dict[str, Any]] = []

    for msg in messages:
        if msg.role == "system":
            if msg.content.strip():
                system_texts.append(msg.content.strip())
            continue

        if msg.role == "tool":
            try:
                parsed_resp = json.loads(msg.content)
                response_obj = parsed_resp if isinstance(parsed_resp, dict) else {"result": parsed_resp}
            except json.JSONDecodeError:
                response_obj = {"result": msg.content}
            contents.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": msg.name or "tool",
                                "response": response_obj,
                            }
                        }
                    ],
                }
            )
            continue

        if msg.role == "assistant":
            parts: list[dict[str, Any]] = []
            if msg.content:
                parts.append({"text": msg.content})
            for tc in msg.tool_calls:
                parts.append({"functionCall": {"name": tc.name, "args": tc.arguments}})
            if parts:
                contents.append({"role": "model", "parts": parts})
            continue

        # user
        parts = []
        if msg.content:
            parts.append({"text": msg.content})
        for img in msg.images:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": img.mime_type,
                        "data": img.data_b64,
                    }
                }
            )
        if not parts:
            parts.append({"text": ""})
        contents.append({"role": "user", "parts": parts})

    system_instruction = (
        {"parts": [{"text": "\n\n".join(system_texts)}]} if system_texts else None
    )
    return system_instruction, contents


class LLMProviderClient(ABC):
    @abstractmethod
    def stream_text(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
    ) -> AsyncIterator[str]:
        """Yield incremental text tokens from SSE streaming endpoint."""

    @abstractmethod
    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        """Non-streaming completion supporting optional Function Calling."""


class OpenAICompatibleProvider(LLMProviderClient):
    """Native httpx provider for DeepSeek-V3 and any OpenAI-compatible `/chat/completions` API."""

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def _endpoint(self, base_url: str) -> str:
        clean = base_url.rstrip("/")
        if clean.endswith("/chat/completions"):
            return clean
        return f"{clean}/chat/completions"

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

    async def stream_text(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
    ) -> AsyncIterator[str]:
        body: dict[str, Any] = {
            "model": target.model,
            "messages": _openai_messages_payload(messages),
            "temperature": target.temperature,
            "max_tokens": target.max_tokens,
            "stream": True,
        }
        url = self._endpoint(target.base_url)
        headers = self._headers(target.api_key)

        async def _iterate(client: httpx.AsyncClient) -> AsyncIterator[str]:
            async with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code >= 400:
                    err_body = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                    raise ProviderError(
                        f"{target.provider} HTTP {resp.status_code}: {err_body}"
                    )
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw:
                        continue
                    if raw == "[DONE]":
                        break
                    try:
                        chunk = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if isinstance(text, str) and text:
                        yield text

        if self._client is not None:
            async for token in _iterate(self._client):
                yield token
        else:
            async with _make_async_http_client(target.base_url, target.timeout_sec) as owned:
                async for token in _iterate(owned):
                    yield token

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        body: dict[str, Any] = {
            "model": target.model,
            "messages": _openai_messages_payload(messages),
            "temperature": target.temperature,
            "max_tokens": target.max_tokens,
            "stream": False,
        }
        if tools:
            body["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]
            body["tool_choice"] = "auto"

        url = self._endpoint(target.base_url)
        headers = {
            "Authorization": f"Bearer {target.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        async def _call(client: httpx.AsyncClient) -> CompletionResult:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                raise ProviderError(
                    f"{target.provider} HTTP {resp.status_code}: {resp.text[:300]}"
                )
            data = resp.json()
            choices = data.get("choices") or []
            if not choices:
                raise ProviderError(f"{target.provider} returned empty choices")
            msg = choices[0].get("message") or {}
            content = msg.get("content") or ""
            tool_calls: list[ToolCall] = []
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                raw_args = fn.get("arguments") or "{}"
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    parsed_args = {}
                if not isinstance(parsed_args, dict):
                    parsed_args = {}
                tool_calls.append(
                    ToolCall(
                        id=str(tc.get("id") or f"call_{uuid.uuid4().hex[:8]}"),
                        name=str(fn.get("name") or ""),
                        arguments=parsed_args,
                    )
                )
            return CompletionResult(
                text=str(content),
                tool_calls=tool_calls,
                provider=target.provider,
                model=target.model,
            )

        if self._client is not None:
            return await _call(self._client)
        async with _make_async_http_client(target.base_url, target.timeout_sec) as owned:
            return await _call(owned)


class GeminiProvider(LLMProviderClient):
    """Native httpx provider for Google Gemini `v1beta` REST & SSE APIs."""

    def __init__(self, *, client: httpx.AsyncClient | None = None) -> None:
        self._client = client

    def _build_body(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> dict[str, Any]:
        sys_inst, contents = _gemini_contents_payload(messages)
        body: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": target.temperature,
                "maxOutputTokens": target.max_tokens,
            },
        }
        if sys_inst is not None:
            body["systemInstruction"] = sys_inst
        if tools:
            body["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": t.name,
                            "description": t.description,
                            "parameters": _strip_additional_properties(t.parameters),
                        }
                        for t in tools
                    ]
                }
            ]
        return body

    def _headers(self, api_key: str, *, sse: bool) -> dict[str, str]:
        return {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if sse else "application/json",
        }

    def _endpoint(self, target: ProviderTarget, *, stream: bool) -> str:
        base = target.base_url.rstrip("/")
        action = "streamGenerateContent?alt=sse" if stream else "generateContent"
        return f"{base}/models/{target.model}:{action}"

    async def stream_text(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
    ) -> AsyncIterator[str]:
        body = self._build_body(target, messages)
        url = self._endpoint(target, stream=True)
        headers = self._headers(target.api_key, sse=True)

        async def _iterate(client: httpx.AsyncClient) -> AsyncIterator[str]:
            async with client.stream("POST", url, headers=headers, json=body) as resp:
                if resp.status_code >= 400:
                    err_body = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                    raise ProviderError(
                        f"{target.provider} HTTP {resp.status_code}: {err_body}"
                    )
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue
                    try:
                        chunk = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    candidates = chunk.get("candidates") or []
                    if not candidates:
                        continue
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    for part in parts:
                        text = part.get("text")
                        if isinstance(text, str) and text:
                            yield text

        if self._client is not None:
            async for token in _iterate(self._client):
                yield token
        else:
            async with _make_async_http_client(target.base_url, target.timeout_sec) as owned:
                async for token in _iterate(owned):
                    yield token

    async def complete(
        self,
        target: ProviderTarget,
        messages: list[ChatMessage],
        *,
        tools: list[ToolDefinition] | None = None,
    ) -> CompletionResult:
        body = self._build_body(target, messages, tools=tools)
        url = self._endpoint(target, stream=False)
        headers = self._headers(target.api_key, sse=False)

        async def _call(client: httpx.AsyncClient) -> CompletionResult:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code >= 400:
                raise ProviderError(
                    f"{target.provider} HTTP {resp.status_code}: {resp.text[:300]}"
                )
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                raise ProviderError(f"{target.provider} returned empty candidates")
            parts = (candidates[0].get("content") or {}).get("parts") or []
            texts: list[str] = []
            tool_calls: list[ToolCall] = []
            for part in parts:
                if isinstance(part.get("text"), str):
                    texts.append(part["text"])
                fc = part.get("functionCall")
                if isinstance(fc, dict) and fc.get("name"):
                    args = fc.get("args")
                    tool_calls.append(
                        ToolCall(
                            id=f"call_{uuid.uuid4().hex[:8]}",
                            name=str(fc["name"]),
                            arguments=args if isinstance(args, dict) else {},
                        )
                    )
            return CompletionResult(
                text="".join(texts),
                tool_calls=tool_calls,
                provider=target.provider,
                model=target.model,
            )

        if self._client is not None:
            return await _call(self._client)
        async with _make_async_http_client(target.base_url, target.timeout_sec) as owned:
            return await _call(owned)
