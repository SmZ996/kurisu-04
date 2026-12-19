"""Deterministic Phase 1 mock responders for standalone frontend/backend integration.

No LLM API calls and no memory database are used here (those belong to Phase 2).
"""

from __future__ import annotations

import time
import uuid

from app.protocol import (
    AssistantPerformMessage,
    AssistantPerformPayload,
    AssistantStateMessage,
    AssistantStatePayload,
    OutboundMessage,
    UserChatMessage,
    UserConfirmReplyMessage,
    UserTouchMessage,
    WindowControlMessage,
    WindowControlPayload,
)


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _now() -> float:
    return round(time.time(), 3)


def build_touch_responses(msg: UserTouchMessage) -> list[OutboundMessage]:
    area = msg.payload.area
    if area == "head_pat":
        expression, motion, text = "soft", "Pleased", "……哼，别随便摸我的头啊。不过看在你还算老实的份上。"
    elif area == "nose_boop":
        expression, motion, text = "flustered", "startle", "喂、突然戳鼻子干什么！我又不是实验室的按钮。"
    else:  # body_tap
        expression, motion, text = "annoyed", "tilt", "有话就直说，一直戳屏幕边缘是想测我的碰撞框吗？"

    return [
        AssistantPerformMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantPerformPayload(
                utterance_id=_new_id("touch"),
                text_chunk=text,
                expression=expression,
                motion=motion,
                mode="bubble_only",
                is_final=True,
            ),
        )
    ]


def build_chat_responses(msg: UserChatMessage) -> list[OutboundMessage]:
    user_text = msg.payload.text.strip()
    attach_count = len(msg.payload.attachments) if msg.payload.attachments else 0

    if attach_count > 0:
        reply = f"（Phase 1 Mock 网关已收到：{user_text!r}，附带 {attach_count} 个附件；大模型路由将在 Phase 2 接入。）"
        expression, motion = "thinking", "Consider"
    elif user_text:
        reply = f"收到：「{user_text}」。（Phase 1 本地网关 Mock 应答，暂未连接 LLM API。）"
        expression, motion = "calm", "nod"
    else:
        reply = "空消息？是快捷键按太快了吗。"
        expression, motion = "waiting", "tilt"

    return [
        AssistantStateMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantStatePayload(status="thinking"),
        ),
        AssistantPerformMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantPerformPayload(
                utterance_id=_new_id("mock"),
                text_chunk=reply,
                expression=expression,
                motion=motion,
                mode="bubble_only",
                is_final=True,
            ),
        ),
        AssistantStateMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantStatePayload(status="idle"),
        ),
    ]


def build_confirm_reply_responses(msg: UserConfirmReplyMessage) -> list[OutboundMessage]:
    if msg.payload.choice == "yes":
        return [
            AssistantStateMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantStatePayload(status="companion_game"),
            ),
            WindowControlMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=WindowControlPayload(action="move_to_corner"),
            ),
            AssistantPerformMessage(
                id=_new_id("srv"),
                ts=_now(),
                payload=AssistantPerformPayload(
                    utterance_id=_new_id("confirm"),
                    text_chunk="好，那我就退到角落陪你一起看。操作失误了我可不客气地吐槽哦。",
                    expression="pleased",
                    motion="nod",
                    mode="bubble_only",
                    is_final=True,
                ),
            ),
        ]

    return [
        AssistantPerformMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantPerformPayload(
                utterance_id=_new_id("confirm"),
                text_chunk="了解，那我先安静退下休息。结束之后再叫我回来。",
                expression="soft",
                motion="hello",
                mode="bubble_only",
                is_final=True,
            ),
        ),
        AssistantStateMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=AssistantStatePayload(status="hibernated"),
        ),
        WindowControlMessage(
            id=_new_id("srv"),
            ts=_now(),
            payload=WindowControlPayload(action="hide_hibernate"),
        ),
    ]
