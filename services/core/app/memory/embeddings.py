"""Embedding adapters with strict dimension guard, LRU caching, and zero-download startup.

CRITICAL SAFETY GUARANTEE:
- Never downloads multi-GB `BAAI/bge-m3` weights on import, server startup, or pytest runs!
- If local weights are missing and no fallback API is enabled, degrades cleanly to
  `NullEmbeddingAdapter` so the memory engine falls back to SQLite FTS5 BM25 + Profile.
"""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from collections import OrderedDict
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from app.config import RuntimeConfigStore

logger = logging.getLogger("kurisu04.memory.embeddings")

DEFAULT_PRIMARY_DIM = 1024


class DimensionMismatchError(ValueError):
    """Raised when an embedding vector does not match the locked table dimension."""


def normalize_l2(vec: np.ndarray, *, expected_dim: int | None = None) -> np.ndarray:
    """Convert to contiguous float32 1D vector, enforce dimension, and L2-normalize."""
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    if expected_dim is not None and arr.shape[0] != expected_dim:
        raise DimensionMismatchError(
            f"Expected embedding dimension {expected_dim}, got {arr.shape[0]}"
        )
    if not np.all(np.isfinite(arr)):
        raise ValueError("Embedding vector contains NaN or Inf values")
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError("Embedding vector has zero norm")
    return np.ascontiguousarray(arr / norm, dtype=np.float32)


def pack_vector(vec: np.ndarray, *, expected_dim: int | None = None) -> bytes:
    """Normalize and serialize a vector to compact float32 bytes for SQLite BLOB storage."""
    return normalize_l2(vec, expected_dim=expected_dim).tobytes()


def unpack_vector(blob: bytes, *, expected_dim: int | None = None) -> np.ndarray:
    """Deserialize a float32 BLOB into a 1D numpy array with optional dimension check."""
    arr = np.frombuffer(blob, dtype=np.float32)
    if expected_dim is not None and arr.shape[0] != expected_dim:
        raise DimensionMismatchError(
            f"Stored vector dimension mismatch: expected {expected_dim}, got {arr.shape[0]}"
        )
    return arr


class EmbeddingAdapter(ABC):
    """Base embedding interface with built-in LRU query cache and locked dimension."""

    def __init__(
        self,
        *,
        dimension: int,
        namespace: str,
        lru_cache_size: int = 512,
    ) -> None:
        self.dimension = int(dimension)
        self.namespace = namespace
        self._cache_size = max(0, int(lru_cache_size))
        self._cache: OrderedDict[str, np.ndarray] = OrderedDict()

    @property
    def available(self) -> bool:
        return True

    @property
    def device(self) -> str:
        return "none"

    def set_device(self, device: str) -> None:
        """Optional hook for switching local inference between `cuda` and `cpu_onnx`."""
        return None

    async def warmup(self) -> None:
        """Optional non-blocking startup warmup hook."""
        return None

    @abstractmethod
    async def _embed_uncached(self, text: str) -> np.ndarray:
        """Produce a raw 1D float vector (before dimension check & L2 normalization)."""

    async def embed(self, text: str) -> np.ndarray | None:
        """Embed `text`, enforce `self.dimension`, L2-normalize, and cache in LRU."""
        if not self.available:
            return None
        key = text.strip()
        if not key:
            return None

        if self._cache_size > 0 and key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]

        raw = await self._embed_uncached(key)
        vec = normalize_l2(raw, expected_dim=self.dimension)

        if self._cache_size > 0:
            self._cache[key] = vec
            self._cache.move_to_end(key)
            while len(self._cache) > self._cache_size:
                self._cache.popitem(last=False)
        return vec


class NullEmbeddingAdapter(EmbeddingAdapter):
    """No-op adapter when neither local bge-m3 weights nor fallback API are ready."""

    def __init__(self, *, dimension: int = DEFAULT_PRIMARY_DIM) -> None:
        super().__init__(dimension=dimension, namespace="disabled", lru_cache_size=0)

    @property
    def available(self) -> bool:
        return False

    async def _embed_uncached(self, text: str) -> np.ndarray:
        raise RuntimeError("No embedding backend is available")


def _discover_local_bge_m3_path(configured_path: str) -> Path | None:
    """Locate already-downloaded local bge-m3 weights without touching the network."""
    candidates: list[Path] = []
    if configured_path.strip():
        candidates.append(Path(configured_path.strip()))

    hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    hub_dir = hf_home / "hub" / "models--BAAI--bge-m3" / "snapshots"
    if hub_dir.is_dir():
        for snap in sorted(hub_dir.iterdir(), reverse=True):
            if snap.is_dir():
                candidates.append(snap)

    for path in candidates:
        if path.is_dir() and any(
            (path / marker).exists()
            for marker in ("model.safetensors", "pytorch_model.bin", "onnx/model.onnx", "model.onnx")
        ):
            return path
    return None


