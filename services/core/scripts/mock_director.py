"""CLI mock director for testing Kurisu 04 desktop frontend and local WS gateway.

Usage examples (run from `services/core/`):
    python scripts/mock_director.py health
    python scripts/mock_director.py perform --expression soft --motion tilt --text "你好，测试一下气泡。" --stream
    python scripts/mock_director.py prompt --app "ELDEN RING" --wait 20
    python scripts/mock_director.py window --action set_fps --fps 30
    python scripts/mock_director.py state --status companion_game
    python scripts/mock_director.py repl
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

# Ensure `services/core` is importable when invoked directly via `python scripts/mock_director.py`.
CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))

from app.protocol import (  # noqa: E402
    ASSISTANT_STATUSES,
    EXPRESSIONS,
    FPS_OPTIONS,
    MOTIONS,
    WINDOW_ACTIONS,
    AssistantConfirmPromptMessage,
    AssistantConfirmPromptPayload,
    AssistantPerformMessage,
    AssistantPerformPayload,
    AssistantStateMessage,
    AssistantStatePayload,
    OutboundMessage,
    WindowControlMessage,
    WindowControlPayload,
    dump_message,
)
from app.tts.envelope import synthesize_demo_voice_wav  # noqa: E402

DEFAULT_BASE_URL = "http://127.0.0.1:18765"


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc


def broadcast_message(base_url: str, message: OutboundMessage, *, timeout: float = 10.0) -> dict[str, Any]:
    # Always serialize with exclude_none=True and validate against Draft 2020-12 schema locally first.
    body = dump_message(message, validate=True)
    url = f"{base_url.rstrip('/')}/api/director/broadcast"
    return _http_json(url, method="POST", payload=body, timeout=timeout)


def wait_for_confirm_reply(base_url: str, prompt_id: str, wait_sec: float) -> dict[str, Any]:
    encoded = urllib.parse.quote(prompt_id, safe="")
    url = f"{base_url.rstrip('/')}/api/director/confirm_replies/{encoded}?wait_sec={wait_sec}"
    return _http_json(url, method="GET", timeout=max(10.0, wait_sec + 5.0))


def split_chunks(text: str) -> list[str]:
    """Split text into lightweight streaming sentence chunks for bubble typewriter testing."""
    delimiters = set("。！？!?；;\n")
    chunks: list[str] = []
    buf: list[str] = []
    for ch in text:
        buf.append(ch)
        if ch in delimiters:
            chunk = "".join(buf)
            if chunk:
                chunks.append(chunk)
            buf = []
    if buf:
        chunks.append("".join(buf))
    return chunks or [text]


def build_perform_messages(
    *,
    text: str,
    expression: str | None = None,
    motion: str | None = None,
    mode: str = "bubble_only",
    stream: bool = False,
    voice_demo: bool = False,
    utterance_id: str | None = None,
) -> list[AssistantPerformMessage]:
    utt_id = utterance_id or _new_id("dir")
    chunks = split_chunks(text) if stream else [text]
    messages: list[AssistantPerformMessage] = []
    for idx, chunk in enumerate(chunks):
        is_last = idx == len(chunks) - 1
        frame_mode = "voice" if (voice_demo and chunk.strip()) else mode
        audio_b64: str | None = None
        audio_mime: str | None = None
        mouth_envelope: list[float] | None = None
        if voice_demo and chunk.strip():
            # Generate 1.25s clean modulated WAV + exact 30Hz mouth envelope in memory.
            duration = max(1.0, min(1.5, 1.25))
            wav_bytes, env = synthesize_demo_voice_wav(duration_sec=duration, envelope_hz=30)
            audio_b64 = base64.b64encode(wav_bytes).decode("ascii")
            audio_mime = "audio/wav"
            mouth_envelope = env
        messages.append(
            AssistantPerformMessage(
                id=_new_id("dir"),
                ts=round(time.time(), 3),
                payload=AssistantPerformPayload(
                    utterance_id=utt_id,
                    text_chunk=chunk,
                    expression=expression if idx == 0 else None,
                    motion=motion if idx == 0 else None,
                    mode=frame_mode,
                    audio_b64=audio_b64,
                    audio_mime=audio_mime,
                    mouth_envelope=mouth_envelope,
                    is_final=is_last,
                ),
            )
        )
    return messages


def cmd_health(args: argparse.Namespace) -> int:
    res = _http_json(f"{args.base_url.rstrip('/')}/health")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_state(args: argparse.Namespace) -> int:
    msg = AssistantStateMessage(
        id=_new_id("dir"),
        ts=round(time.time(), 3),
        payload=AssistantStatePayload(status=args.status),
    )
    res = broadcast_message(args.base_url, msg)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_perform(args: argparse.Namespace) -> int:
    msgs = build_perform_messages(
        text=args.text,
        expression=args.expression,
        motion=args.motion,
        mode=args.mode,
        stream=args.stream,
        voice_demo=args.voice_demo,
        utterance_id=args.utterance_id,
    )
    for idx, msg in enumerate(msgs):
        res = broadcast_message(args.base_url, msg)
        print(json.dumps(res, ensure_ascii=False))
        if args.stream and idx < len(msgs) - 1 and args.chunk_delay > 0:
            time.sleep(args.chunk_delay)
    return 0


def cmd_prompt(args: argparse.Namespace) -> int:
    prompt_id = args.prompt_id or _new_id("prompt")
    msg = AssistantConfirmPromptMessage(
        id=_new_id("dir"),
        ts=round(time.time(), 3),
        payload=AssistantConfirmPromptPayload(
            prompt_id=prompt_id,
            app_name=args.app,
            text=args.text,
            yes_label=args.yes_label,
            no_label=args.no_label,
            timeout_sec=args.timeout_sec,
            default_choice=args.default_choice,
        ),
    )
    res = broadcast_message(args.base_url, msg)
    print("SENT_CONFIRM_PROMPT:", json.dumps(res, ensure_ascii=False))
    if args.wait > 0:
        print(f"Waiting up to {args.wait}s for user.confirm_reply (prompt_id={prompt_id})...")
        reply = wait_for_confirm_reply(args.base_url, prompt_id, args.wait)
        print("CONFIRM_REPLY:", json.dumps(reply, ensure_ascii=False, indent=2))
    return 0


def cmd_window(args: argparse.Namespace) -> int:
    msg = WindowControlMessage(
        id=_new_id("dir"),
        ts=round(time.time(), 3),
        payload=WindowControlPayload(action=args.action, fps=args.fps),
    )
    res = broadcast_message(args.base_url, msg)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_repl(args: argparse.Namespace) -> int:
    print("Kurisu 04 Mock Director REPL")
    print("Commands: health | state <status> | perform <exp> <motion> <text> | prompt <app> | fps <30|60> | corner | hibernate | restore | quit")
    while True:
        try:
            line = input("director> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in ("quit", "exit"):
            break
        parts = line.split(" ", 3)
        cmd = parts[0]
        try:
            if cmd == "health":
                print(json.dumps(_http_json(f"{args.base_url.rstrip('/')}/health"), ensure_ascii=False, indent=2))
            elif cmd == "state" and len(parts) >= 2:
                msg = AssistantStateMessage(
                    id=_new_id("dir"),
                    ts=round(time.time(), 3),
                    payload=AssistantStatePayload(status=parts[1]),
                )
                print(json.dumps(broadcast_message(args.base_url, msg), ensure_ascii=False))
            elif cmd == "perform" and len(parts) >= 4:
                exp = None if parts[1] == "-" else parts[1]
                mot = None if parts[2] == "-" else parts[2]
                for m in build_perform_messages(text=parts[3], expression=exp, motion=mot, stream=True):
                    print(json.dumps(broadcast_message(args.base_url, m), ensure_ascii=False))
            elif cmd == "prompt":
                app_name = " ".join(parts[1:]) if len(parts) >= 2 else "ELDEN RING"
                pid = _new_id("prompt")
                msg = AssistantConfirmPromptMessage(
                    id=_new_id("dir"),
                    ts=round(time.time(), 3),
                    payload=AssistantConfirmPromptPayload(
                        prompt_id=pid,
                        app_name=app_name,
                        text=f"检测到 {app_name}，要在旁边一起看你玩吗？嫌挡视线我就先退下。",
                        yes_label="[F8] 一起玩",
                        no_label="[F9] 先去休息",
                        timeout_sec=20,
                        default_choice="no",
                    ),
                )
                print(json.dumps(broadcast_message(args.base_url, msg), ensure_ascii=False))
                print(json.dumps(wait_for_confirm_reply(args.base_url, pid, 20), ensure_ascii=False))
            elif cmd == "fps" and len(parts) >= 2:
                fps_val = int(parts[1])
                msg = WindowControlMessage(
                    id=_new_id("dir"),
                    ts=round(time.time(), 3),
                    payload=WindowControlPayload(action="set_fps", fps=fps_val),
                )
                print(json.dumps(broadcast_message(args.base_url, msg), ensure_ascii=False))
            elif cmd in ("corner", "hibernate", "restore"):
                action_map = {
                    "corner": "move_to_corner",
                    "hibernate": "hide_hibernate",
                    "restore": "restore_show",
                }
                msg = WindowControlMessage(
                    id=_new_id("dir"),
                    ts=round(time.time(), 3),
                    payload=WindowControlPayload(action=action_map[cmd]),
                )
                print(json.dumps(broadcast_message(args.base_url, msg), ensure_ascii=False))
            else:
                print("Unknown or incomplete command.")
        except Exception as exc:
            print(f"ERROR: {exc}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kurisu 04 local WS gateway CLI mock director.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"Gateway HTTP base URL (default: {DEFAULT_BASE_URL})")
    sub = parser.add_subparsers(dest="command", required=True)

    p_health = sub.add_parser("health", help="Inspect gateway health and runtime config.")
    p_health.set_defaults(func=cmd_health)

    p_state = sub.add_parser("state", help="Broadcast assistant.state.")
    p_state.add_argument("--status", choices=ASSISTANT_STATUSES, required=True)
    p_state.set_defaults(func=cmd_state)

    p_perf = sub.add_parser("perform", help="Broadcast assistant.perform (single or streaming chunks).")
    p_perf.add_argument("--text", required=True, help="Bubble text to send.")
    p_perf.add_argument("--expression", choices=EXPRESSIONS, default=None)
    p_perf.add_argument("--motion", choices=MOTIONS, default=None)
    p_perf.add_argument("--mode", choices=("bubble_only", "voice"), default="bubble_only")
    p_perf.add_argument("--utterance-id", default=None)
    p_perf.add_argument("--stream", action="store_true", help="Split text into sentence chunks.")
    p_perf.add_argument(
        "--voice-demo",
        action="store_true",
        help="Attach an in-memory 1.25s modulated WAV + 30Hz mouth_envelope (mode=voice).",
    )
    p_perf.add_argument("--chunk-delay", type=float, default=0.35, help="Delay between chunks when --stream is set.")
    p_perf.set_defaults(func=cmd_perform)

    p_prompt = sub.add_parser("prompt", help="Broadcast assistant.confirm_prompt and optionally await user.confirm_reply.")
    p_prompt.add_argument("--prompt-id", default=None)
    p_prompt.add_argument("--app", default="ELDEN RING")
    p_prompt.add_argument("--text", default="要在旁边一起看你玩吗？嫌挡视线我就先退下。")
    p_prompt.add_argument("--yes-label", default="[F8] 一起玩")
    p_prompt.add_argument("--no-label", default="[F9] 先去休息")
    p_prompt.add_argument("--timeout-sec", type=int, default=20)
    p_prompt.add_argument("--default-choice", choices=("yes", "no"), default="no")
    p_prompt.add_argument("--wait", type=float, default=0.0, help="Seconds to wait for user.confirm_reply.")
    p_prompt.set_defaults(func=cmd_prompt)

    p_win = sub.add_parser("window", help="Broadcast window.control.")
    p_win.add_argument("--action", choices=WINDOW_ACTIONS, required=True)
    p_win.add_argument("--fps", type=int, choices=FPS_OPTIONS, default=None)
    p_win.set_defaults(func=cmd_window)

    p_repl = sub.add_parser("repl", help="Start interactive director shell.")
    p_repl.set_defaults(func=cmd_repl)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "window" and args.action == "set_fps" and args.fps is None:
        parser.error("--fps is required when --action set_fps")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
