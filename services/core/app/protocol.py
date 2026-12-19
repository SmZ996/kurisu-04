"""Single source-of-truth WebSocket protocol models and JSON Schema validator.

Loads `shared/protocol_constants.json` and `shared/ws-protocol.schema.json` directly.
All outbound Pydantic models MUST be serialized with `exclude_none=True` so non-nullable
optional fields (`expression`, `motion`, `fps`, `id`, `ts`, etc.) are omitted rather than
emitted as `null`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Union

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

REPO_ROOT = Path(__file__).resolve().parents[3]
SHARED_DIR = REPO_ROOT / "shared"
CONSTANTS_PATH = SHARED_DIR / "protocol_constants.json"
SCHEMA_PATH = SHARED_DIR / "ws-protocol.schema.json"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


PROTOCOL_CONSTANTS: dict[str, Any] = _load_json(CONSTANTS_PATH)
WS_PROTOCOL_SCHEMA: dict[str, Any] = _load_json(SCHEMA_PATH)
WS_VALIDATOR = Draft202012Validator(WS_PROTOCOL_SCHEMA)

# Single-source-of-truth enums loaded verbatim from shared/protocol_constants.json
EXPRESSIONS: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["expressions"])
MOTIONS: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["motions"])
ASSISTANT_STATUSES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["assistant_statuses"])
PERFORM_MODES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["perform_modes"])
WINDOW_ACTIONS: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["window_actions"])
FPS_OPTIONS: tuple[int, ...] = tuple(PROTOCOL_CONSTANTS["fps_options"])
TOUCH_AREAS: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["touch_areas"])
ATTACHMENT_TYPES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["attachment_types"])
CONFIRM_CHOICES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["confirm_choices"])
TOGGLE_TARGETS: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["toggle_targets"])
TTS_MODES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["tts_modes"])
SERVER_EVENT_TYPES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["event_types"]["server_to_client"])
CLIENT_EVENT_TYPES: tuple[str, ...] = tuple(PROTOCOL_CONSTANTS["event_types"]["client_to_server"])

_EXPRESSION_SET = frozenset(EXPRESSIONS)
_MOTION_SET = frozenset(MOTIONS)
_STATUS_SET = frozenset(ASSISTANT_STATUSES)
_PERFORM_MODE_SET = frozenset(PERFORM_MODES)
_WINDOW_ACTION_SET = frozenset(WINDOW_ACTIONS)
_FPS_SET = frozenset(FPS_OPTIONS)
_TOUCH_AREA_SET = frozenset(TOUCH_AREAS)
_ATTACHMENT_TYPE_SET = frozenset(ATTACHMENT_TYPES)
_CONFIRM_CHOICE_SET = frozenset(CONFIRM_CHOICES)
_TOGGLE_TARGET_SET = frozenset(TOGGLE_TARGETS)
_TTS_MODE_SET = frozenset(TTS_MODES)


class ProtocolValidationError(ValueError):
    """Raised when a WebSocket message fails JSON parsing, JSON Schema, or Pydantic validation."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class _EnvelopeBase(_StrictModel):
    id: str | None = Field(default=None, min_length=1)
    ts: float | int | None = None

    @field_validator("ts")
    @classmethod
    def _reject_bool_ts(cls, v: Any) -> Any:
        if isinstance(v, bool):
            raise ValueError("ts must be a number, not bool")
        return v


# ---------------------------------------------------------------------------
# Backend -> Frontend messages
# ---------------------------------------------------------------------------


class AssistantStatePayload(_StrictModel):
    status: str

    @field_validator("status")
    @classmethod
    def _check_status(cls, v: str) -> str:
        if v not in _STATUS_SET:
            raise ValueError(f"Invalid status {v!r}; expected one of {ASSISTANT_STATUSES}")
        return v


class AssistantStateMessage(_EnvelopeBase):
    type: Literal["assistant.state"] = "assistant.state"
    payload: AssistantStatePayload


class AssistantPerformPayload(_StrictModel):
    utterance_id: str = Field(min_length=1)
    text_chunk: str
    expression: str | None = None
    motion: str | None = None
    mode: str = "bubble_only"
    audio_b64: str | None = None
    audio_mime: str | None = None
    mouth_envelope: list[float] | None = None
    is_final: bool | None = None

    @field_validator("expression")
    @classmethod
    def _check_expression(cls, v: str | None) -> str | None:
        if v is not None and v not in _EXPRESSION_SET:
            raise ValueError(f"Invalid expression {v!r}; expected one of {EXPRESSIONS}")
        return v

    @field_validator("motion")
    @classmethod
    def _check_motion(cls, v: str | None) -> str | None:
        if v is not None and v not in _MOTION_SET:
            raise ValueError(f"Invalid motion {v!r}; expected one of {MOTIONS}")
        return v

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, v: str) -> str:
        if v not in _PERFORM_MODE_SET:
            raise ValueError(f"Invalid mode {v!r}; expected one of {PERFORM_MODES}")
        return v

    @field_validator("mouth_envelope")
    @classmethod
    def _check_envelope(cls, v: list[float] | None) -> list[float] | None:
        if v is not None:
            for item in v:
                if isinstance(item, bool) or not (0.0 <= float(item) <= 1.0):
                    raise ValueError(f"mouth_envelope entry {item!r} out of range [0.0, 1.0]")
        return v


