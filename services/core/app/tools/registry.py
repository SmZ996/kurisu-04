"""ToolRegistry factory wiring real Todo persistence & Pomodoro timer into Slot D."""

from __future__ import annotations

import datetime
import json
from typing import Any

from app.config import RuntimeConfigStore
from app.router.tools import ToolRegistry
from app.router.types import ToolDefinition
from app.tools.pomodoro import PomodoroManager
from app.tools.todos import TodoStore


def build_productivity_tool_registry(
    config: RuntimeConfigStore,
    *,
    todo_store: TodoStore | None = None,
    pomodoro_manager: PomodoroManager | None = None,
) -> ToolRegistry:
    """Create the full Phase 4 Slot D ToolRegistry (time, status, todos, pomodoro)."""
    todos = todo_store or TodoStore()
    pomodoro = pomodoro_manager or PomodoroManager()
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
            name="todo_list",
            description="列出持久化待办事项清单。",
            parameters={
                "type": "object",
                "properties": {
                    "include_completed": {
                        "type": "boolean",
                        "description": "是否包含已完成的待办，默认 true。",
                    }
                },
                "additionalProperties": False,
            },
        ),
        lambda args: json.dumps(
            {
                "items": todos.list_todos(
                    include_completed=bool(args.get("include_completed", True))
                )
            },
            ensure_ascii=False,
        ),
    )

    registry.register(
        ToolDefinition(
            name="todo_add",
            description="新增一条待办事项并持久化到本地 JSON。",
            parameters={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "待办事项标题。"},
                    "due": {"type": "string", "description": "可选截止时间或备注。"},
                },
                "required": ["title"],
                "additionalProperties": False,
            },
        ),
        lambda args: json.dumps(
            todos.add_todo(str(args.get("title", "")), due=args.get("due")),
            ensure_ascii=False,
        ),
    )

    def _complete(args: dict[str, Any]) -> str:
        target = str(args.get("target") or args.get("id") or args.get("title") or "")
        updated = todos.complete_todo(target)
        if updated is None:
            return json.dumps({"ok": False, "error": f"未找到待办：{target}"}, ensure_ascii=False)
        return json.dumps({"ok": True, "item": updated}, ensure_ascii=False)

    registry.register(
        ToolDefinition(
            name="todo_complete",
            description="将指定待办事项标记为已完成（支持 ID 或标题关键字）。",
            parameters={
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "待办 ID 或标题关键字。"}
                },
                "required": ["target"],
                "additionalProperties": False,
            },
        ),
        _complete,
    )

    def _delete(args: dict[str, Any]) -> str:
        target = str(args.get("target") or args.get("id") or args.get("title") or "")
        removed = todos.delete_todo(target)
        if removed is None:
            return json.dumps({"ok": False, "error": f"未找到待办：{target}"}, ensure_ascii=False)
        return json.dumps({"ok": True, "removed": removed}, ensure_ascii=False)

    registry.register(
        ToolDefinition(
            name="todo_delete",
            description="删除一条待办事项（支持 ID 或标题关键字）。",
            parameters={
                "type": "object",
                "properties": {
                    "target": {"type": "string", "description": "待办 ID 或标题关键字。"}
                },
                "required": ["target"],
                "additionalProperties": False,
            },
        ),
        _delete,
    )

    registry.register(
        ToolDefinition(
            name="timer_start",
            description="启动一个番茄钟或倒计时提醒（到期后红莉栖会主动提醒）。",
            parameters={
                "type": "object",
                "properties": {
                    "minutes": {"type": "number", "description": "倒计时分钟数，默认 25。"},
                    "label": {"type": "string", "description": "提醒事项标签。"},
                },
                "additionalProperties": False,
            },
        ),
        lambda args: json.dumps(
            pomodoro.start(
                minutes=float(args.get("minutes", 25.0)),
                label=str(args.get("label") or "专注番茄钟"),
            ),
            ensure_ascii=False,
        ),
    )

    registry.register(
        ToolDefinition(
            name="timer_status",
            description="查询当前番茄钟/倒计时剩余时间与状态。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(pomodoro.status(), ensure_ascii=False),
    )

    registry.register(
        ToolDefinition(
            name="timer_cancel",
            description="取消当前正在进行的番茄钟/倒计时。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(pomodoro.cancel(), ensure_ascii=False),
    )

    return registry
