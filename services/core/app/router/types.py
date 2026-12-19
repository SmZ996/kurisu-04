"""Shared data types and extension interfaces for the 5-slot model router."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ImagePart:
    mime_type: str
    data_b64: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ChatMessage:
    role: Role
    content: str = ""
    images: list[ImagePart] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ProviderTarget:
    """One concrete (provider, model) candidate inside a slot's fallback chain."""

    slot: str
    provider: str
    kind: str  # "openai_compatible" | "gemini"
    base_url: str
    model: str
    api_key: str
    temperature: float = 0.7
    max_tokens: int = 512
    timeout_sec: float = 20.0


@dataclass(frozen=True)
class CompletionResult:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    provider: str = ""
    model: str = ""


class MemoryContextProvider(ABC):
    """Extension hook for WP-2.2 four-layer memory engine (Top-K episodes/facts + profile)."""

    @abstractmethod
    async def build_context(self, query: str) -> str:
        """Return compact plain-text memory context relevant to `query` (or empty string)."""

    async def record_turn(self, user_text: str, assistant_text: str, *, channel: str) -> None:
        """Optional hook to append completed dialog turn into short-term working memory."""
        return None


class NullMemoryContextProvider(MemoryContextProvider):
    """Default no-op memory provider used before WP-2.2 is mounted."""

    async def build_context(self, query: str) -> str:
        return ""
