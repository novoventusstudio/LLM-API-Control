"""Entry point to start the LLM gateway using settings from ``server_config.json``.

Reads ``port`` and ``localhost_only`` from ``server_config.json`` (auto-created
with defaults if missing) and binds Uvicorn accordingly. CLI flags can override
the persisted values.
"""

from __future__ import annotations

import argparse
import logging

import uvicorn

from app.server_config import load_server_config

LOGGER = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM API Control & Failover Gateway")
    parser.add_argument("--port", type=int, help="Override persisted port")
    parser.add_argument(
        "--host",
        help="Override resolved bind host (default: from localhost_only setting)",
    )
    parser.add_argument(
        "--localhost-only",
        action="store_true",
        help="Bind to 127.0.0.1 only (overrides persisted localhost_only)",
    )
    parser.add_argument(
        "--no-localhost-only",
        action="store_true",
        help="Bind to 0.0.0.0 (overrides persisted localhost_only)",
    )
    args = parser.parse_args()

    config = load_server_config()

    port = args.port if args.port is not None else config.port

    if args.localhost_only:
        host = "127.0.0.1"
    elif args.no_localhost_only:
        host = "0.0.0.0"
    elif args.host is not None:
        host = args.host
    else:
        host = config.resolved_host()

    LOGGER.info(
        "Starting LLM gateway on %s:%s (persisted port=%s, localhost_only=%s)",
        host,
        port,
        config.port,
        config.localhost_only,
    )
    uvicorn.run("app.main:app", host=host, port=port)


if __name__ == "__main__":
    main()
