"""Lightweight built-in local tool stubs for Slot D (Tool Planner) verification.

Full productivity tools (pomodoro/todo persistence) land in Phase 4 (WP-4.1).
"""

from __future__ import annotations

import datetime
import json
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
    registry = ToolRegistry()

    registry.register(
        ToolDefinition(
            name="get_current_time",
            description="获取当前本地日期、星期与精确时间。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(
            {
                "local_time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "weekday": datetime.datetime.now().strftime("%A"),
            },
            ensure_ascii=False,
        ),
    )

    registry.register(
        ToolDefinition(
            name="get_runtime_status",
            description="查询当前桌面助手的运行配置状态（FPS、TTS 模式、主动看屏开关）。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(config.snapshot()["runtime"], ensure_ascii=False),
    )

    registry.register(
        ToolDefinition(
            name="list_todo_placeholder",
            description="查询待办事项清单（Phase 4 前为只读占位桩）。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(
            {"items": [], "note": "待办存储将在 Phase 4 (WP-4.1) 正式接入。"},
            ensure_ascii=False,
        ),
    )

    return registry
