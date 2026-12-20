"""Server runtime settings persisted in ``server_config.json``.

Keeps network/runtime settings separate from provider configuration
(``models.json``). Auto-initializes with safe defaults when missing.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

LOGGER = logging.getLogger(__name__)

SERVER_CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server_config.json")

_write_lock = asyncio.Lock()


class ServerConfig(BaseModel):
    """Runtime network settings for the gateway."""

    port: int = Field(default=8000, ge=1, le=65535)
    localhost_only: bool = Field(default=True)

    @field_validator("port", mode="before")
    @classmethod
    def _coerce_port(cls, value: Any) -> int:
        if isinstance(value, bool):
            raise ValueError("port must be an integer, not a boolean")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            return int(value)
        raise ValueError(f"port must be an integer in 1..65535, got {type(value).__name__}")

    def resolved_host(self) -> str:
        """Return the bind host derived from ``localhost_only``."""
        return "127.0.0.1" if self.localhost_only else "0.0.0.0"


def _default_config() -> dict[str, Any]:
    return {"port": 8000, "localhost_only": True}


def ensure_server_config_file() -> None:
    """Create ``server_config.json`` with defaults if missing or invalid."""
    if os.path.exists(SERVER_CONFIG_FILE):
        try:
            with open(SERVER_CONFIG_FILE, "r", encoding="utf-8") as fh:
                json.load(fh)
            return
        except (OSError, json.JSONDecodeError):
            LOGGER.warning("server_config.json missing or invalid; reinitializing")
    _atomic_write(_default_config())
    LOGGER.info("Initialized missing/invalid server_config.json at %s", SERVER_CONFIG_FILE)


def _atomic_write(data: dict[str, Any]) -> None:
    """Write ``data`` to ``server_config.json`` atomically via temp file + os.replace."""
    directory = os.path.dirname(os.path.abspath(SERVER_CONFIG_FILE))
    fd, tmp_path = tempfile.mkstemp(prefix=".server_config.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_path, SERVER_CONFIG_FILE)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


async def async_save_config(data: dict[str, Any]) -> None:
    """Persist server config atomically, guarded by an async lock."""
    async with _write_lock:
        _atomic_write(data)
        LOGGER.info("Atomically saved server_config.json at %s", SERVER_CONFIG_FILE)


def save_config(data: dict[str, Any]) -> None:
    """Persist server config atomically (sync), guarded by a threading lock."""
    import threading

    with threading.Lock():
        _atomic_write(data)
        LOGGER.info("Atomically saved server_config.json at %s", SERVER_CONFIG_FILE)


def _raw_load() -> dict[str, Any]:
    ensure_server_config_file()
    with open(SERVER_CONFIG_FILE, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_server_config() -> ServerConfig:
    """Load and validate server config from ``server_config.json``."""
    raw = _raw_load()
    try:
        return ServerConfig.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid server_config.json schema: {exc}") from exc
