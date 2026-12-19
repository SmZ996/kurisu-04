"""Local tool registry for Slot D (Tool Planner), delegating to `app.tools`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.config import RuntimeConfigStore
from app.router.types import ToolDefinition

ToolExecutor = Callable[[dict[str, Any]], str]


class ToolRegistry:
    """Minimal safe registry of local tools callable by Slot D."""

    def __init__(self) -> None:
        self._defs: dict[str, ToolDefinition] = {}
        self._executors: dict[str, ToolExecutor] = {}

    def register(self, definition: ToolDefinition, executor: ToolExecutor) -> None:
        self._defs[definition.name] = definition
        self._executors[definition.name] = executor

    def definitions(self) -> list[ToolDefinition]:
        return list(self._defs.values())

    def execute(self, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
        fn = self._executors.get(name)
        if fn is None:
            return False, f"Unknown tool: {name}"
        try:
            return True, str(fn(arguments))
        except Exception as exc:
            return False, f"Tool {name} failed: {exc}"


def build_default_tool_registry(config: RuntimeConfigStore) -> ToolRegistry:
    """Build the default Slot D ToolRegistry backed by real Todo & Pomodoro tools."""
    from app.tools.registry import build_productivity_tool_registry

    return build_productivity_tool_registry(config)
