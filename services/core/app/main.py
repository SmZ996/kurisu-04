"""Entrypoint for starting the local Kurisu 04 WebSocket gateway."""

from __future__ import annotations

import logging
import os
import secrets
import sys

import uvicorn

from app.config import RuntimeConfigStore
from app.server import create_app


def main() -> None:
    if (
        "--allow-unauthenticated-local" not in sys.argv
        and not os.environ.get("KURISU_GATEWAY_TOKEN", "").strip()
    ):
        os.environ["KURISU_GATEWAY_TOKEN"] = secrets.token_hex(24)

    store = RuntimeConfigStore()
    logging.basicConfig(
        level=getattr(logging, store.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    snap = store.snapshot()
    logging.getLogger("kurisu04.core").info(
        "Starting Kurisu 04 gateway on ws://%s:%d%s (config=%s, runtime=%s, auth=%s)",
        store.server_host,
        store.server_port,
        store.ws_path,
        snap["config_source"],
        snap["runtime"],
        "token" if os.environ.get("KURISU_GATEWAY_TOKEN", "").strip() else "local-only",
    )
    application = create_app(store)
    uvicorn.run(
        application,
        host=store.server_host,
        port=store.server_port,
        log_level=store.log_level.lower(),
    )


if __name__ == "__main__":
    main()
