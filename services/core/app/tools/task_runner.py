"""Non-blocking background task runner broadcasting `tasks.snapshot` over `/ws/tasks`."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import Any

from fastapi import WebSocket

from app.notebook.store import ArtifactRecord, NotebookStore

logger = logging.getLogger("kurisu04.tools.tasks")

TASK_STATUSES = ("running", "awaiting_confirm", "completed", "cancelled", "failed")


@dataclass
class TaskResult:
    """Returned by a background coroutine factory upon completion."""

    summary: str
    artifact: ArtifactRecord | None = None
    status: str = "completed"  # "completed" | "cancelled" | "failed"
    progress_text: str = "已完成"


@dataclass
class TaskRecord:
    task_id: str
    title: str
    tool_name: str
    status: str
    progress_text: str
    created_at: float
    finished_at: float | None = None
    artifact_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


TaskCoroFactory = Callable[
    [Callable[[str, str | None], Awaitable[None]]],
    Awaitable[TaskResult],
]
TaskFinishedCallback = Callable[[TaskRecord, TaskResult], Awaitable[None]]


class BackgroundTaskRunner:
    """Decouples heavy async tasks from realtime chat & broadcasts live `/ws/tasks` snapshots."""

    def __init__(
        self,
        notebook: NotebookStore,
        *,
        on_task_finished: TaskFinishedCallback | None = None,
        max_history: int = 30,
    ) -> None:
        self.notebook = notebook
        self._on_task_finished = on_task_finished
        self._tasks: deque[TaskRecord] = deque(maxlen=max(5, int(max_history)))
        self._by_id: dict[str, TaskRecord] = {}
        self._bg_handles: set[asyncio.Task[None]] = set()
        self.connections: set[WebSocket] = set()
        self._send_lock = asyncio.Lock()

    def set_on_task_finished(self, cb: TaskFinishedCallback) -> None:
        self._on_task_finished = cb

    def snapshot_payload(self) -> dict[str, Any]:
        items = [t.to_dict() for t in reversed(self._tasks)]
        active = sum(1 for t in self._tasks if t.status in ("running", "awaiting_confirm"))
        latest = self.notebook.latest_artifact_summary()
        return {
            "type": "tasks.snapshot",
            "active_count": active,
            "tasks": items,
            "latest_artifact": latest,
        }

    async def broadcast_snapshot(self) -> None:
        payload = self.snapshot_payload()
        stale: list[WebSocket] = []
        async with self._send_lock:
            targets = list(self.connections)
            for ws in targets:
                try:
                    await ws.send_json(payload)
                except Exception:
                    stale.append(ws)
            for ws in stale:
                self.connections.discard(ws)

    async def update_progress(
        self,
        task_id: str,
        progress_text: str,
        status: str | None = None,
    ) -> None:
        rec = self._by_id.get(task_id)
        if rec is None:
            return
        rec.progress_text = (progress_text or "").strip()[:200]
        if status and status in TASK_STATUSES:
            rec.status = status
        await self.broadcast_snapshot()

    def submit(
        self,
        *,
        title: str,
        tool_name: str,
        coro_factory: TaskCoroFactory,
        initial_progress: str = "任务已启动，正在后台处理…",
    ) -> TaskRecord:
        """Schedule a non-blocking background job and immediately return its `TaskRecord`."""
        task_id = f"tsk_{uuid.uuid4().hex[:8]}"
        rec = TaskRecord(
            task_id=task_id,
            title=(title or tool_name).strip()[:100],
            tool_name=tool_name,
            status="running",
            progress_text=initial_progress,
            created_at=round(time.time(), 3),
        )
        # Keep index aligned with bounded deque.
        if len(self._tasks) == self._tasks.maxlen:
            oldest = self._tasks[0]
            self._by_id.pop(oldest.task_id, None)
        self._tasks.append(rec)
        self._by_id[task_id] = rec

        async def _progress(text: str, status: str | None = None) -> None:
            await self.update_progress(task_id, text, status=status)

        async def _runner() -> None:
            await self.broadcast_snapshot()
            try:
                result = await coro_factory(_progress)
                rec.status = result.status if result.status in TASK_STATUSES else "completed"
                rec.progress_text = (result.progress_text or result.summary or "已完成").strip()[:200]
                rec.finished_at = round(time.time(), 3)
                if result.artifact is not None:
                    rec.artifact_id = result.artifact.artifact_id
                await self.broadcast_snapshot()
                if self._on_task_finished is not None:
                    try:
                        await self._on_task_finished(rec, result)
                    except Exception as exc:
                        logger.warning("Task finished callback failed: %s", exc)
            except asyncio.CancelledError:
                rec.status = "cancelled"
                rec.progress_text = "任务已取消"
                rec.finished_at = round(time.time(), 3)
                await self.broadcast_snapshot()
            except Exception as exc:
                logger.warning("Background task %s (%s) failed: %s", task_id, tool_name, exc)
                rec.status = "failed"
                rec.progress_text = f"执行失败：{str(exc)[:140]}"
                rec.finished_at = round(time.time(), 3)
                await self.broadcast_snapshot()
                if self._on_task_finished is not None:
                    try:
                        await self._on_task_finished(
                            rec,
                            TaskResult(
                                summary=f"「{rec.title}」执行时遇到问题：{exc}",
                                status="failed",
                                progress_text=rec.progress_text,
                            ),
                        )
                    except Exception:
                        pass

        loop = asyncio.get_running_loop()
        handle = loop.create_task(_runner(), name=f"kurisu-task-{task_id}")
        self._bg_handles.add(handle)
        handle.add_done_callback(self._bg_handles.discard)
        return rec

    async def wait_all(self, *, timeout_sec: float = 5.0) -> None:
        if not self._bg_handles:
            return
        pending = list(self._bg_handles)
        await asyncio.wait_for(asyncio.gather(*pending, return_exceptions=True), timeout=timeout_sec)

    async def stop(self) -> None:
        pending = list(self._bg_handles)
        for h in pending:
            if not h.done():
                h.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._bg_handles.clear()
