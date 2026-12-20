"""Persistent Todo store, Pomodoro timer, ApprovalGate, BackgroundTaskRunner & practical tools."""

from app.tools.approval import TOOL_CONFIRM_PREFIX, ToolApprovalGate
from app.tools.pomodoro import PomodoroManager, TimerState
from app.tools.practical import (
    extract_html_text,
    inspect_system_status,
    is_protected_system_or_repo_dir,
    is_sensitive_secret_file,
    organize_directory_files,
    plan_directory_organization,
    read_clipboard_text,
    read_local_document,
    resolve_notes_output_dir,
    sanitize_note_filename,
    save_markdown_note,
    validate_public_http_url,
    web_search_and_read,
)
from app.tools.registry import build_productivity_tool_registry
from app.tools.task_runner import BackgroundTaskRunner, TaskRecord, TaskResult
from app.tools.todos import TodoItem, TodoStore

__all__ = [
    "BackgroundTaskRunner",
    "PomodoroManager",
    "TOOL_CONFIRM_PREFIX",
    "TaskRecord",
    "TaskResult",
    "TimerState",
    "TodoItem",
    "TodoStore",
    "ToolApprovalGate",
    "build_productivity_tool_registry",
    "extract_html_text",
    "inspect_system_status",
    "is_protected_system_or_repo_dir",
    "is_sensitive_secret_file",
    "organize_directory_files",
    "plan_directory_organization",
    "read_clipboard_text",
    "read_local_document",
    "resolve_notes_output_dir",
    "sanitize_note_filename",
    "save_markdown_note",
    "validate_public_http_url",
    "web_search_and_read",
]
