"""Dynamic MCP server manager mounting tools into Slot D with F8/F9 security gating."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import RuntimeConfigStore
from app.mcp.client import (
    MCPClientBase,
    MCPHttpClient,
    MCPStdioClient,
    MCPToolSpec,
    sanitize_server_id,
    sanitize_tool_name,
)
from app.notebook.store import NotebookStore
from app.router.tools import ToolRegistry
from app.router.types import ToolDefinition
from app.tools.approval import ToolApprovalGate
from app.tools.task_runner import BackgroundTaskRunner, TaskResult

logger = logging.getLogger("kurisu04.mcp.manager")

_KEYWORD_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{3,}|[\u4e00-\u9fff]{2,}")
_STOP_WORDS = {"the", "and", "for", "with", "from", "get", "set", "run", "tool", "mcp", "server", "返回", "获取", "使用", "用于", "工具"}


@dataclass
class _ServerRuntime:
    server_id: str
    config: dict[str, Any]
    status: str = "disconnected"  # "connected" | "disconnected" | "error"
    last_error: str = ""
    client: MCPClientBase | None = None
    tools: list[dict[str, str]] = field(default_factory=list)


class MCPManager:
    """Manages active MCP clients, dynamic `ToolRegistry` bindings & secret-free views."""

    def __init__(
        self,
        config: RuntimeConfigStore,
        tool_registry: ToolRegistry,
        notebook: NotebookStore,
        task_runner: BackgroundTaskRunner,
        approval_gate: ToolApprovalGate,
    ) -> None:
        self.config = config
        self.tool_registry = tool_registry
        self.notebook = notebook
        self.task_runner = task_runner
        self.approval_gate = approval_gate
        self._servers: dict[str, _ServerRuntime] = {}
        self._keywords: list[str] = []

    def dynamic_keywords(self) -> list[str]:
        return list(self._keywords)

    def _build_client(
        self,
        server_cfg: dict[str, Any],
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> MCPClientBase:
        transport = str(server_cfg.get("transport") or "stdio").strip().lower()
        timeout_sec = max(1.0, float(server_cfg.get("timeout_sec", 15.0) or 15.0))
        if transport == "http":
            headers = server_cfg.get("headers") if isinstance(server_cfg.get("headers"), dict) else {}
            return MCPHttpClient(
                url=str(server_cfg.get("url") or "").strip(),
                headers=headers,
                timeout_sec=timeout_sec,
                http_client=http_client,
            )
        env = server_cfg.get("env") if isinstance(server_cfg.get("env"), dict) else {}
        args = server_cfg.get("args") if isinstance(server_cfg.get("args"), list) else []
        return MCPStdioClient(
            command=str(server_cfg.get("command") or "").strip(),
            args=[str(a) for a in args],
            env=env,
            timeout_sec=timeout_sec,
        )

    def _rebuild_keywords(self) -> None:
        kws: set[str] = set()
        for rt in self._servers.values():
            if rt.status != "connected":
                continue
            blobs = [str(rt.config.get("name") or ""), rt.server_id]
            for t in rt.tools:
                blobs.append(t["name"].replace("_", " ").replace("-", " "))
                blobs.append(t["description"])
            for blob in blobs:
                for tok in _KEYWORD_TOKEN_RE.findall(blob.lower()):
                    if tok not in _STOP_WORDS:
                        kws.add(tok)
        self._keywords = sorted(kws)

    def _register_tool_spec(
        self,
        rt: _ServerRuntime,
        spec: MCPToolSpec,
        *,
        client: MCPClientBase,
    ) -> str:
        reg_name = f"mcp__{rt.server_id}__{sanitize_tool_name(spec.name)}"
        server_label = str(rt.config.get("name") or rt.server_id).strip()
        require_confirm = bool(rt.config.get("require_confirm", True))
        desc = spec.description or f"MCP 插件「{server_label}」工具 {spec.name}"
        if require_confirm:
            desc = f"[需F8/F9审批] {desc}"
        defn = ToolDefinition(
            name=reg_name,
            description=desc[:400],
            parameters=spec.input_schema,
        )

        if not require_confirm:
            async def _async_exec(args: dict[str, Any], _c=client, _tn=spec.name) -> str:
                ok, text = await _c.call_tool(_tn, args)
                return json.dumps({"ok": ok, "output": text[:8000]}, ensure_ascii=False)

            self.tool_registry.register_async(defn, _async_exec)
        else:
            def _confirm_exec(args: dict[str, Any], _c=client, _tn=spec.name, _srv=server_label, _sid=rt.server_id) -> str:
                args_preview = json.dumps(args or {}, ensure_ascii=False)[:320]

                async def _job(progress) -> TaskResult:
                    preview = (
                        f"MCP 服务：{_srv} ({_sid})\n"
                        f"拟调用工具：{_tn}\n"
                        f"参数摘要：{args_preview}\n"
                        "请按 F8 批准调用，或按 F9 驳回取消。"
                    )
                    approved, reason = await self.approval_gate.request_approval(
                        action_title=f"MCP 工具：{ _tn }",
                        preview_text=preview,
                        target_dir=None,
                        on_status=progress,
                    )
                    if not approved:
                        return TaskResult(
                            summary=f"已取消调用 MCP 工具 {_tn}（{reason}）。",
                            status="cancelled",
                            progress_text="未获批准，已取消调用",
                        )
                    await progress(f"正在调用 {_srv}/{_tn}…", "running")
                    ok, text = await _c.call_tool(_tn, args)
                    md = (
                        f"# MCP 调用结果：{_srv} / {_tn}\n\n"
                        f"- 服务 ID：`{_sid}`\n"
                        f"- 执行状态：`{'成功' if ok else '报错'}`\n\n"
                        f"## 参数\n\n```json\n{json.dumps(args or {}, ensure_ascii=False, indent=2)}\n```\n\n"
                        f"## 返回结果\n\n{text}\n"
                    )
                    art = self.notebook.save_artifact(
                        title=f"MCP：{_tn}",
                        kind="mcp_result",
                        markdown_content=md,
                        source_ref=f"mcp://{_sid}/{_tn}",
                    )
                    return TaskResult(
                        summary=f"MCP 工具「{_tn}」已完成：{text[:120]}",
                        artifact=art,
                        status="completed" if ok else "failed",
                        progress_text="调用完成" if ok else "调用返回错误",
                    )

                rec = self.task_runner.submit(
                    title=f"MCP：{_srv}/{_tn}",
                    tool_name=reg_name,
                    coro_factory=_job,
                    initial_progress="等待 [F8/F9] 审批…",
                )
                return json.dumps(
                    {
                        "ok": True,
                        "mode": "background",
                        "task_id": rec.task_id,
                        "note": "已转入后台并弹出 [F8/F9] 审批条，请先简短提醒用户确认。",
                    },
                    ensure_ascii=False,
                )

            self.tool_registry.register(defn, _confirm_exec)

        return reg_name

    async def stop(self) -> None:
        self.tool_registry.unregister_prefix("mcp__")
        for rt in list(self._servers.values()):
            if rt.client is not None:
                try:
                    await rt.client.close()
                except Exception:
                    pass
                rt.client = None
        self._keywords = []

    async def reload_from_config(self) -> None:
        await self.stop()
        self._servers.clear()
        mcp_cfg = self.config.get_mcp_config()
        global_enabled = bool(mcp_cfg.get("enabled", False))
        raw_servers = mcp_cfg.get("servers") or []
        if not isinstance(raw_servers, list):
            return

        for entry in raw_servers:
            if not isinstance(entry, dict):
                continue
            sid = sanitize_server_id(str(entry.get("id") or entry.get("name") or "server"))
            normalized_cfg = {
                **entry,
                "id": sid,
                "require_confirm": bool(entry.get("require_confirm", True)),
                "timeout_sec": max(1.0, float(entry.get("timeout_sec", 15.0) or 15.0)),
            }
            rt = _ServerRuntime(server_id=sid, config=normalized_cfg, status="disconnected")
            self._servers[sid] = rt

            if not global_enabled or not bool(normalized_cfg.get("enabled", True)):
                continue

            client = self._build_client(normalized_cfg)
            try:
                specs = await client.initialize_and_list_tools()
                rt.client = client
                rt.status = "connected"
                rt.last_error = ""
                rt.tools = []
                for spec in specs:
                    reg_name = self._register_tool_spec(rt, spec, client=client)
                    rt.tools.append(
                        {
                            "name": spec.name,
                            "registered_name": reg_name,
                            "description": spec.description,
                        }
                    )
            except Exception as exc:
                logger.warning("MCP server %s failed to connect: %s", sid, exc)
                rt.status = "error"
                rt.last_error = str(exc)[:240]
                try:
                    await client.close()
                except Exception:
                    pass

        self._rebuild_keywords()

    def settings_view(self) -> dict[str, Any]:
        """Exact locked secret-free view for `GET /api/settings/mcp` (keys ONLY, never values)."""
        mcp_cfg = self.config.get_mcp_config()
        global_enabled = bool(mcp_cfg.get("enabled", False))
        raw_servers = mcp_cfg.get("servers") or []
        out_servers: list[dict[str, Any]] = []
        total_tools = 0

        for entry in raw_servers if isinstance(raw_servers, list) else []:
            if not isinstance(entry, dict):
                continue
            sid = sanitize_server_id(str(entry.get("id") or entry.get("name") or "server"))
            rt = self._servers.get(sid)
            env_map = entry.get("env") if isinstance(entry.get("env"), dict) else {}
            hdr_map = entry.get("headers") if isinstance(entry.get("headers"), dict) else {}
            tools_list = list(rt.tools) if rt is not None else []
            total_tools += len(tools_list)
            out_servers.append(
                {
                    "id": sid,
                    "name": str(entry.get("name") or sid),
                    "enabled": bool(entry.get("enabled", True)),
                    "transport": str(entry.get("transport") or "stdio").strip().lower(),
                    "command": str(entry.get("command") or ""),
                    "args": [str(a) for a in (entry.get("args") or [])],
                    "env_keys": sorted(str(k) for k in env_map.keys() if str(k).strip()),
                    "url": str(entry.get("url") or ""),
                    "header_keys": sorted(str(k) for k in hdr_map.keys() if str(k).strip()),
                    "require_confirm": bool(entry.get("require_confirm", True)),
                    "timeout_sec": float(entry.get("timeout_sec", 15.0) or 15.0),
                    "status": rt.status if rt is not None else "disconnected",
                    "last_error": rt.last_error if rt is not None else "",
                    "tools": tools_list,
                }
            )

        return {
            "ok": True,
            "enabled": global_enabled,
            "total_tools": total_tools,
            "servers": out_servers,
        }

    async def probe_server(
        self,
        server_cfg: dict[str, Any],
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        client = self._build_client(server_cfg, http_client=http_client)
        try:
            specs = await client.initialize_and_list_tools()
            dt_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {
                "ok": True,
                "latency_ms": dt_ms,
                "tools": [{"name": s.name, "description": s.description} for s in specs],
                "detail": f"握手成功，发现 {len(specs)} 个工具（{dt_ms}ms）",
            }
        except Exception as exc:
            dt_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {
                "ok": False,
                "latency_ms": dt_ms,
                "tools": [],
                "detail": f"MCP 探活失败：{exc}",
            }
        finally:
            try:
                await client.close()
            except Exception:
                pass
