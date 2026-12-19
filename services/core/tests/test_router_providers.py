"""Unit tests for OpenAICompatibleProvider (DeepSeek) and GeminiProvider via httpx.MockTransport."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.router.providers import GeminiProvider, OpenAICompatibleProvider, ProviderError
from app.router.types import ChatMessage, ImagePart, ProviderTarget, ToolDefinition


def _openai_target() -> ProviderTarget:
    return ProviderTarget(
        slot="persona_replyer",
        provider="deepseek",
        kind="openai_compatible",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
        api_key="sk-test-key",
        temperature=0.8,
        max_tokens=300,
        timeout_sec=5.0,
    )


def _gemini_target() -> ProviderTarget:
    return ProviderTarget(
        slot="visual_mind",
        provider="gemini",
        kind="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        model="gemini-2.5-flash",
        api_key="gm-test-key",
        temperature=0.6,
        max_tokens=400,
        timeout_sec=5.0,
    )


def test_openai_provider_streams_sse_and_parses_tool_calls() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        body = json.loads(request.content.decode("utf-8"))
        if body.get("stream"):
            sse = (
                'data: {"choices":[{"delta":{"content":"你好，"}}]}\n\n'
                'data: {"choices":[{"delta":{"content":"红莉栖。"}}]}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

        assert body.get("tools")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "get_current_time",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OpenAICompatibleProvider(client=client)
            target = _openai_target()
            tokens = [
                tok
                async for tok in provider.stream_text(
                    target, [ChatMessage(role="user", content="hi")]
                )
            ]
            assert tokens == ["你好，", "红莉栖。"]
            assert captured["url"] == "https://api.deepseek.com/v1/chat/completions"
            assert captured["auth"] == "Bearer sk-test-key"

            result = await provider.complete(
                target,
                [ChatMessage(role="user", content="几点了？")],
                tools=[
                    ToolDefinition(
                        name="get_current_time",
                        description="get time",
                        parameters={"type": "object", "properties": {}},
                    )
                ],
            )
            assert len(result.tool_calls) == 1
            assert result.tool_calls[0].name == "get_current_time"

    asyncio.run(run())


def test_gemini_provider_inline_image_sse_and_function_call() -> None:
    captured_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-goog-api-key") == "gm-test-key"
        body = json.loads(request.content.decode("utf-8"))
        captured_bodies.append(body)

        if "streamGenerateContent" in str(request.url):
            assert "alt=sse" in str(request.url)
            sse = (
                'data: {"candidates":[{"content":{"parts":[{"text":"看到报错了，"}]}}]}\n\n'
                'data: {"candidates":[{"content":{"parts":[{"text":"第 12 行空指针。"}]}}]}\n\n'
            )
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=sse)

        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"functionCall": {"name": "get_runtime_status", "args": {}}}
                            ]
                        }
                    }
                ]
            },
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = GeminiProvider(client=client)
            target = _gemini_target()
            msg = ChatMessage(
                role="user",
                content="帮我看图",
                images=[ImagePart(mime_type="image/png", data_b64="iVBORw0KGgo=")],
            )
            tokens = [
                tok
                async for tok in provider.stream_text(
                    target, [ChatMessage(role="system", content="你是红莉栖"), msg]
                )
            ]
            assert tokens == ["看到报错了，", "第 12 行空指针。"]
            sent_parts = captured_bodies[0]["contents"][0]["parts"]
            assert any(
                p.get("inlineData") == {"mimeType": "image/png", "data": "iVBORw0KGgo="}
                for p in sent_parts
            )
            assert "systemInstruction" in captured_bodies[0]

            res = await provider.complete(
                target,
                [ChatMessage(role="user", content="状态")],
                tools=[
                    ToolDefinition(
                        name="get_runtime_status",
                        description="status",
                        parameters={"type": "object", "properties": {}},
                    )
                ],
            )
            assert len(res.tool_calls) == 1
            assert res.tool_calls[0].name == "get_runtime_status"

    asyncio.run(run())


def test_provider_raises_on_http_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized")

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = OpenAICompatibleProvider(client=client)
            with pytest.raises(ProviderError, match="HTTP 401"):
                async for _ in provider.stream_text(
                    _openai_target(), [ChatMessage(role="user", content="hi")]
                ):
                    pass

    asyncio.run(run())
