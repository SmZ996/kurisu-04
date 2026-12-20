"""Lazy JSON-backed persistent Todo store for Kurisu 04 (`data/kurisu_todos.json`)."""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from app.config import REPO_ROOT

DEFAULT_TODOS_PATH = REPO_ROOT / "services" / "core" / "data" / "kurisu_todos.json"


@dataclass
class TodoItem:
    id: str
    title: str
    done: bool = False
    due: str | None = None
    created_at: float = 0.0
    completed_at: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TodoStore:
    """Thread-safe lazy JSON todo list (never creates file until first mutation)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_TODOS_PATH
        self._lock = threading.RLock()
        self._items: list[TodoItem] | None = None

    def _ensure_loaded(self) -> list[TodoItem]:
        if self._items is not None:
            return self._items
        items: list[TodoItem] = []
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    for entry in raw:
                        if not isinstance(entry, dict) or not str(entry.get("title", "")).strip():
                            continue
                        items.append(
                            TodoItem(
                                id=str(entry.get("id") or f"td-{uuid.uuid4().hex[:6]}"),
                                title=str(entry["title"]).strip(),
                                done=bool(entry.get("done", False)),
                                due=str(entry["due"]).strip() if entry.get("due") else None,
                                created_at=float(entry.get("created_at", 0.0)),
                                completed_at=(
                                    float(entry["completed_at"])
                                    if entry.get("completed_at") is not None
                                    else None
                                ),
                            )
                        )
            except Exception:
                items = []
        self._items = items
        return self._items

    def _save(self) -> None:
        assert self._items is not None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [item.to_dict() for item in self._items]
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _find_index(self, items: list[TodoItem], target: str) -> int | None:
        clean = (target or "").strip()
        if not clean:
            return None
        for idx, item in enumerate(items):
            if item.id == clean:
                return idx
        low = clean.lower()
        for idx, item in enumerate(items):
            if item.title.lower() == low:
                return idx
        for idx, item in enumerate(items):
            if low in item.title.lower():
                return idx
        return None

    def list_todos(self, *, include_completed: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            items = self._ensure_loaded()
            if include_completed:
                return [item.to_dict() for item in items]
            return [item.to_dict() for item in items if not item.done]

    def add_todo(self, title: str, *, due: str | None = None) -> dict[str, Any]:
        clean_title = (title or "").strip()
        if not clean_title:
            raise ValueError("待办标题不能为空。")
        clean_due = due.strip() if isinstance(due, str) and due.strip() else None
        with self._lock:
            items = self._ensure_loaded()
            item = TodoItem(
                id=f"td-{uuid.uuid4().hex[:6]}",
                title=clean_title,
                done=False,
                due=clean_due,
                created_at=round(time.time(), 3),
            )
            items.append(item)
            self._save()
            return item.to_dict()

    def complete_todo(self, target: str) -> dict[str, Any] | None:
        return self.toggle_todo(target, done=True)

    def toggle_todo(self, target: str, *, done: bool | None = None) -> dict[str, Any] | None:
        with self._lock:
            items = self._ensure_loaded()
            idx = self._find_index(items, target)
            if idx is None:
                return None
            new_done = (not items[idx].done) if done is None else bool(done)
            items[idx].done = new_done
            items[idx].completed_at = round(time.time(), 3) if new_done else None
            self._save()
            return items[idx].to_dict()

    def delete_todo(self, target: str) -> dict[str, Any] | None:
        with self._lock:
            items = self._ensure_loaded()
            idx = self._find_index(items, target)
            if idx is None:
                return None
            removed = items.pop(idx)
            self._save()
            return removed.to_dict()
