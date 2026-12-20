"""Safe practical tools (web research, local docs, system status, clipboard, notes, file org).

SECURITY INVARIANTS:
- Zero arbitrary shell execution.
- Zero permanent deletion (`unlink` / `rmtree` / `del`).
- Strict SSRF protection blocking loopback/private/link-local/metadata URLs.
- Strict path traversal protection on note filenames and protected system/repo directories.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import html as html_lib
import ipaddress
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx

from app.config import REPO_ROOT, RuntimeConfigStore
from app.tools.approval import ToolApprovalGate

CondenseFn = Callable[[str, int], Awaitable[str]]
ProgressFn = Callable[[str, str | None], Awaitable[None]]

_MAX_FETCH_BYTES = 512_000
_INVALID_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_URL_RE = re.compile(r"^https?://", re.IGNORECASE)

_TEXT_DOC_EXTS = {
    ".md", ".markdown", ".txt", ".json", ".csv", ".log", ".toml",
    ".yaml", ".yml", ".py", ".ts", ".js", ".tsx", ".jsx", ".html", ".htm", ".xml", ".ini",
}

_SENSITIVE_SECRET_FILENAMES = {
    "settings.toml",
    "persona.custom.json",
    ".env",
    ".npmrc",
    ".pypirc",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
}
_SENSITIVE_SECRET_EXTS = {".pem", ".key", ".pfx", ".p12", ".kdbx"}


def is_sensitive_secret_file(path: Path) -> str | None:
    """Block local document fast-reader from ingesting plaintext API keys or private credentials."""
    name_lower = path.name.lower()
    ext_lower = path.suffix.lower()
    if (
        name_lower in _SENSITIVE_SECRET_FILENAMES
        or name_lower.startswith(".env.")
        or ext_lower in _SENSITIVE_SECRET_EXTS
    ):
        return f"出于密钥与隐私安全保护，禁止速读敏感凭据或私有配置文件：{path.name}"
    return None

_ORGANIZE_CATEGORIES: dict[str, set[str]] = {
    "文档_Docs": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".md", ".csv", ".rtf"},
    "图片_Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico"},
    "压缩包_Archives": {".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz"},
    "安装包_Installers": {".exe", ".msi", ".msix", ".dmg", ".pkg"},
    "代码与数据_Code": {".py", ".ts", ".js", ".tsx", ".jsx", ".json", ".toml", ".yaml", ".yml", ".sql", ".log", ".xml"},
    "音视频_Media": {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".mp4", ".mkv", ".mov", ".avi"},
}

_SYSTEM_PROTECTED_PREFIXES = (
    r"c:\windows",
    r"c:\program files",
    r"c:\program files (x86)",
    r"c:\programdata",
    "/etc",
    "/usr",
    "/bin",
    "/sbin",
    "/system",
    "/library",
)


# ---------------------------------------------------------------------------
# SSRF protection & pure-Python HTML extraction
# ---------------------------------------------------------------------------

def _is_forbidden_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_http_url(url: str, *, resolve_dns: bool = True) -> str:
    """Reject non-HTTP(S), localhost, private LAN, and cloud metadata SSRF targets."""
    clean = (url or "").strip()
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"仅允许 http/https 链接，已拦截：{parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL 缺少有效主机名")
    if host == "localhost" or host.endswith(".localhost") or host == "metadata.google.internal":
        raise ValueError(f"出于安全限制，禁止访问内网或本地地址：{host}")

    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_forbidden_ip(ip_obj):
            raise ValueError(f"出于安全限制，禁止访问私有/元数据 IP：{host}")
        return clean
    except ValueError as exc:
        if "禁止访问" in str(exc):
            raise

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise ValueError(f"无法解析域名：{host} ({exc})") from exc
        for info in infos:
            addr = info[4][0]
            try:
                ip_obj = ipaddress.ip_address(addr)
                if _is_forbidden_ip(ip_obj):
                    raise ValueError(f"域名 {host} 解析到受限内网 IP ({addr})，已拦截")
            except ValueError as inner:
                if "已拦截" in str(inner):
                    raise
    return clean


class _ReadableHTMLParser(HTMLParser):
    _SKIP_TAGS = {"script", "style", "nav", "noscript", "iframe", "svg", "footer", "header"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
        elif t == "title" and self._skip_depth == 0:
            self._in_title = True
        elif t in ("p", "div", "br", "li", "h1", "h2", "h3", "h4", "tr"):
            if self._skip_depth == 0:
                self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.text_parts.append(data)


def extract_html_text(raw_html: str, *, max_chars: int = 8000) -> tuple[str, str]:
    """Strip script/style/nav and return `(title, cleaned_body_text)`."""
    parser = _ReadableHTMLParser()
    parser.feed(raw_html or "")
    title = re.sub(r"\s+", " ", html_lib.unescape("".join(parser.title_parts))).strip()
    body = html_lib.unescape("".join(parser.text_parts))
    lines = [re.sub(r"\s+", " ", line).strip() for line in body.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return title[:120], cleaned[:max_chars]


class _DDGResultParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict[str, str]] = []
        self._in_link = False
        self._cur_href = ""
        self._cur_title: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() != "a":
            return
        attr_map = dict(attrs)
        cls = (attr_map.get("class") or "").lower()
        href = attr_map.get("href") or ""
        if ("result__a" in cls or "result-link" in cls) and href:
            self._in_link = True
            self._cur_href = href
            self._cur_title = []

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "a" and self._in_link:
            self._in_link = False
            url = self._unwrap_ddg_url(self._cur_href)
            title = re.sub(r"\s+", " ", html_lib.unescape("".join(self._cur_title))).strip()
            if url and title:
                self.results.append({"title": title, "url": url})

    def handle_data(self, data: str) -> None:
        if self._in_link:
            self._cur_title.append(data)

    @staticmethod
    def _unwrap_ddg_url(href: str) -> str:
        if "uddg=" in href:
            parsed = urlparse(href)
            uddg = parse_qs(parsed.query).get("uddg")
            if uddg:
                return unquote(uddg[0])
        if href.startswith("//"):
            return "https:" + href
        return href if _URL_RE.match(href) else ""


def _parse_ddg_html(raw_html: str, *, limit: int = 3) -> list[dict[str, str]]:
    parser = _DDGResultParser()
    parser.feed(raw_html or "")
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in parser.results:
        u = item["url"]
        if u in seen:
            continue
        seen.add(u)
        out.append(item)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Tool 1: Web Search & Webpage Reading
# ---------------------------------------------------------------------------

async def web_search_and_read(
    query_or_url: str,
    config: RuntimeConfigStore,
    *,
    max_results: int = 3,
    http_client: httpx.AsyncClient | None = None,
    condense_fn: CondenseFn | None = None,
    on_progress: ProgressFn | None = None,
) -> dict[str, Any]:
    """Search web (DuckDuckGo / Tavily / Bocha) or fetch direct URL, returning Markdown report."""
    tools_cfg = config.get_tools_config()
    if not bool(tools_cfg.get("web_search_enabled", True)):
        raise ValueError("联网检索功能当前已在设置中关闭")

    target = (query_or_url or "").strip()
    if not target:
        raise ValueError("请提供搜索关键词或网页 URL")

    proxy_url = str(tools_cfg.get("proxy_url") or "").strip()
    provider = str(tools_cfg.get("search_provider") or "duckduckgo").strip().lower()
    resolve_dns = http_client is None  # Skip live DNS resolution during MockTransport tests.

    async def _send_once(client: httpx.AsyncClient, method: str, url: str, **kwargs) -> httpx.Response:
        return await client.request(method, url, **kwargs)

    async def _request(
        method: str,
        url: str,
        *,
        enforce_ssrf: bool = True,
        max_redirects: int = 5,
        **kwargs,
    ) -> httpx.Response:
        cur_method = method.upper()
        cur_url = url
        cur_kwargs = dict(kwargs)

        async def _loop_with(client: httpx.AsyncClient) -> httpx.Response:
            nonlocal cur_method, cur_url, cur_kwargs
            for _ in range(max_redirects + 1):
                if enforce_ssrf:
                    cur_url = validate_public_http_url(cur_url, resolve_dns=resolve_dns)
                resp = await _send_once(client, cur_method, cur_url, **cur_kwargs)
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = (resp.headers.get("location") or "").strip()
                    if not loc:
                        return resp
                    cur_url = urljoin(cur_url, loc)
                    if resp.status_code == 303 and cur_method != "GET":
                        cur_method = "GET"
                        cur_kwargs.pop("json", None)
                        cur_kwargs.pop("content", None)
                        cur_kwargs.pop("data", None)
                    continue
                return resp
            raise ValueError("网页重定向次数过多，已中止抓取")

        if http_client is not None:
            return await _loop_with(http_client)
        kw: dict[str, Any] = {"timeout": 12.0, "follow_redirects": False}
        if proxy_url:
            kw["proxy"] = proxy_url
            kw["trust_env"] = False
        else:
            kw["trust_env"] = True
        async with httpx.AsyncClient(**kw) as owned:
            return await _loop_with(owned)

    pages: list[dict[str, str]] = []
    is_direct_url = bool(_URL_RE.match(target))
    if is_direct_url:
        safe_url = validate_public_http_url(target, resolve_dns=resolve_dns)
        if on_progress is not None:
            await on_progress(f"正在抓取网页：{safe_url[:60]}", "running")
        resp = await _request("GET", safe_url, headers={"User-Agent": "Mozilla/5.0 Kurisu04/2.0"})
        raw_html = resp.content[:_MAX_FETCH_BYTES].decode(resp.encoding or "utf-8", errors="replace")
        title, body = extract_html_text(raw_html)
        pages.append({"title": title or safe_url, "url": safe_url, "content": body})
        report_title = f"网页速读：{title or safe_url[:40]}"
        source_ref = safe_url
    else:
        if on_progress is not None:
            await on_progress(f"正在通过 {provider} 检索：{target[:40]}", "running")
        results: list[dict[str, str]] = []
        if provider == "tavily":
            api_key = config.resolve_tools_api_key("tavily")
            if not api_key:
                raise ValueError("未配置 Tavily API Key，请改用 DuckDuckGo 或在设置中填入密钥")
            resp = await _request(
                "POST",
                "https://api.tavily.com/search",
                json={"api_key": api_key, "query": target, "max_results": max_results},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Tavily HTTP {resp.status_code}")
            for item in (resp.json().get("results") or [])[:max_results]:
                results.append(
                    {
                        "title": str(item.get("title") or ""),
                        "url": str(item.get("url") or ""),
                        "snippet": str(item.get("content") or ""),
                    }
                )
        elif provider == "bocha":
            api_key = config.resolve_tools_api_key("bocha")
            if not api_key:
                raise ValueError("未配置博查 API Key，请改用 DuckDuckGo 或在设置中填入密钥")
            resp = await _request(
                "POST",
                "https://api.bochaai.com/v1/web-search",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"query": target, "count": max_results, "summary": True},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"博查搜索 HTTP {resp.status_code}")
            web_pages = ((resp.json().get("data") or {}).get("webPages") or {}).get("value") or []
            for item in web_pages[:max_results]:
                results.append(
                    {
                        "title": str(item.get("name") or ""),
                        "url": str(item.get("url") or ""),
                        "snippet": str(item.get("summary") or item.get("snippet") or ""),
                    }
                )
        else:
            resp = await _request(
                "GET",
                "https://html.duckduckgo.com/html/",
                params={"q": target},
                headers={"User-Agent": "Mozilla/5.0 Kurisu04/2.0"},
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"DuckDuckGo HTTP {resp.status_code}")
            results = _parse_ddg_html(resp.text, limit=max_results)

        if on_progress is not None:
            await on_progress(f"正在抓取并提炼 {len(results)} 篇网页正文…", "running")

        for item in results[:max_results]:
            raw_u = item.get("url", "")
            snippet = item.get("snippet", "")
            if not raw_u:
                continue
            try:
                safe_u = validate_public_http_url(raw_u, resolve_dns=resolve_dns)
                p_resp = await _request("GET", safe_u, headers={"User-Agent": "Mozilla/5.0 Kurisu04/2.0"})
                if p_resp.status_code < 400:
                    html_txt = p_resp.content[:_MAX_FETCH_BYTES].decode(
                        p_resp.encoding or "utf-8", errors="replace"
                    )
                    p_title, p_body = extract_html_text(html_txt, max_chars=4500)
                    pages.append(
                        {
                            "title": item.get("title") or p_title or safe_u,
                            "url": safe_u,
                            "content": p_body or snippet,
                        }
                    )
                    continue
            except Exception:
                pass
            if snippet:
                pages.append({"title": item.get("title") or raw_u, "url": raw_u, "content": snippet})

        loc = config.resolve_active_locale()
        report_title = (
            f"{target[:36]} · Research Brief"
            if loc == "en"
            else (f"{target[:36]}・検索レポート" if loc == "ja" else f"{target[:36]} · 检索简报")
        )
        source_ref = f"search:{provider}:{target}"

    loc = config.resolve_active_locale()
    sections: list[str] = [f"# {report_title}", ""]
    combined_for_summary: list[str] = []
    for idx, page in enumerate(pages, start=1):
        excerpt = page["content"]
        if condense_fn is not None and len(excerpt) > 800:
            try:
                excerpt = await condense_fn(excerpt, 400)
            except Exception:
                excerpt = excerpt[:400]
        else:
            excerpt = excerpt[:800]
        empty_note = (
            "(Could not extract page body)"
            if loc == "en"
            else ("（本文を取得できませんでした）" if loc == "ja" else "（未能提取正文）")
        )
        sections.append(f"## {idx}. [{page['title']}]({page['url']})")
        sections.append(excerpt or empty_note)
        sections.append("")
        combined_for_summary.append(f"{page['title']}: {excerpt[:200]}")

    if not pages:
        sections.append(
            "No extractable public web results found."
            if loc == "en"
            else ("取得できる公開 Web 結果が見つかりませんでした。" if loc == "ja" else "未检索到可提取的公开网页结果。")
        )

    fallback_sum = (
        f"Finished searching \"{target}\", no excerpt available."
        if loc == "en"
        else (f"「{target}」を検索しましたが要約はありません。" if loc == "ja" else f"已完成「{target}」检索，暂无可用摘要。")
    )
    sep = "; " if loc == "en" else "；"
    summary = sep.join(combined_for_summary)[:240] or fallback_sum
    return {
        "title": report_title,
        "kind": "web_research",
        "markdown": "\n".join(sections).strip() + "\n",
        "source_ref": source_ref,
        "summary": summary,
        "page_count": len(pages),
    }


# ---------------------------------------------------------------------------
# Tool 2: Local Document Reading & Slot A Condensation
# ---------------------------------------------------------------------------

async def read_local_document(
    file_path: str,
    *,
    max_pages: int = 20,
    max_chars: int = 24000,
    condense_fn: CondenseFn | None = None,
    on_progress: ProgressFn | None = None,
    locale: str = "zh-CN",
) -> dict[str, Any]:
    """Read local text/markdown/code/PDF document safely (read-only) and condense via Slot A."""
    p = Path((file_path or "").strip()).expanduser()
    secret_reason = is_sensitive_secret_file(p)
    if secret_reason:
        raise ValueError(secret_reason)
    if not p.is_file():
        raise ValueError(f"未找到本地文件：{p}")
    resolved_secret = is_sensitive_secret_file(p.resolve())
    if resolved_secret:
        raise ValueError(resolved_secret)
    ext = p.suffix.lower()

    if on_progress is not None:
        await on_progress(f"正在读取文档：{p.name}", "running")

    raw_text = ""
    page_note = ""
    if ext == ".pdf":
        try:
            from pypdf import PdfReader  # type: ignore[import-not-found]

            reader = PdfReader(str(p))
            total = len(reader.pages)
            limit = min(total, max(1, int(max_pages)))
            chunks = [(reader.pages[i].extract_text() or "") for i in range(limit)]
            raw_text = "\n\n".join(chunks)
            page_note = f"（PDF 共 {total} 页，已提取前 {limit} 页）"
        except ImportError:
            raise ValueError("当前环境未安装纯 Python PDF 解析库 pypdf，请先转换为 Markdown/TXT 或安装 pypdf")
    elif ext in _TEXT_DOC_EXTS or ext == "":
        raw_bytes = p.read_bytes()
        try:
            raw_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raw_text = raw_bytes.decode("gb18030", errors="replace")
        if ext in (".html", ".htm"):
            _, raw_text = extract_html_text(raw_text, max_chars=max_chars)
    else:
        raise ValueError(f"暂不支持直接速读该文件类型：{ext}")

    raw_text = raw_text[:max_chars].strip()
    if not raw_text:
        raise ValueError(f"文档内容为空：{p.name}")

    if on_progress is not None:
        await on_progress("正在浓缩核心要点…", "running")

    if condense_fn is not None:
        try:
            summary = await condense_fn(raw_text, 600)
        except Exception:
            summary = raw_text[:600]
    else:
        summary = raw_text[:600]

    if locale == "en":
        title = f"Document Summary: {p.name}"
        markdown = (
            f"# {title}\n\n"
            f"- Source: `{p.resolve()}` {page_note}\n"
            f"- Extracted chars: {len(raw_text)}\n\n"
            f"## Key Takeaways\n\n{summary}\n\n"
            f"## Excerpt\n\n```\n{raw_text[:2000]}\n```\n"
        )
    elif locale == "ja":
        title = f"ドキュメント要約：{p.name}"
        markdown = (
            f"# {title}\n\n"
            f"- 参照元：`{p.resolve()}` {page_note}\n"
            f"- 抽出文字数：{len(raw_text)}\n\n"
            f"## 要点\n\n{summary}\n\n"
            f"## 抜粋\n\n```\n{raw_text[:2000]}\n```\n"
        )
    else:
        title = f"文档速读：{p.name}"
        markdown = (
            f"# {title}\n\n"
            f"- 来源路径：`{p.resolve()}` {page_note}\n"
            f"- 提取字符数：{len(raw_text)}\n\n"
            f"## 核心要点\n\n{summary}\n\n"
            f"## 原文摘录\n\n```\n{raw_text[:2000]}\n```\n"
        )
    return {
        "title": title,
        "kind": "doc_summary",
        "markdown": markdown,
        "source_ref": str(p.resolve()),
        "summary": summary[:220],
    }


# ---------------------------------------------------------------------------
# Tool 3: System Status Snapshot (Zero heavy deps)
# ---------------------------------------------------------------------------

def inspect_system_status() -> dict[str, Any]:
    """Read-only CPU / RAM / Disk / NVIDIA GPU health snapshot (zero window flash)."""
    cpu_count = os.cpu_count() or 1
    mem_info: dict[str, Any] = {}
    if sys.platform == "win32":
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_uint32),
                ("dwMemoryLoad", ctypes.c_uint32),
                ("ullTotalPhys", ctypes.c_uint64),
                ("ullAvailPhys", ctypes.c_uint64),
                ("ullTotalPageFile", ctypes.c_uint64),
                ("ullAvailPageFile", ctypes.c_uint64),
                ("ullTotalVirtual", ctypes.c_uint64),
                ("ullAvailVirtual", ctypes.c_uint64),
                ("ullAvailExtendedVirtual", ctypes.c_uint64),
            ]

        stat = _MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            total_gb = round(stat.ullTotalPhys / (1024**3), 2)
            avail_gb = round(stat.ullAvailPhys / (1024**3), 2)
            mem_info = {
                "total_gb": total_gb,
                "used_gb": round(total_gb - avail_gb, 2),
                "available_gb": avail_gb,
                "percent": int(stat.dwMemoryLoad),
            }

    drive_anchor = Path(REPO_ROOT.anchor or "/")
    du = shutil.disk_usage(str(drive_anchor))
    disk_info = {
        "drive": str(drive_anchor),
        "total_gb": round(du.total / (1024**3), 1),
        "free_gb": round(du.free / (1024**3), 1),
        "used_percent": round((du.used / du.total) * 100, 1) if du.total else 0.0,
    }

    gpu_info: list[dict[str, Any]] = []
    if shutil.which("nvidia-smi"):
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.used,memory.total,utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                timeout=2.5,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            ).decode("utf-8", errors="replace")
            for line in out.strip().splitlines():
                parts = [x.strip() for x in line.split(",")]
                if len(parts) >= 4:
                    gpu_info.append(
                        {
                            "name": parts[0],
                            "vram_used_mb": int(float(parts[1])),
                            "vram_total_mb": int(float(parts[2])),
                            "util_percent": int(float(parts[3])),
                        }
                    )
        except Exception:
            gpu_info = []

    return {
        "cpu_cores": cpu_count,
        "memory": mem_info,
        "disk": disk_info,
        "gpu": gpu_info,
    }


# ---------------------------------------------------------------------------
# Tool 4: Clipboard Read & Controlled Markdown Note Save
# ---------------------------------------------------------------------------

def read_clipboard_text() -> str:
    """Read plain Unicode text from Windows clipboard (safe 64-bit ctypes handles)."""
    if sys.platform != "win32":
        return ""
    CF_UNICODETEXT = 13
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            return str(ctypes.wstring_at(ptr) or "")
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def resolve_notes_output_dir(config: RuntimeConfigStore) -> Path:
    raw = str(config.get_tools_config().get("notes_output_dir") or "data/notes").strip()
    p = Path(raw).expanduser()
    if p.is_absolute():
        return p.resolve()
    return (REPO_ROOT / "services" / "core" / p).resolve()


def sanitize_note_filename(filename: str) -> str:
    """Strip path traversal/separators and force a clean `.md` filename."""
    raw = (filename or "").strip()
    if ".." in raw or "/" in raw or "\\" in raw:
        raise ValueError(f"笔记文件名不允许包含路径分隔符或 '..'：{filename!r}")
    cleaned = _INVALID_FILENAME_RE.sub("_", raw).strip(" ._")
    if not cleaned:
        cleaned = time.strftime("note_%Y%m%d_%H%M%S")
    if not cleaned.lower().endswith(".md"):
        cleaned = f"{cleaned}.md"
    return cleaned[:100]


async def save_markdown_note(
    filename: str,
    content: str,
    config: RuntimeConfigStore,
    approval_gate: ToolApprovalGate,
    *,
    notes_dir_override: Path | None = None,
    on_status: ProgressFn | None = None,
) -> dict[str, Any]:
    """Write a `.md` note strictly inside `notes_output_dir` after `[F8/F9]` approval."""
    safe_name = sanitize_note_filename(filename)
    base_dir = (notes_dir_override or resolve_notes_output_dir(config)).resolve()
    target = (base_dir / safe_name).resolve()
    if not target.is_relative_to(base_dir):
        raise ValueError("笔记路径越界，已拦截")

    loc = config.resolve_active_locale()
    if loc == "en":
        preview = (
            f"Target directory: {base_dir}\n"
            f"File to create: {safe_name}\n"
            f"Content length: {len(content)} chars\n"
            "Press F8 to approve writing, or F9 to cancel."
        )
        action_title = "Save Lab Note"
    elif loc == "ja":
        preview = (
            f"保存先ディレクトリ：{base_dir}\n"
            f"作成予定ファイル：{safe_name}\n"
            f"文字数：{len(content)} 文字\n"
            "F8 で保存を承認、F9 でキャンセルします。"
        )
        action_title = "実験ノートを保存"
    else:
        preview = (
            f"目标目录：{base_dir}\n"
            f"拟创建文件：{safe_name}\n"
            f"内容长度：{len(content)} 字符\n"
            "请按 F8 批准写入，或按 F9 取消。"
        )
        action_title = "写入实验笔记"
    approved, reason = await approval_gate.request_approval(
        action_title=action_title,
        preview_text=preview,
        target_dir=base_dir,
        on_status=on_status,
    )
    if not approved:
        return {"ok": False, "approved": False, "reason": reason, "path": None}

    base_dir.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"ok": True, "approved": True, "path": str(target), "filename": safe_name}


# ---------------------------------------------------------------------------
# Tool 5: Controlled Directory Organization (ZERO permanent delete / overwrite!)
# ---------------------------------------------------------------------------

def is_protected_system_or_repo_dir(target_dir: Path) -> str | None:
    """Block drive roots, OS system directories, and the Kurisu 04 repo itself."""
    resolved = target_dir.resolve()
    norm = str(resolved).lower().replace("/", "\\").rstrip("\\")
    # Drive root check (e.g. "c:", "e:", "/")
    if len(norm) <= 2 or resolved == Path(resolved.anchor):
        return "禁止整理磁盘根目录"
    for prefix in _SYSTEM_PROTECTED_PREFIXES:
        p_norm = prefix.replace("/", "\\").rstrip("\\")
        if norm == p_norm or norm.startswith(p_norm + "\\"):
            return f"禁止整理系统保护目录：{resolved}"
    repo_resolved = REPO_ROOT.resolve()
    if resolved == repo_resolved or resolved.is_relative_to(repo_resolved):
        return "禁止整理 Kurisu 04 本工程源码目录"
    return None


def _categorize_filename(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    for category, exts in _ORGANIZE_CATEGORIES.items():
        if ext in exts:
            return category
    return "其他_Others"


def _non_colliding_dest(dest_dir: Path, filename: str) -> Path:
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    suffix = Path(filename).suffix
    idx = 1
    while True:
        alt = dest_dir / f"{stem}_{idx}{suffix}"
        if not alt.exists():
            return alt
        idx += 1


def plan_directory_organization(target_dir: Path) -> list[dict[str, str]]:
    """Build a safe top-level move plan (skips hidden files and subdirectories)."""
    plan: list[dict[str, str]] = []
    for entry in sorted(target_dir.iterdir(), key=lambda x: x.name.lower()):
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            continue
        cat = _categorize_filename(entry.name)
        plan.append(
            {
                "name": entry.name,
                "category": cat,
                "src": str(entry),
                "dest_dir": str(target_dir / cat),
            }
        )
    return plan


async def organize_directory_files(
    dir_path: str,
    config: RuntimeConfigStore,
    approval_gate: ToolApprovalGate,
    *,
    allow_repo_for_test: bool = False,
    on_status: ProgressFn | None = None,
) -> dict[str, Any]:
    """Scan top-level files, request `[F8/F9]` approval, then safely move with `_1` collision guard."""
    target = Path((dir_path or "").strip()).expanduser().resolve()
    if not target.is_dir():
        raise ValueError(f"目标目录不存在：{target}")

    if not allow_repo_for_test:
        blocked = is_protected_system_or_repo_dir(target)
        if blocked:
            raise ValueError(blocked)

    allowed_list = config.get_tools_config().get("allowed_organize_dirs") or []
    if allowed_list:
        allowed_resolved = [Path(str(d)).expanduser().resolve() for d in allowed_list if str(d).strip()]
        if allowed_resolved and not any(target == a or target.is_relative_to(a) for a in allowed_resolved):
            raise ValueError(f"目标目录不在允许整理的白名单内：{target}")

    loc = config.resolve_active_locale()
    plan = plan_directory_organization(target)
    if not plan:
        if loc == "en":
            return {
                "ok": True,
                "approved": True,
                "moved_count": 0,
                "title": f"Organize folder: {target.name}",
                "kind": "file_organize",
                "markdown": f"# Folder Organization Report: {target.name}\n\nNo loose top-level files to sort.",
                "source_ref": str(target),
                "summary": f"No loose files needed organizing in {target.name}.",
            }
        if loc == "ja":
            return {
                "ok": True,
                "approved": True,
                "moved_count": 0,
                "title": f"フォルダ整理：{target.name}",
                "kind": "file_organize",
                "markdown": f"# フォルダ整理レポート：{target.name}\n\n直下に整理対象のファイルはありません。",
                "source_ref": str(target),
                "summary": f"{target.name} に整理対象のファイルはなかったわ。",
            }
        return {
            "ok": True,
            "approved": True,
            "moved_count": 0,
            "title": f"目录整理：{target.name}",
            "kind": "file_organize",
            "markdown": f"# 目录整理报告：{target.name}\n\n目录顶层没有需要归档的散乱文件。",
            "source_ref": str(target),
            "summary": f"{target.name} 没有需要整理的散乱文件。",
        }

    if loc == "en":
        preview_lines = [f"Target directory: {target}", f"Plan to move {len(plan)} files (move only, never delete):"]
        for item in plan[:8]:
            preview_lines.append(f"- {item['name']} → {item['category']}/")
        if len(plan) > 8:
            preview_lines.append(f"...and {len(plan) - 8} more files")
        preview_lines.append("Press F8 to approve moving, or F9 to cancel.")
        action_title = f"Organize {len(plan)} files"
    elif loc == "ja":
        preview_lines = [f"対象ディレクトリ：{target}", f"{len(plan)} 件を分類移動します（削除なし）："]
        for item in plan[:8]:
            preview_lines.append(f"- {item['name']} → {item['category']}/")
        if len(plan) > 8:
            preview_lines.append(f"…ほか {len(plan) - 8} 件")
        preview_lines.append("F8 で移動を承認、F9 でキャンセルします。")
        action_title = f"{len(plan)} 件のファイルを整理"
    else:
        preview_lines = [f"目标目录：{target}", f"拟归档 {len(plan)} 个文件（仅移动，不删除）："]
        for item in plan[:8]:
            preview_lines.append(f"- {item['name']} → {item['category']}/")
        if len(plan) > 8:
            preview_lines.append(f"…另 {len(plan) - 8} 个文件")
        preview_lines.append("请按 F8 批准移动，或按 F9 取消。")
        action_title = f"整理归档 {len(plan)} 个文件"

    approved, reason = await approval_gate.request_approval(
        action_title=action_title,
        preview_text="\n".join(preview_lines),
        target_dir=target,
        on_status=on_status,
    )
    if not approved:
        if loc == "en":
            return {
                "ok": False,
                "approved": False,
                "reason": reason,
                "moved_count": 0,
                "title": f"Folder organization cancelled: {target.name}",
                "kind": "file_organize",
                "markdown": f"# Folder Organization Cancelled\n\nReason: {reason}\nDirectory: `{target}` (no files modified)",
                "source_ref": str(target),
                "summary": f"Cancelled organizing \"{target.name}\"; nothing was modified.",
            }
        if loc == "ja":
            return {
                "ok": False,
                "approved": False,
                "reason": reason,
                "moved_count": 0,
                "title": f"フォルダ整理キャンセル：{target.name}",
                "kind": "file_organize",
                "markdown": f"# フォルダ整理キャンセル\n\n理由：{reason}\n対象：`{target}`（変更なし）",
                "source_ref": str(target),
                "summary": f"「{target.name}」の整理をキャンセルしたわ。ファイルはそのままよ。",
            }
        return {
            "ok": False,
            "approved": False,
            "reason": reason,
            "moved_count": 0,
            "title": f"目录整理已取消：{target.name}",
            "kind": "file_organize",
            "markdown": f"# 目录整理已取消\n\n原因：{reason}\n目标目录：`{target}`（未做任何改动）",
            "source_ref": str(target),
            "summary": f"已取消整理「{target.name}」，未改动任何文件。",
        }

    if loc == "en":
        moved_rows = ["| Original File | Destination |", "| :--- | :--- |"]
    elif loc == "ja":
        moved_rows = ["| 元のファイル名 | 移動先 |", "| :--- | :--- |"]
    else:
        moved_rows = ["| 原文件名 | 归档目标 |", "| :--- | :--- |"]
    moved_count = 0
    for item in plan:
        src = Path(item["src"])
        dest_dir = Path(item["dest_dir"])
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = _non_colliding_dest(dest_dir, item["name"])
        shutil.move(str(src), str(dest))
        moved_rows.append(f"| `{item['name']}` | `{item['category']}/{dest.name}` |")
        moved_count += 1

    if loc == "en":
        md = (
            f"# Folder Organization Report: {target.name}\n\n"
            f"- Directory: `{target}`\n"
            f"- Files moved: {moved_count}\n\n"
            + "\n".join(moved_rows)
            + "\n"
        )
        return {
            "ok": True,
            "approved": True,
            "moved_count": moved_count,
            "title": f"Organize folder: {target.name} ({moved_count})",
            "kind": "file_organize",
            "markdown": md,
            "source_ref": str(target),
            "summary": f"Sorted {moved_count} files in {target.name}.",
        }
    if loc == "ja":
        md = (
            f"# フォルダ整理レポート：{target.name}\n\n"
            f"- 対象ディレクトリ：`{target}`\n"
            f"- 移動件数：{moved_count}\n\n"
            + "\n".join(moved_rows)
            + "\n"
        )
        return {
            "ok": True,
            "approved": True,
            "moved_count": moved_count,
            "title": f"フォルダ整理：{target.name}（{moved_count} 件）",
            "kind": "file_organize",
            "markdown": md,
            "source_ref": str(target),
            "summary": f"{target.name} のファイル {moved_count} 件を分類整理しておいたわ。",
        }
    md = (
        f"# 目录整理报告：{target.name}\n\n"
        f"- 目标目录：`{target}`\n"
        f"- 已归档文件数：{moved_count}\n\n"
        + "\n".join(moved_rows)
        + "\n"
    )
    return {
        "ok": True,
        "approved": True,
        "moved_count": moved_count,
        "title": f"目录整理：{target.name}（{moved_count} 项）",
        "kind": "file_organize",
        "markdown": md,
        "source_ref": str(target),
        "summary": f"已把 {target.name} 里的 {moved_count} 个文件分类归档好了。",
    }
