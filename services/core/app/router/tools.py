"""Local tool registry for Slot D (Tool Planner), delegating to `app.tools`."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.config import RuntimeConfigStore
from app.router.types import ToolDefinition

ToolExecutor = Callable[[dict[str, Any]], str]
AsyncToolExecutor = Callable[[dict[str, Any]], Awaitable[str]]


class ToolRegistry:
    """Minimal safe registry of local & dynamic MCP tools callable by Slot D."""

    def __init__(self) -> None:
        self._defs: dict[str, ToolDefinition] = {}
        self._executors: dict[str, ToolExecutor] = {}
        self._async_executors: dict[str, AsyncToolExecutor] = {}

    def register(self, definition: ToolDefinition, executor: ToolExecutor) -> None:
        self._defs[definition.name] = definition
        self._executors[definition.name] = executor
        self._async_executors.pop(definition.name, None)

    def register_async(self, definition: ToolDefinition, executor: AsyncToolExecutor) -> None:
        self._defs[definition.name] = definition
        self._async_executors[definition.name] = executor
        self._executors.pop(definition.name, None)

    def unregister_prefix(self, prefix: str) -> int:
        names = [n for n in list(self._defs.keys()) if n.startswith(prefix)]
        for n in names:
            self._defs.pop(n, None)
            self._executors.pop(n, None)
            self._async_executors.pop(n, None)
        return len(names)

    def definitions(self) -> list[ToolDefinition]:
        return list(self._defs.values())

    def execute(self, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
        fn = self._executors.get(name)
        if fn is None:
            if name in self._async_executors:
                return False, f"Tool {name} is async-only; use execute_async"
            return False, f"Unknown tool: {name}"
        try:
            return True, str(fn(arguments))
        except Exception as exc:
            return False, f"Tool {name} failed: {exc}"

    async def execute_async(self, name: str, arguments: dict[str, Any]) -> tuple[bool, str]:
        afn = self._async_executors.get(name)
        if afn is not None:
            try:
                return True, str(await afn(arguments))
            except Exception as exc:
                return False, f"Tool {name} failed: {exc}"
        return self.execute(name, arguments)


def build_default_tool_registry(config: RuntimeConfigStore) -> ToolRegistry:
    """Build the default Slot D ToolRegistry backed by real Todo & Pomodoro tools."""
    from app.tools.registry import build_productivity_tool_registry

    return build_productivity_tool_registry(config)