class LocalBgeM3Adapter(EmbeddingAdapter):
    """Lazy local `BAAI/bge-m3` adapter (locked 1024-dim, zero network download)."""

    def __init__(
        self,
        *,
        local_path: str = "",
        device: str = "auto",
        dimension: int = DEFAULT_PRIMARY_DIM,
        lru_cache_size: int = 512,
    ) -> None:
        if int(dimension) != DEFAULT_PRIMARY_DIM:
            raise DimensionMismatchError(
                f"Primary local_bge_m3 dimension must be locked to {DEFAULT_PRIMARY_DIM}, got {dimension}"
            )
        super().__init__(
            dimension=DEFAULT_PRIMARY_DIM,
            namespace="local_bge_m3_1024",
            lru_cache_size=lru_cache_size,
        )
        self._resolved_path = _discover_local_bge_m3_path(local_path)
        self._device = device
        self._backend_model: Any = None
        self._load_failed = False

    @property
    def resolved_path(self) -> Path | None:
        return self._resolved_path

    @property
    def device(self) -> str:
        return self._device

    def set_device(self, device: str) -> None:
        if device not in ("auto", "cuda", "cpu_onnx"):
            raise ValueError(f"Unsupported embedding device mode: {device!r}")
        if device != self._device:
            self._device = device
            # Force clean lazy reload on next inference with the new device target.
            self._backend_model = None
            self._load_failed = False

    @property
    def available(self) -> bool:
        return self._resolved_path is not None and not self._load_failed

    def _ensure_loaded(self) -> Any:
        if self._backend_model is not None:
            return self._backend_model
        if self._resolved_path is None:
            raise RuntimeError("Local BAAI/bge-m3 weights are not present on disk")

        try:
            # Prefer lightweight ONNX Runtime when requested or available for zero-VRAM mode.
            if self._device == "cpu_onnx":
                import onnxruntime as ort  # type: ignore[import-not-found]
                from tokenizers import Tokenizer  # type: ignore[import-not-found]

                onnx_file = self._resolved_path / "onnx" / "model.onnx"
                if not onnx_file.is_file():
                    onnx_file = self._resolved_path / "model.onnx"
                tok_file = self._resolved_path / "tokenizer.json"
                if not onnx_file.is_file() or not tok_file.is_file():
                    raise RuntimeError("ONNX model.onnx or tokenizer.json missing for cpu_onnx mode")
                session = ort.InferenceSession(str(onnx_file), providers=["CPUExecutionProvider"])
                tokenizer = Tokenizer.from_file(str(tok_file))
                self._backend_model = ("onnx", session, tokenizer)
                return self._backend_model

            from sentence_transformers import SentenceTransformer  # type: ignore[import-not-found]

            target_device = None if self._device == "auto" else self._device
            model = SentenceTransformer(
                str(self._resolved_path),
                device=target_device,
                local_files_only=True,
            )
            self._backend_model = ("st", model, None)
            return self._backend_model
        except Exception as exc:
            self._load_failed = True
            logger.warning("Local bge-m3 failed to load (%s); degrading to FTS5 mode", exc)
            raise

    async def _embed_uncached(self, text: str) -> np.ndarray:
        kind, obj, tok = self._ensure_loaded()
        if kind == "st":
            vec = obj.encode(text, normalize_embeddings=True)
            return np.asarray(vec, dtype=np.float32)

        enc = tok.encode(text)
        input_ids = np.asarray([enc.ids], dtype=np.int64)
        attention_mask = np.asarray([enc.attention_mask], dtype=np.int64)
        feeds = {"input_ids": input_ids, "attention_mask": attention_mask}
        out = obj.run(None, feeds)[0]
        # CLS pooling for BGE-M3
        return np.asarray(out[0, 0], dtype=np.float32)