class AssistantPerformMessage(_EnvelopeBase):
    type: Literal["assistant.perform"] = "assistant.perform"
    payload: AssistantPerformPayload


class AssistantConfirmPromptPayload(_StrictModel):
    prompt_id: str = Field(min_length=1)
    app_name: str = Field(min_length=1)
    text: str = Field(min_length=1)
    yes_label: str = Field(min_length=1)
    no_label: str = Field(min_length=1)
    timeout_sec: int = Field(ge=1, le=120)
    default_choice: str

    @field_validator("timeout_sec", mode="before")
    @classmethod
    def _reject_bool_timeout(cls, v: Any) -> Any:
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError("timeout_sec must be an integer")
        return v

    @field_validator("default_choice")
    @classmethod
    def _check_default_choice(cls, v: str) -> str:
        if v not in _CONFIRM_CHOICE_SET:
            raise ValueError(
                f"Invalid default_choice {v!r}; expected one of {CONFIRM_CHOICES}"
            )
        return v


class AssistantConfirmPromptMessage(_EnvelopeBase):
    type: Literal["assistant.confirm_prompt"] = "assistant.confirm_prompt"
    payload: AssistantConfirmPromptPayload


class WindowControlPayload(_StrictModel):
    action: str
    fps: int | None = None

    @field_validator("action")
    @classmethod
    def _check_action(cls, v: str) -> str:
        if v not in _WINDOW_ACTION_SET:
            raise ValueError(f"Invalid action {v!r}; expected one of {WINDOW_ACTIONS}")
        return v

    @field_validator("fps", mode="before")
    @classmethod
    def _check_fps(cls, v: Any) -> Any:
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, int) or v not in _FPS_SET:
            raise ValueError(f"Invalid fps {v!r}; expected one of {FPS_OPTIONS}")
        return v

    @model_validator(mode="after")
    def _require_fps_for_set_fps(self) -> "WindowControlPayload":
        if self.action == "set_fps" and self.fps is None:
            raise ValueError("fps is required when action == 'set_fps'")
        return self


class WindowControlMessage(_EnvelopeBase):
    type: Literal["window.control"] = "window.control"
    payload: WindowControlPayload


# ---------------------------------------------------------------------------
# Frontend -> Backend messages
# ---------------------------------------------------------------------------


class UserChatAttachment(_StrictModel):
    type: str
    data: str = Field(min_length=1)
    mime_type: str | None = Field(default=None, min_length=1)
    name: str | None = Field(default=None, min_length=1)

    @field_validator("type")
    @classmethod
    def _check_type(cls, v: str) -> str:
        if v not in _ATTACHMENT_TYPE_SET:
            raise ValueError(
                f"Invalid attachment type {v!r}; expected one of {ATTACHMENT_TYPES}"
            )
        return v


class UserChatPayload(_StrictModel):
    text: str
    attachments: list[UserChatAttachment] | None = None


class UserChatMessage(_EnvelopeBase):
    type: Literal["user.chat"] = "user.chat"
    payload: UserChatPayload


class UserTouchPayload(_StrictModel):
    area: str

    @field_validator("area")
    @classmethod
    def _check_area(cls, v: str) -> str:
        if v not in _TOUCH_AREA_SET:
            raise ValueError(f"Invalid touch area {v!r}; expected one of {TOUCH_AREAS}")
        return v


class UserTouchMessage(_EnvelopeBase):
    type: Literal["user.touch"] = "user.touch"
    payload: UserTouchPayload


class UserConfirmReplyPayload(_StrictModel):
    prompt_id: str = Field(min_length=1)
    choice: str
    remember_for_app: bool

    @field_validator("choice")
    @classmethod
    def _check_choice(cls, v: str) -> str:
        if v not in _CONFIRM_CHOICE_SET:
            raise ValueError(f"Invalid choice {v!r}; expected one of {CONFIRM_CHOICES}")
        return v


class UserConfirmReplyMessage(_EnvelopeBase):
    type: Literal["user.confirm_reply"] = "user.confirm_reply"
    payload: UserConfirmReplyPayload


