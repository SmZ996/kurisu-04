"""Optional standalone helper script to check or download local `BAAI/bge-m3` weights.

Never imported automatically by the core server or pytest! Run manually only when you want
to enable local 1024-dim semantic vector search on top of the built-in SQLite FTS5 BM25 recall.

Usage:
    python scripts/setup_bge_m3.py check
    python scripts/setup_bge_m3.py download --target ./data/models/bge-m3
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

CORE_ROOT = Path(__file__).resolve().parents[1]
if str(CORE_ROOT) not in sys.path:
    sys.path.insert(0, str(CORE_ROOT))

from app.memory.embeddings import (  # noqa: E402
    _discover_local_bge_m3_path,
    _discover_ollama_bge_m3_model,
)


def cmd_check(args: argparse.Namespace) -> int:
    ollama_model = _discover_ollama_bge_m3_model(args.ollama_url, args.ollama_model)
    found_dir = _discover_local_bge_m3_path(args.local_path)

    if ollama_model is not None:
        print(f"FOUND (Ollama): model={ollama_model} @ {args.ollama_url} (1024-dim ready)")
    if found_dir is not None:
        print(f"FOUND (Local Disk): {found_dir}")
    if ollama_model is not None or found_dir is not None:
        return 0

    print("NOT_FOUND: No local Ollama bge-m3 or HuggingFace BAAI/bge-m3 weights detected.")
    print("Core backend will smoothly use SQLite FTS5 BM25 + Profile recall.")
    return 1


def cmd_download(args: argparse.Namespace) -> int:
    try:
        from huggingface_hub import snapshot_download  # type: ignore[import-not-found]
    except ImportError:
        print("ERROR: `huggingface_hub` is not installed.")
        print("Install with: pip install huggingface_hub sentence-transformers")
        return 2

    target = Path(args.target).resolve()
    target.mkdir(parents=True, exist_ok=True)
    print(f"Downloading BAAI/bge-m3 into {target} ...")
    snapshot_download(
        repo_id="BAAI/bge-m3",
        local_dir=str(target),
        ignore_patterns=["*.msgpack", "*.h5", "imgs/*"],
    )
    print(f"DONE. Set `[embedding].local_path = \"{target.as_posix()}\"` in config/settings.toml.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Optional local BAAI/bge-m3 weight helper.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Check whether local Ollama or disk bge-m3 exists.")
    p_check.add_argument("--local-path", default="", help="Optional configured local_path to inspect.")
    p_check.add_argument("--ollama-url", default="http://127.0.0.1:11434", help="Local Ollama base URL.")
    p_check.add_argument("--ollama-model", default="bge-m3", help="Preferred Ollama bge-m3 model tag.")
    p_check.set_defaults(func=cmd_check)

    p_dl = sub.add_parser("download", help="Download BAAI/bge-m3 locally via huggingface_hub.")
    p_dl.add_argument("--target", default=str(CORE_ROOT / "data" / "models" / "bge-m3"))
    p_dl.set_defaults(func=cmd_download)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