def _discover_ollama_bge_m3_model(
    base_url: str = "http://127.0.0.1:11434",
    preferred_model: str = "bge-m3",
    *,
    timeout_sec: float = 0.8,
) -> str | None:
    """Read-only probe of local Ollama `/api/tags` for an installed `bge-m3` model (zero download)."""
    clean_base = base_url.strip().rstrip("/")
    target = preferred_model.strip() or "bge-m3"
    if not clean_base:
        return None
    try:
        # Use trust_env=False so loopback 127.0.0.1 never routes through system HTTP_PROXY
        with httpx.Client(timeout=timeout_sec, trust_env=False) as probe:
            resp = probe.get(f"{clean_base}/api/tags")
            if resp.status_code != 200:
                return None
            payload = resp.json()
    except Exception:
        return None

    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return None

    installed_names = [
        str(item.get("name", "")).strip()
        for item in models
        if isinstance(item, dict) and str(item.get("name", "")).strip()
    ]
    if target in installed_names:
        return target
    base_family = target.split(":", 1)[0]
    for name in installed_names:
        if name == base_family or name.startswith(f"{base_family}:"):
            return name
    return None


class OllamaBgeM3Adapter(EmbeddingAdapter):
    """Local Ollama `bge-m3` adapter (`1024`-dim locked, `trust_env=False`, zero Python ML deps)."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        model: str = "bge-m3",
        resolved_model: str | None = None,
        device: str = "auto",
        dimension: int = DEFAULT_PRIMARY_DIM,
        lru_cache_size: int = 512,
        timeout_sec: float = 12.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if int(dimension) != DEFAULT_PRIMARY_DIM:
            raise DimensionMismatchError(
                f"Primary ollama bge-m3 dimension must be locked to {DEFAULT_PRIMARY_DIM}, got {dimension}"
            )
        super().__init__(
            dimension=DEFAULT_PRIMARY_DIM,
            namespace="local_bge_m3_1024",
            lru_cache_size=lru_cache_size,
        )
        self._base_url = base_url.strip().rstrip("/")
        self._requested_model = model.strip() or "bge-m3"
        self._resolved_model = (
            resolved_model
            if resolved_model is not None
            else (
                self._requested_model
                if client is not None
                else _discover_ollama_bge_m3_model(self._base_url, self._requested_model)
            )
        )
        self._device = device if device in ("auto", "cuda", "cpu_onnx") else "auto"
        self._timeout_sec = float(timeout_sec)
        self._client = client

    @property
    def resolved_model(self) -> str | None:
        return self._resolved_model

    @property
    def available(self) -> bool:
        return bool(self._base_url and self._resolved_model)

    @property
    def device(self) -> str:
        return f"ollama:{self._device}"

    def set_device(self, device: str) -> None:
        if device not in ("auto", "cuda", "cpu_onnx"):
            raise ValueError(f"Unsupported embedding device mode: {device!r}")
        self._device = device

    async def warmup(self) -> None:
        if not self.available:
            return
        try:
            await self.embed("Kurisu04")
        except Exception as exc:
            logger.debug("Ollama bge-m3 background warmup skipped: %s", exc)

    async def _embed_uncached(self, text: str) -> np.ndarray:
        if not self._resolved_model:
            raise RuntimeError("Local Ollama bge-m3 model is not installed or running")
        url = f"{self._base_url}/api/embed"
        payload: dict[str, Any] = {
            "model": self._resolved_model,
            "input": text,
        }
        if self._device == "cpu_onnx":
            # Force CPU-only inference in Ollama during fullscreen companion_game mode
            payload["options"] = {"num_gpu": 0}
        elif self._device == "cuda":
            payload["options"] = {"num_gpu": 99}

        async def _call(client: httpx.AsyncClient) -> np.ndarray:
            resp = await client.post(url, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Ollama embed HTTP {resp.status_code}: {resp.text[:240]}")
            data = resp.json()
            embeddings = data.get("embeddings")
            if isinstance(embeddings, list) and embeddings and isinstance(embeddings[0], list):
                return np.asarray(embeddings[0], dtype=np.float32)
            single = data.get("embedding")
            if isinstance(single, list) and single:
                return np.asarray(single, dtype=np.float32)
            raise RuntimeError("Ollama /api/embed returned empty embeddings payload")

        if self._client is not None:
            return await _call(self._client)
        async with httpx.AsyncClient(timeout=self._timeout_sec, trust_env=False) as owned:
            return await _call(owned)


class GeminiEmbeddingAdapter(EmbeddingAdapter):
    """Optional online Gemini embedding adapter stored in a dimension-isolated namespace."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "text-embedding-004",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        dimension: int = 768,
        lru_cache_size: int = 512,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        super().__init__(
            dimension=dimension,
            namespace=f"gemini_{model}_{dimension}",
            lru_cache_size=lru_cache_size,
        )
        self._api_key = api_key.strip()
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._client = client

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    @property
    def device(self) -> str:
        return "api"

    async def _embed_uncached(self, text: str) -> np.ndarray:
        url = f"{self._base_url}/models/{self._model}:embedContent"
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }
        payload = {
            "model": f"models/{self._model}",
            "content": {"parts": [{"text": text}]},
        }

        async def _call(client: httpx.AsyncClient) -> np.ndarray:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise RuntimeError(f"Gemini embed HTTP {resp.status_code}: {resp.text[:240]}")
            data = resp.json()
            values = (data.get("embedding") or {}).get("values") or []
            return np.asarray(values, dtype=np.float32)

        if self._client is not None:
            return await _call(self._client)
        async with httpx.AsyncClient(timeout=10.0) as owned:
            return await _call(owned)


