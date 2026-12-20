"""Non-focus-stealing `[F8/F9]` write-approval gate using `tool_confirm_*` prompt IDs."""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from app.config import RuntimeConfigStore
from app.protocol import (
    AssistantConfirmPromptMessage,
    AssistantConfirmPromptPayload,
    OutboundMessage,
    UserConfirmReplyMessage,
)

logger = logging.getLogger("kurisu04.tools.approval")

TOOL_CONFIRM_PREFIX = "tool_confirm_"
BroadcastWsFn = Callable[[OutboundMessage], Awaitable[int]]


def _norm_dir_key(path: str | Path | None) -> str:
    if not path:
        return ""
    try:
        resolved = str(Path(path).resolve())
    except OSError:
        resolved = str(path)
    return os.path.normcase(os.path.normpath(resolved))


@dataclass
class _PendingApproval:
    prompt_id: str
    target_dir_key: str
    event: asyncio.Event
    approved: bool = False


class ToolApprovalGate:
    """Gates all disk-writing tool calls behind `assistant.confirm_prompt` (`F8/F9`)."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        *,
        broadcast: BroadcastWsFn | None = None,
    ) -> None:
        self.config = config
        self._broadcast = broadcast
        self._pending: dict[str, _PendingApproval] = {}
        # In-memory session-only exemption set (cleared on process restart).
        self.session_approved_dirs: set[str] = set()

    def set_broadcast(self, fn: BroadcastWsFn) -> None:
        self._broadcast = fn

    @staticmethod
    def is_tool_confirm_prompt(prompt_id: str | None) -> bool:
        return bool(prompt_id) and str(prompt_id).startswith(TOOL_CONFIRM_PREFIX)

    def requires_confirm(self, target_dir: str | Path | None = None) -> bool:
        cfg = self.config.get_tools_config()
        if not bool(cfg.get("require_confirm_for_writes", True)):
            return False
        dir_key = _norm_dir_key(target_dir)
        if dir_key and dir_key in self.session_approved_dirs:
            return False
        return True

    async def request_approval(
        self,
        *,
        action_title: str,
        preview_text: str,
        target_dir: str | Path | None = None,
        timeout_sec: int = 45,
        on_status: Callable[[str, str | None], Awaitable[None]] | None = None,
    ) -> tuple[bool, str]:
        """Broadcast `tool_confirm_*` confirm prompt and wait up to `timeout_sec`.

        Timeout or missing WS broadcaster strictly defaults to REJECT (`False`).
        """
        if not self.requires_confirm(target_dir):
            return True, "bypassed_by_policy_or_session"

        if self._broadcast is None:
            return False, "no_broadcast_channel"

        prompt_id = f"{TOOL_CONFIRM_PREFIX}{uuid.uuid4().hex[:10]}"
        dir_key = _norm_dir_key(target_dir)
        event = asyncio.Event()
        pending = _PendingApproval(
            prompt_id=prompt_id,
            target_dir_key=dir_key,
            event=event,
        )
        self._pending[prompt_id] = pending

        loc = self.config.resolve_active_locale()
        yes_label = (
            "[F8] Approve"
            if loc == "en"
            else ("[F8] 承認して実行" if loc == "ja" else "[F8] 批准执行")
        )
        no_label = (
            "[F9] Reject"
            if loc == "en"
            else ("[F9] 却下・キャンセル" if loc == "ja" else "[F9] 驳回取消")
        )
        waiting_text = (
            f"Awaiting [F8/F9] approval: {action_title}"
            if loc == "en"
            else (
                f"[F8/F9] 承認待ち：{action_title}"
                if loc == "ja"
                else f"等待 [F8/F9] 审批：{action_title}"
            )
        )

        msg = AssistantConfirmPromptMessage(
            id=f"srv-{uuid.uuid4().hex[:8]}",
            ts=round(time.time(), 3),
            payload=AssistantConfirmPromptPayload(
                prompt_id=prompt_id,
                app_name=action_title[:48],
                text=preview_text[:800],
                yes_label=yes_label,
                no_label=no_label,
                timeout_sec=max(5, min(120, int(timeout_sec))),
                default_choice="no",
            ),
        )
        try:
            if on_status is not None:
                await on_status(waiting_text, "awaiting_confirm")
            sent = await self._broadcast(msg)
            if sent <= 0:
                logger.warning("No connected desktop client to approve %s; rejecting safely", prompt_id)
                return False, "no_client_connected"
            await asyncio.wait_for(event.wait(), timeout=float(timeout_sec))
            return (True, "approved") if pending.approved else (False, "rejected_by_user")
        except asyncio.TimeoutError:
            logger.info("Tool approval %s timed out; defaulting to reject", prompt_id)
            return False, "timeout_rejected"
        finally:
            self._pending.pop(prompt_id, None)

    def resolve_reply(self, msg: UserConfirmReplyMessage) -> bool:
        """Consume `tool_confirm_*` replies exclusively (never forwarded to PerceptionService)."""
        prompt_id = msg.payload.prompt_id
        if not self.is_tool_confirm_prompt(prompt_id):
            return False
        pending = self._pending.get(prompt_id)
        if pending is None:
            return True
        pending.approved = msg.payload.choice == "yes"
        if pending.approved and msg.payload.remember_for_app and pending.target_dir_key:
            self.session_approved_dirs.add(pending.target_dir_key)
        pending.event.set()
        return True
