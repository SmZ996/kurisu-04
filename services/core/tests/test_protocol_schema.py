"""Regression tests for shared WebSocket JSON Schema, constants, and Pydantic exclude_none."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from app.protocol import (
    CONSTANTS_PATH,
    EXPRESSIONS,
    MOTIONS,
    PROTOCOL_CONSTANTS,
    SCHEMA_PATH,
    WS_PROTOCOL_SCHEMA,
    AssistantConfirmPromptMessage,
    AssistantConfirmPromptPayload,
    AssistantPerformMessage,
    AssistantPerformPayload,
    AssistantStateMessage,
    AssistantStatePayload,
    ProtocolValidationError,
    SystemToggleMessage,
    SystemTogglePayload,
    UserChatAttachment,
    UserChatMessage,
    UserChatPayload,
    UserConfirmReplyMessage,
    UserConfirmReplyPayload,
    UserTouchMessage,
    UserTouchPayload,
    WindowControlMessage,
    WindowControlPayload,
    dump_message,
    parse_inbound_message,
    parse_outbound_message,
    serialize_outbound,
    validate_raw_message,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
MODEL_JSON = REPO_ROOT / "assets" / "model" / "Kurisu04" / "Kurisu04.model3.json"


def test_schema_is_valid_draft_2020_12() -> None:
    Draft202012Validator.check_schema(WS_PROTOCOL_SCHEMA)
    assert WS_PROTOCOL_SCHEMA["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert SCHEMA_PATH.is_file()
    assert CONSTANTS_PATH.is_file()


def test_constants_and_schema_match_model3_json() -> None:
    model = json.loads(MODEL_JSON.read_text(encoding="utf-8"))
    refs = model["FileReferences"]

    expected_expressions = [item["Name"] for item in refs["Expressions"]]
    expected_motions = [
        Path(entry["File"]).name[: -len(".motion3.json")]
        for entries in refs["Motions"].values()
        for entry in entries
    ]

    assert list(EXPRESSIONS) == expected_expressions
    assert len(EXPRESSIONS) == 10
    assert WS_PROTOCOL_SCHEMA["$defs"]["expression"]["enum"] == expected_expressions

    assert list(MOTIONS) == expected_motions
    assert len(MOTIONS) == 26
    assert WS_PROTOCOL_SCHEMA["$defs"]["motion"]["enum"] == expected_motions
    assert set(PROTOCOL_CONSTANTS["motion_groups"].keys()) == set(refs["Motions"].keys())


@pytest.mark.parametrize(
    "sample",
    [
        {"type": "assistant.state", "payload": {"status": "idle"}},
        {
            "type": "assistant.perform",
            "payload": {
                "utterance_id": "u1",
                "text_chunk": "看你打开游戏了，",
                "expression": "soft",
                "motion": "tilt",
                "mode": "voice",
                "audio_b64": "AAAA",
                "mouth_envelope": [0.0, 0.4, 0.8],
            },
        },
        {
            "type": "assistant.perform",
            "payload": {
                "utterance_id": "u2",
                "text_chunk": "测试纯气泡",
                "expression": "thinking",
                "motion": "Consider",
                "mode": "bubble_only",
            },
        },
        {
            "type": "assistant.confirm_prompt",
            "payload": {
                "prompt_id": "p1",
                "app_name": "ELDEN RING",
                "text": "要在旁边一起看你玩吗？",
                "yes_label": "[F8] 一起玩",
                "no_label": "[F9] 先去休息",
                "timeout_sec": 20,
                "default_choice": "no",
            },
        },
        {"type": "window.control", "payload": {"action": "set_fps", "fps": 60}},
        {"type": "window.control", "payload": {"action": "hide_hibernate"}},
        {
            "type": "user.chat",
            "payload": {
                "text": "帮我看看报错",
                "attachments": [
                    {"type": "screenshot", "data": "iVBORw0KGgo=", "mime_type": "image/png"}
                ],
            },
        },
        {"type": "user.touch", "payload": {"area": "head_pat"}},
        {
            "type": "user.confirm_reply",
            "payload": {"prompt_id": "p1", "choice": "yes", "remember_for_app": False},
        },
        {"type": "system.toggle", "payload": {"target": "fps", "value": 30}},
        {"type": "system.toggle", "payload": {"target": "tts_mode", "value": "gpt_sovits"}},
        {"type": "system.toggle", "payload": {"target": "proactive_screen", "value": True}},
    ],
)
def test_phase0_valid_samples_pass_jsonschema(sample: dict) -> None:
    validate_raw_message(sample)


@pytest.mark.parametrize(
    ("label", "sample"),
    [
        (
            "hallucinated expression",
            {
                "type": "assistant.perform",
                "payload": {
                    "utterance_id": "u",
                    "text_chunk": "x",
                    "expression": "happy",
                    "mode": "bubble_only",
                },
            },
        ),
        (
            "hallucinated motion",
            {
                "type": "assistant.perform",
                "payload": {
                    "utterance_id": "u",
                    "text_chunk": "x",
                    "motion": "wave",
                    "mode": "bubble_only",
                },
            },
        ),
        (
            "wrong motion casing",
            {
                "type": "assistant.perform",
                "payload": {
                    "utterance_id": "u",
                    "text_chunk": "x",
                    "motion": "consider",
                    "mode": "bubble_only",
                },
            },
        ),
        ("set_fps missing fps", {"type": "window.control", "payload": {"action": "set_fps"}}),
        ("invalid fps value", {"type": "system.toggle", "payload": {"target": "fps", "value": 120}}),
        ("bool fps value", {"type": "system.toggle", "payload": {"target": "fps", "value": True}}),
        (
            "invalid tts_mode",
            {"type": "system.toggle", "payload": {"target": "tts_mode", "value": "azure"}},
        ),
        (
            "non-bool proactive_screen",
            {"type": "system.toggle", "payload": {"target": "proactive_screen", "value": "yes"}},
        ),
        ("extra unknown field", {"type": "user.touch", "payload": {"area": "head_pat", "extra": 1}}),
        (
            "null non-nullable expression",
            {
                "type": "assistant.perform",
                "payload": {
                    "utterance_id": "u",
                    "text_chunk": "x",
                    "expression": None,
                    "mode": "bubble_only",
                },
            },
        ),
        (
            "null non-nullable motion",
            {
                "type": "assistant.perform",
                "payload": {
                    "utterance_id": "u",
                    "text_chunk": "x",
                    "motion": None,
                    "mode": "bubble_only",
                },
            },
        ),
        (
            "null non-nullable fps",
            {"type": "window.control", "payload": {"action": "move_to_corner", "fps": None}},
        ),
        (
            "null non-nullable envelope id",
            {"type": "assistant.state", "id": None, "payload": {"status": "idle"}},
        ),
        (
            "null non-nullable envelope ts",
            {"type": "assistant.state", "ts": None, "payload": {"status": "idle"}},
        ),
    ],
)
def test_phase0_invalid_samples_rejected_by_jsonschema(label: str, sample: dict) -> None:
    with pytest.raises(ProtocolValidationError):
        validate_raw_message(sample)


def test_pydantic_outbound_serialization_excludes_none_fields() -> None:
    perf = AssistantPerformMessage(
        payload=AssistantPerformPayload(
            utterance_id="u-omit",
            text_chunk="不含可选字段",
            mode="bubble_only",
        )
    )
    raw = serialize_outbound(perf)
    decoded = json.loads(raw)
    assert "id" not in decoded
    assert "ts" not in decoded
    assert "expression" not in decoded["payload"]
    assert "motion" not in decoded["payload"]
    assert "audio_b64" not in decoded["payload"]
    assert "mouth_envelope" not in decoded["payload"]
    assert "is_final" not in decoded["payload"]
    validate_raw_message(decoded)

    win = WindowControlMessage(payload=WindowControlPayload(action="move_to_corner"))
    win_dict = dump_message(win)
    assert "fps" not in win_dict["payload"]
    assert "id" not in win_dict
    assert "ts" not in win_dict

    state = AssistantStateMessage(payload=AssistantStatePayload(status="thinking"))
    assert dump_message(state) == {"type": "assistant.state", "payload": {"status": "thinking"}}

    prompt = AssistantConfirmPromptMessage(
        payload=AssistantConfirmPromptPayload(
            prompt_id="p1",
            app_name="TestGame",
            text="要一起玩吗？",
            yes_label="[F8] 是",
            no_label="[F9] 否",
            timeout_sec=15,
            default_choice="no",
        )
    )
    prompt_dict = dump_message(prompt)
    assert "id" not in prompt_dict and "ts" not in prompt_dict


def test_direction_enforcement_and_all_inbound_models() -> None:
    inbound_models = [
        UserChatMessage(
            payload=UserChatPayload(
                text="hello",
                attachments=[UserChatAttachment(type="clipboard", data="some text")],
            )
        ),
        UserTouchMessage(payload=UserTouchPayload(area="nose_boop")),
        UserConfirmReplyMessage(
            payload=UserConfirmReplyPayload(prompt_id="p1", choice="no", remember_for_app=True)
        ),
        SystemToggleMessage(payload=SystemTogglePayload(target="proactive_screen", value=False)),
    ]
    for model in inbound_models:
        dumped = dump_message(model)
        parsed = parse_inbound_message(dumped)
        assert parsed.type == model.type
        with pytest.raises(ProtocolValidationError):
            parse_outbound_message(dumped)

    outbound = AssistantStateMessage(payload=AssistantStatePayload(status="speaking"))
    with pytest.raises(ProtocolValidationError):
        parse_inbound_message(dump_message(outbound))