def build_embedding_adapter(config: RuntimeConfigStore) -> EmbeddingAdapter:
    """Build the best immediately usable local/fallback adapter without downloading anything."""
    raw = config.raw()
    emb_cfg = raw.get("embedding", {})
    primary_dim = int(emb_cfg.get("dimension", DEFAULT_PRIMARY_DIM))
    cache_size = int(emb_cfg.get("lru_cache_size", 512))
    local_path = str(emb_cfg.get("local_path", "") or "").strip()
    device = str(emb_cfg.get("device", "auto") or "auto")
    ollama_enabled = bool(emb_cfg.get("ollama_enabled", True))
    ollama_base_url = str(emb_cfg.get("ollama_base_url", "http://127.0.0.1:11434") or "")
    ollama_model = str(emb_cfg.get("ollama_model", "bge-m3") or "bge-m3")

    # 1. Explicit local_path override takes precedence when present on disk.
    if local_path:
        explicit_local = LocalBgeM3Adapter(
            local_path=local_path,
            device=device,
            dimension=primary_dim,
            lru_cache_size=cache_size,
        )
        if explicit_local.available:
            logger.info(
                "Local bge-m3 weights found at %s (device=%s, dim=%d)",
                explicit_local.resolved_path,
                device,
                primary_dim,
            )
            return explicit_local

    # 2. Local Ollama service serving `bge-m3` / `bge-m3:567m` (1024-dim, zero extra Python deps).
    if ollama_enabled:
        ollama_adapter = OllamaBgeM3Adapter(
            base_url=ollama_base_url,
            model=ollama_model,
            device=device,
            dimension=primary_dim,
            lru_cache_size=cache_size,
        )
        if ollama_adapter.available:
            logger.info(
                "Local Ollama bge-m3 detected (%s @ %s, device=%s, dim=%d)",
                ollama_adapter.resolved_model,
                ollama_base_url,
                device,
                primary_dim,
            )
            return ollama_adapter

    # 3. Default HuggingFace cache scan (when local_path wasn't explicitly set).
    if not local_path:
        local_adapter = LocalBgeM3Adapter(
            local_path="",
            device=device,
            dimension=primary_dim,
            lru_cache_size=cache_size,
        )
        if local_adapter.available:
            logger.info(
                "Local bge-m3 weights found at %s (device=%s, dim=%d)",
                local_adapter.resolved_path,
                device,
                primary_dim,
            )
            return local_adapter

    fb_cfg = emb_cfg.get("fallback_api", {}) or {}
    if bool(fb_cfg.get("enabled", False)):
        provider_name = str(fb_cfg.get("provider", "gemini"))
        direct_key = str(fb_cfg.get("api_key", "") or "").strip()
        env_name = str(fb_cfg.get("api_key_env", "") or "").strip()
        api_key = direct_key or (os.environ.get(env_name, "").strip() if env_name else "")
        if not api_key:
            api_key = config.resolve_api_key(provider_name)
        if api_key:
            fb_dim = int(fb_cfg.get("dimension", 768))
            fb_model = str(fb_cfg.get("model", "text-embedding-004"))
            provider_cfg = config.get_provider_config(provider_name)
            base_url = str(
                provider_cfg.get("base_url", "https://generativelanguage.googleapis.com/v1beta")
            )
            logger.info(
                "Local bge-m3 unavailable; using dimension-isolated fallback embedding %s (%d-dim)",
                fb_model,
                fb_dim,
            )
            return GeminiEmbeddingAdapter(
                api_key=api_key,
                model=fb_model,
                base_url=base_url,
                dimension=fb_dim,
                lru_cache_size=cache_size,
            )

    logger.info(
        "Local bge-m3 weights not found and fallback API disabled; running in pure FTS5+Profile mode"
    )
    return NullEmbeddingAdapter(dimension=primary_dim)
