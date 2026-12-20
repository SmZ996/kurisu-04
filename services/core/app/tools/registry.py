"""ToolRegistry factory wiring real Todo persistence & Pomodoro timer into Slot D."""

from __future__ import annotations

import datetime
import json
from typing import Any

from app.config import RuntimeConfigStore
from app.notebook.store import NotebookStore
from app.router.tools import ToolRegistry
from app.router.types import ToolDefinition
from app.tools.approval import ToolApprovalGate
from app.tools.pomodoro import PomodoroManager
from app.tools.practical import (
    CondenseFn,
    inspect_system_status,
    organize_directory_files,
    read_clipboard_text,
    read_local_document,
    save_markdown_note,
    web_search_and_read,
)
from app.tools.task_runner import BackgroundTaskRunner, TaskResult
from app.tools.todos import TodoStore


def build_productivity_tool_registry(
    config: RuntimeConfigStore,
    *,
    todo_store: TodoStore | None = None,
    pomodoro_manager: PomodoroManager | None = None,
    notebook_store: NotebookStore | None = None,
    task_runner: BackgroundTaskRunner | None = None,
    approval_gate: ToolApprovalGate | None = None,
    condense_fn: CondenseFn | None = None,
) -> ToolRegistry:
    """Create the full Phase 6 Slot D ToolRegistry (sync fast tools + async background jobs)."""
    todos = todo_store or TodoStore()
    pomodoro = pomodoro_manager or PomodoroManager()
    notebook = notebook_store or NotebookStore()
    tasks = task_runner or BackgroundTaskRunner(notebook)
    approval = approval_gate or ToolApprovalGate(config)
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

    # ------------------------------------------------------------------
    # v2.0 Phase 6: Fast read-only tools (system status / clipboard)
    # ------------------------------------------------------------------

    registry.register(
        ToolDefinition(
            name="inspect_system_status",
            description="查询本机 CPU 核心数、内存占用、磁盘剩余空间与 NVIDIA 显卡显存/利用率。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(inspect_system_status(), ensure_ascii=False),
    )

    registry.register(
        ToolDefinition(
            name="read_clipboard_text",
            description="读取当前 Windows 剪贴板中的纯文本（用于翻译、润色或总结）。",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        lambda _args: json.dumps(
            {"text": read_clipboard_text()[:12000]},
            ensure_ascii=False,
        ),
    )

    # ------------------------------------------------------------------
    # v2.0 Phase 6: Async background tasks & [F8/F9] gated write tools
    # ------------------------------------------------------------------

    def _submit_web_research(args: dict[str, Any]) -> str:
        query = str(args.get("query_or_url") or args.get("query") or args.get("url") or "").strip()
        if not query:
            return json.dumps({"ok": False, "error": "缺少搜索关键词或 URL"}, ensure_ascii=False)

        async def _job(progress) -> TaskResult:
            res = await web_search_and_read(
                query,
                config,
                max_results=int(args.get("max_results", 3)),
                condense_fn=condense_fn,
                on_progress=progress,
            )
            art = notebook.save_artifact(
                title=res["title"],
                kind=res["kind"],
                markdown_content=res["markdown"],
                source_ref=res["source_ref"],
            )
            return TaskResult(
                summary=res["summary"],
                artifact=art,
                status="completed",
                progress_text=f"已完成，整理了 {res['page_count']} 篇参考来源",
            )

        rec = tasks.submit(
            title=f"联网检索：{query[:36]}",
            tool_name="web_search_and_read",
            coro_factory=_job,
            initial_progress="正在准备联网检索…",
        )
        return json.dumps(
            {
                "ok": True,
                "mode": "background",
                "task_id": rec.task_id,
                "note": "已转入后台检索并会保存为实验简报，完成后主动汇报。请先简短自然地告诉用户你去后台查了。",
            },
            ensure_ascii=False,
        )

    registry.register(
        ToolDefinition(
            name="web_search_and_read",
            description="后台联网搜索关键词或抓取指定 URL 网页正文，生成 Markdown 简报存入实验笔记。",
            parameters={
                "type": "object",
                "properties": {
                    "query_or_url": {"type": "string", "description": "搜索关键词或完整 http/https 链接。"},
                    "max_results": {"type": "integer", "description": "最多抓取结果数，默认 3。"},
                },
                "required": ["query_or_url"],
                "additionalProperties": False,
            },
        ),
        _submit_web_research,
    )

    def _submit_doc_read(args: dict[str, Any]) -> str:
        file_path = str(args.get("file_path") or args.get("path") or "").strip()
        if not file_path:
            return json.dumps({"ok": False, "error": "缺少本地文件路径 file_path"}, ensure_ascii=False)

        async def _job(progress) -> TaskResult:
            res = await read_local_document(
                file_path,
                max_pages=int(args.get("max_pages", 20)),
                condense_fn=condense_fn,
                on_progress=progress,
                locale=config.resolve_active_locale(),
            )
            art = notebook.save_artifact(
                title=res["title"],
                kind=res["kind"],
                markdown_content=res["markdown"],
                source_ref=res["source_ref"],
            )
            return TaskResult(
                summary=res["summary"],
                artifact=art,
                status="completed",
                progress_text="文档速读完成，已保存至实验笔记",
            )

        rec = tasks.submit(
            title=f"文档速读：{file_path.split(chr(92))[-1].split('/')[-1][:36]}",
            tool_name="read_local_document",
            coro_factory=_job,
            initial_progress="正在读取本地文档…",
        )
        return json.dumps(
            {
                "ok": True,
                "mode": "background",
                "task_id": rec.task_id,
                "note": "已转入后台速读该文档并会保存为实验笔记，请先简短接单。",
            },
            ensure_ascii=False,
        )

    registry.register(
        ToolDefinition(
            name="read_local_document",
            description="后台只读提取本地 Markdown/TXT/JSON/Log/代码/PDF 文档并浓缩要点存入实验笔记。",
            parameters={
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "本地文档绝对或相对路径。"},
                    "max_pages": {"type": "integer", "description": "PDF 最多提取页数，默认 20。"},
                },
                "required": ["file_path"],
                "additionalProperties": False,
            },
        ),
        _submit_doc_read,
    )

    def _submit_save_note(args: dict[str, Any]) -> str:
        filename = str(args.get("filename") or "").strip()
        content = str(args.get("content") or "")
        if not content.strip():
            return json.dumps({"ok": False, "error": "笔记内容不能为空"}, ensure_ascii=False)

        async def _job(progress) -> TaskResult:
            res = await save_markdown_note(
                filename,
                content,
                config,
                approval,
                on_status=progress,
            )
            if not res.get("ok"):
                return TaskResult(
                    summary=f"笔记写入已取消（{res.get('reason', '未获批准')}）。",
                    status="cancelled",
                    progress_text="未获批准，已取消写入",
                )
            art = notebook.save_artifact(
                title=f"笔记：{res['filename']}",
                kind="clipboard_note",
                markdown_content=content,
                source_ref=res["path"],
            )
            return TaskResult(
                summary=f"已经把笔记存到 {res['filename']} 里了。",
                artifact=art,
                status="completed",
                progress_text=f"已写入 {res['filename']}",
            )

        rec = tasks.submit(
            title=f"保存笔记：{filename[:30] or '新建笔记'}",
            tool_name="save_markdown_note",
            coro_factory=_job,
            initial_progress="等待写入审批…",
        )
        return json.dumps(
            {
                "ok": True,
                "mode": "background",
                "task_id": rec.task_id,
                "note": "已发出 [F8/F9] 写入确认弹窗，请简短提醒用户按 F8 批准。",
            },
            ensure_ascii=False,
        )

    registry.register(
        ToolDefinition(
            name="save_markdown_note",
            description="在受控笔记输出目录保存 Markdown 笔记（写入前会弹出 F8/F9 安全确认）。",
            parameters={
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "纯文件名（禁止包含路径或 ..）。"},
                    "content": {"type": "string", "description": "Markdown 正文内容。"},
                },
                "required": ["filename", "content"],
                "additionalProperties": False,
            },
        ),
        _submit_save_note,
    )

    def _submit_organize(args: dict[str, Any]) -> str:
        dir_path = str(args.get("dir_path") or "").strip()
        if not dir_path:
            return json.dumps({"ok": False, "error": "缺少目标目录路径 dir_path"}, ensure_ascii=False)

        async def _job(progress) -> TaskResult:
            res = await organize_directory_files(
                dir_path,
                config,
                approval,
                on_status=progress,
            )
            art = notebook.save_artifact(
                title=res["title"],
                kind=res["kind"],
                markdown_content=res["markdown"],
                source_ref=res["source_ref"],
            )
            return TaskResult(
                summary=res["summary"],
                artifact=art,
                status="completed" if res.get("ok") else "cancelled",
                progress_text=res["summary"],
            )

        rec = tasks.submit(
            title=f"目录归档：{dir_path.split(chr(92))[-1].split('/')[-1][:30]}",
            tool_name="organize_directory_files",
            coro_factory=_job,
            initial_progress="正在扫描待整理文件…",
        )
        return json.dumps(
            {
                "ok": True,
                "mode": "background",
                "task_id": rec.task_id,
                "note": "已转入后台扫描目录，动文件前会弹 [F8/F9] 让用户确认，请先简短接单。",
            },
            ensure_ascii=False,
        )

    registry.register(
        ToolDefinition(
            name="organize_directory_files",
            description="扫描指定文件夹顶层散乱文件并按类型归类移动（仅移动不删除，需 F8/F9 审批，禁止系统与工程目录）。",
            parameters={
                "type": "object",
                "properties": {
                    "dir_path": {"type": "string", "description": "要整理的目标目录路径。"}
                },
                "required": ["dir_path"],
                "additionalProperties": False,
            },
        ),
        _submit_organize,
    )

    return registry
