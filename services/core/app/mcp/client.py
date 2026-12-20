"""Clean-room JSON-RPC 2.0 MCP client supporting Windows-safe `stdio` and Streamable `http`.

Zero external pip dependencies: uses stdlib `asyncio.subprocess` + existing `httpx`.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import httpx

from app.tts.base import is_loopback_url

logger = logging.getLogger("kurisu04.mcp.client")

MCP_PROTOCOL_VERSION = "2024-11-05"
_SERVER_ID_RE = re.compile(r"[^a-z0-9_-]+")
_TOOL_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]+")

_SAFE_BASE_ENV_VARS = (
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOME",
    "APPDATA",
    "LOCALAPPDATA",
    "LANG",
    "LC_ALL",
)


class MCPClientError(RuntimeError):
    """Raised when MCP handshake, discovery, or tool execution fails."""


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


def sanitize_server_id(raw: str) -> str:
    cleaned = _SERVER_ID_RE.sub("_", (raw or "").strip().lower()).strip("_")
    return (cleaned or "server")[:32]


def sanitize_tool_name(raw: str) -> str:
    cleaned = _TOOL_NAME_RE.sub("_", (raw or "").strip()).strip("_")
    return (cleaned or "tool")[:48]


def normalize_input_schema(schema: Any) -> dict[str, Any]:
    """Ensure MCP tool inputSchema is compatible with OpenAI/Gemini Function Calling."""
    if not isinstance(schema, dict):
        return {"type": "object", "properties": {}}
    out = dict(schema)
    out["type"] = "object"
    if not isinstance(out.get("properties"), dict):
        out["properties"] = {}
    return out


def format_mcp_content(result: dict[str, Any]) -> tuple[bool, str]:
    """Flatten MCP `tools/call` `content` blocks into `(ok, text)`."""
    is_error = bool(result.get("isError", False))
    content = result.get("content")
    parts: list[str] = []
    if isinstance(content, list):
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text" and item.get("text") is not None:
                parts.append(str(item["text"]))
            elif item.get("text") is not None:
                parts.append(str(item["text"]))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
    elif isinstance(content, str):
        parts.append(content)
    else:
        parts.append(json.dumps(result, ensure_ascii=False))
    text = "\n".join(parts).strip() or ("MCP 工具返回错误" if is_error else "（无文本输出）")
    return (not is_error), text


def build_isolated_env(extra_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build a minimal subprocess env containing ONLY safe OS basics + explicit server env."""
    env: dict[str, str] = {}
    for key in _SAFE_BASE_ENV_VARS:
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    if isinstance(extra_env, dict):
        for k, v in extra_env.items():
            ck = str(k or "").strip()
            if ck and v is not None:
                env[ck] = str(v)
    return env


def _parse_sse_json_rpc(raw_text: str) -> dict[str, Any] | None:
    """Extract the last JSON-RPC message object from a `text/event-stream` response."""
    last_obj: dict[str, Any] | None = None
    for line in (raw_text or "").splitlines():
        stripped = line.strip()
        if not stripped.startswith("data:"):
            continue
        payload = stripped[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            obj = json.loads(payload)
            if isinstance(obj, dict):
                last_obj = obj
        except json.JSONDecodeError:
            continue
    return last_obj


class MCPClientBase(ABC):
    def __init__(self, *, timeout_sec: float = 15.0) -> None:
        self.timeout_sec = max(1.0, float(timeout_sec))
        self._next_id = 1

    def _alloc_id(self) -> int:
        req_id = self._next_id
        self._next_id += 1
        return req_id

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]: ...

    @abstractmethod
    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    async def initialize_and_list_tools(self) -> list[MCPToolSpec]:
        await self.connect()
        await self.request(
            "initialize",
            {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "kurisu-04", "version": "2.0.0"},
            },
        )
        await self.notify("notifications/initialized", {})
        res = await self.request("tools/list", {})
        raw_tools = res.get("tools") or []
        specs: list[MCPToolSpec] = []
        for item in raw_tools:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            specs.append(
                MCPToolSpec(
                    name=name,
                    description=str(item.get("description") or "").strip(),
                    input_schema=normalize_input_schema(item.get("inputSchema")),
                )
            )
        return specs

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> tuple[bool, str]:
        res = await self.request(
            "tools/call",
            {
                "name": name,
                "arguments": arguments if isinstance(arguments, dict) else {},
            },
        )
        return format_mcp_content(res)