class SystemTogglePayload(_StrictModel):
    target: str
    value: Any

    @model_validator(mode="after")
    def _check_target_and_value(self) -> "SystemTogglePayload":
        if self.target not in _TOGGLE_TARGET_SET:
            raise ValueError(f"Invalid target {self.target!r}; expected one of {TOGGLE_TARGETS}")
        if self.target == "fps":
            if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value not in _FPS_SET:
                raise ValueError(f"Invalid fps value {self.value!r}; expected one of {FPS_OPTIONS}")
        elif self.target == "tts_mode":
            if not isinstance(self.value, str) or self.value not in _TTS_MODE_SET:
                raise ValueError(
                    f"Invalid tts_mode value {self.value!r}; expected one of {TTS_MODES}"
                )
        elif self.target == "proactive_screen":
            if not isinstance(self.value, bool):
                raise ValueError(
                    f"Invalid proactive_screen value {self.value!r}; expected boolean"
                )
        return self


class SystemToggleMessage(_EnvelopeBase):
    type: Literal["system.toggle"] = "system.toggle"
    payload: SystemTogglePayload


OutboundMessage = Union[
    AssistantStateMessage,
    AssistantPerformMessage,
    AssistantConfirmPromptMessage,
    WindowControlMessage,
]

InboundMessage = Union[
    UserChatMessage,
    UserTouchMessage,
    UserConfirmReplyMessage,
    SystemToggleMessage,
]

AnyMessage = Union[OutboundMessage, InboundMessage]

_MESSAGE_CLASS_BY_TYPE: dict[str, type[_EnvelopeBase]] = {
    "assistant.state": AssistantStateMessage,
    "assistant.perform": AssistantPerformMessage,
    "assistant.confirm_prompt": AssistantConfirmPromptMessage,
    "window.control": WindowControlMessage,
    "user.chat": UserChatMessage,
    "user.touch": UserTouchMessage,
    "user.confirm_reply": UserConfirmReplyMessage,
    "system.toggle": SystemToggleMessage,
}


def validate_raw_message(data: Any) -> None:
    """Validate a decoded JSON value against `shared/ws-protocol.schema.json`."""
    errors = sorted(WS_VALIDATOR.iter_errors(data), key=lambda err: list(err.path))
    if errors:
        first = errors[0]
        loc = ".".join(str(p) for p in first.path) or "$"
        raise ProtocolValidationError(f"Schema validation failed at {loc}: {first.message}")


def parse_message(raw: str | bytes | dict[str, Any]) -> AnyMessage:
    """Decode JSON (if needed), validate with jsonschema, and return a typed Pydantic model."""
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ProtocolValidationError(f"Invalid JSON: {exc}") from exc
    elif isinstance(raw, dict):
        data = raw
    else:
        raise ProtocolValidationError(f"Expected JSON object or string, got {type(raw).__name__}")

    validate_raw_message(data)

    msg_type = data.get("type")
    model_cls = _MESSAGE_CLASS_BY_TYPE.get(msg_type)  # type: ignore[arg-type]
    if model_cls is None:
        raise ProtocolValidationError(f"Unsupported message type: {msg_type!r}")
    try:
        return model_cls.model_validate(data)  # type: ignore[return-value]
    except ValidationError as exc:
        raise ProtocolValidationError(str(exc)) from exc


def parse_inbound_message(raw: str | bytes | dict[str, Any]) -> InboundMessage:
    """Parse and verify that the message is an allowed client -> server event."""
    msg = parse_message(raw)
    if msg.type not in CLIENT_EVENT_TYPES:
        raise ProtocolValidationError(
            f"Message type {msg.type!r} is not allowed on client -> server direction"
        )
    return msg  # type: ignore[return-value]


def parse_outbound_message(raw: str | bytes | dict[str, Any]) -> OutboundMessage:
    """Parse and verify that the message is an allowed server -> client event."""
    msg = parse_message(raw)
    if msg.type not in SERVER_EVENT_TYPES:
        raise ProtocolValidationError(
            f"Message type {msg.type!r} is not allowed on server -> client direction"
        )
    return msg  # type: ignore[return-value]


def dump_message(message: AnyMessage, *, validate: bool = True) -> dict[str, Any]:
    """Serialize a Pydantic protocol message with `exclude_none=True` and optional schema check."""
    data = message.model_dump(mode="json", exclude_none=True)
    if validate:
        validate_raw_message(data)
    return data


def serialize_outbound(message: OutboundMessage, *, validate: bool = True) -> str:
    """Serialize an outbound message to UTF-8 JSON with `exclude_none=True`."""
    if message.type not in SERVER_EVENT_TYPES:
        raise ProtocolValidationError(
            f"Message type {message.type!r} is not allowed on server -> client direction"
        )
    data = dump_message(message, validate=validate)
    return json.dumps(data, ensure_ascii=False)