class MCPStdioClient(MCPClientBase):
    """Windows-safe stdio JSON-RPC 2.0 MCP client (zero console flash, isolated env)."""

    def __init__(
        self,
        *,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        timeout_sec: float = 15.0,
    ) -> None:
        super().__init__(timeout_sec=timeout_sec)
        self.command = (command or "").strip()
        self.args = [str(a) for a in (args or [])]
        self.env = dict(env or {})
        self._proc: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._write_lock = asyncio.Lock()

    async def connect(self) -> None:
        if not self.command:
            raise MCPClientError("MCP stdio command 不能为空")
        resolved = shutil.which(self.command) or (
            self.command if os.path.isfile(self.command) else None
        )
        if not resolved:
            raise MCPClientError(f"找不到可执行文件：{self.command!r}（请确认已安装并在 PATH 中）")

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        self._proc = await asyncio.create_subprocess_exec(
            resolved,
            *self.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=build_isolated_env(self.env),
            creationflags=creationflags,
        )
        self._reader_task = asyncio.create_task(self._read_loop(), name="kurisu-mcp-stdio-reader")

    async def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            while True:
                line = await self._proc.stdout.readline()
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").strip()
                if not text:
                    continue
                try:
                    obj = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                req_id = obj.get("id")
                if req_id is None:
                    continue
                fut = self._pending.pop(int(req_id), None)
                if fut is None or fut.done():
                    continue
                if "error" in obj and obj["error"] is not None:
                    err = obj["error"]
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    fut.set_exception(MCPClientError(str(msg)))
                else:
                    fut.set_result(obj.get("result") if isinstance(obj.get("result"), dict) else {})
        except asyncio.CancelledError:
            return
        finally:
            for fut in list(self._pending.values()):
                if not fut.done():
                    fut.set_exception(MCPClientError("MCP stdio 进程已关闭"))
            self._pending.clear()

    async def _send_line(self, payload: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise MCPClientError("MCP stdio 进程未连接")
        raw = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
        async with self._write_lock:
            self._proc.stdin.write(raw)
            await self._proc.stdin.drain()

    async def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._alloc_id()
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[req_id] = fut
        await self._send_line(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": method,
                "params": params or {},
            }
        )
        try:
            return await asyncio.wait_for(fut, timeout=self.timeout_sec)
        except asyncio.TimeoutError as exc:
            self._pending.pop(req_id, None)
            raise MCPClientError(f"MCP 请求超时 ({method}, {self.timeout_sec:.1f}s)") from exc

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        await self._send_line(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params or {},
            }
        )

    async def close(self) -> None:
        proc = self._proc
        self._proc = None
        if self._reader_task is not None and not self._reader_task.done():
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):
                pass
        self._reader_task = None

        if proc is not None and proc.stdin is not None:
            try:
                proc.stdin.close()
                if hasattr(proc.stdin, "wait_closed"):
                    await asyncio.wait_for(proc.stdin.wait_closed(), timeout=0.5)
            except Exception:
                pass

        if proc is not None and proc.returncode is None:
            if sys.platform == "win32" and proc.pid:
                # Kill entire child tree (e.g. `npx.cmd -> cmd.exe -> node.exe`) silently with zero console flash
                creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                try:
                    killer = await asyncio.create_subprocess_exec(
                        "taskkill",
                        "/F",
                        "/T",
                        "/PID",
                        str(proc.pid),
                        stdout=asyncio.subprocess.DEVNULL,
                        stderr=asyncio.subprocess.DEVNULL,
                        creationflags=creationflags,
                    )
                    await asyncio.wait_for(killer.wait(), timeout=2.5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=1.5)
                except Exception:
                    pass
            else:
                try:
                    proc.terminate()
                except ProcessLookupError:
                    pass
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except (asyncio.TimeoutError, Exception):
                    try:
                        proc.kill()
                        await asyncio.wait_for(proc.wait(), timeout=1.0)
                    except Exception:
                        pass

        if proc is not None:
            # Explicitly close underlying Proactor subprocess & pipe transports to prevent Python 3.14 GC warnings
            transport = getattr(proc, "_transport", None)
            if transport is not None:
                try:
                    transport.close()
                except Exception:
                    pass
            await asyncio.sleep(0)


class MCPHttpClient(MCPClientBase):
    """Streamable HTTP JSON-RPC 2.0 MCP client supporting JSON and SSE responses."""

    def __init__(
        self,
        *,
        url: str,
        headers: dict[str, str] | None = None,
        timeout_sec: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(timeout_sec=timeout_sec)
        self.url = (url or "").strip()
        self.headers = {str(k): str(v) for k, v in (headers or {}).items() if str(k).strip()}
        self._injected_client = http_client
        self._client: httpx.AsyncClient | None = None
        self._session_id: str | None = None

    async def connect(self) -> None:
        if not self.url.startswith(("http://", "https://")):
            raise MCPClientError(f"MCP HTTP URL 必须以 http:// 或 https:// 开头：{self.url!r}")
        if self._injected_client is not None:
            self._client = self._injected_client
        else:
            self._client = httpx.AsyncClient(
                timeout=self.timeout_sec,
                trust_env=not is_loopback_url(self.url),
            )

    def _build_headers(self) -> dict[str, str]:
        hdrs = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **self.headers,
        }
        if self._session_id:
            hdrs["Mcp-Session-Id"] = self._session_id
        return hdrs

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        if self._client is None:
            raise MCPClientError("MCP HTTP 客户端尚未连接")
        resp = await self._client.post(self.url, headers=self._build_headers(), json=payload)
        sid = resp.headers.get("mcp-session-id") or resp.headers.get("Mcp-Session-Id")
        if sid:
            self._session_id = sid.strip()
        return resp

    async def request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._alloc_id()
        resp = await self._post(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": method,
                "params": params or {},
            }
        )
        if resp.status_code >= 400:
            raise MCPClientError(f"MCP HTTP {resp.status_code}: {resp.text[:200]}")

        ctype = (resp.headers.get("content-type") or "").lower()
        if "text/event-stream" in ctype:
            obj = _parse_sse_json_rpc(resp.text)
            if obj is None:
                raise MCPClientError("MCP SSE 响应中未找到有效 JSON-RPC 消息")
        else:
            try:
                obj = resp.json()
            except ValueError as exc:
                raise MCPClientError(f"MCP 响应不是合法 JSON：{exc}") from exc

        if "error" in obj and obj["error"] is not None:
            err = obj["error"]
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise MCPClientError(str(msg))
        return obj.get("result") if isinstance(obj.get("result"), dict) else {}

    async def notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        resp = await self._post(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params or {},
            }
        )
        if resp.status_code >= 400:
            raise MCPClientError(f"MCP notify HTTP {resp.status_code}")

    async def close(self) -> None:
        if self._client is not None and self._injected_client is None:
            try:
                await self._client.aclose()
            except Exception:
                pass
        self._client = None
