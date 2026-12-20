"""Core configuration manager for the LLM API Control & Failover Gateway.

Storage schema for ``models.json``::

  {
    "providers": [
      { "id": 1, "name": "gemini", "api_key": "...", "base_url": "...", "models": ["gemini-3.1-flash-lite"] }
    ],
    "model_priorities": {
      "gemini-3.1-flash-lite": [1, 2, 3],
      "deepseek-4.1-flash": [3, 1, 2]
    }
  }

``id`` is strictly enforced as a positive integer. Writes are atomic
(temp file + ``os.replace``) and guarded by an async lock.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import threading
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

LOGGER = logging.getLogger(__name__)

MODELS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models.json")

_write_lock = asyncio.Lock()
_sync_write_lock = threading.Lock()


class ProviderEntry(BaseModel):
    """A single provider entry in ``models.json``."""

    id: int = Field(gt=0)
    name: str | None = None
    api_key: str
    base_url: str
    models: list[str]

    @field_validator("id", mode="before")
    @classmethod
    def _coerce_id(cls, value: Any) -> int:
        if isinstance(value, bool):
            raise ValueError("id must be an integer, not a boolean")
        if isinstance(value, int):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, str):
            return int(value)
        raise ValueError(f"id must be a positive integer, got {type(value).__name__}")

    @field_validator("models", mode="before")
    @classmethod
    def _validate_models(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("models must be a list of strings")
        for item in value:
            if not isinstance(item, str):
                raise ValueError("every item in models must be a string")
        return value


class ConfigData(BaseModel):
    """Top-level structure of ``models.json``."""

    providers: list[ProviderEntry] = Field(default_factory=list)
    model_priorities: dict[str, list[int]] = Field(default_factory=dict)

    @field_validator("model_priorities", mode="before")
    @classmethod
    def _coerce_priority_ids(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        out: dict[str, list[int]] = {}
        for model, ids in value.items():
            if not isinstance(ids, list):
                out[model] = []
                continue
            cleaned: list[int] = []
            for i in ids:
                if isinstance(i, bool):
                    continue
                if isinstance(i, int):
                    cleaned.append(i)
                elif isinstance(i, float) and i.is_integer():
                    cleaned.append(int(i))
                elif isinstance(i, str):
                    try:
                        cleaned.append(int(i))
                    except ValueError:
                        pass
            out[model] = cleaned
        return out


def _default_entries() -> list[dict[str, Any]]:
    return [
        {
            "id": 1,
            "name": "provider-1",
            "api_key": "REPLACE_WITH_YOUR_API_KEY",
            "base_url": "https://api.example.com/v1",
            "models": ["gemini-3.1-flash-lite", "deepseek-4.1-flash"],
        }
    ]


def _default_priorities(entries: list[dict[str, Any]]) -> dict[str, list[int]]:
    priorities: dict[str, list[int]] = {}
    for entry in entries:
        for model in entry.get("models", []):
            priorities.setdefault(model, []).append(entry["id"])
    return priorities


def _template_config() -> dict[str, Any]:
    entries = _default_entries()
    return {
        "providers": entries,
        "model_priorities": _default_priorities(entries),
    }


def ensure_models_file() -> None:
    """Create ``models.json`` with defaults if missing or invalid."""
    if os.path.exists(MODELS_FILE):
        try:
            with open(MODELS_FILE, "r", encoding="utf-8") as fh:
                json.load(fh)
            return
        except (OSError, json.JSONDecodeError):
            LOGGER.warning("models.json missing or invalid; reinitializing")
    _atomic_write(_template_config())
    LOGGER.info("Initialized missing/invalid models.json at %s", MODELS_FILE)


def _atomic_write(data: dict[str, Any]) -> None:
    """Write ``data`` to ``models.json`` atomically via temp file + os.replace."""
    directory = os.path.dirname(os.path.abspath(MODELS_FILE))
    fd, tmp_path = tempfile.mkstemp(prefix=".models.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_path, MODELS_FILE)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


async def async_save_config(data: dict[str, Any]) -> None:
    """Persist config atomically, guarded by an async lock."""
    async with _write_lock:
        _atomic_write(data)
        LOGGER.info("Atomically saved models.json at %s", MODELS_FILE)


def save_config(data: dict[str, Any]) -> None:
    """Persist config atomically (sync), guarded by a threading lock."""
    with _sync_write_lock:
        _atomic_write(data)
        LOGGER.info("Atomically saved models.json at %s", MODELS_FILE)


def _raw_load() -> dict[str, Any]:
    ensure_models_file()
    with open(MODELS_FILE, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_config() -> ConfigData:
    """Load and validate full config from ``models.json``.

    Reconciles ``model_priorities`` against current providers: drops orphaned
    model keys (no provider lists them) and prunes deleted provider IDs.
    Reconciliation is applied in memory only; disk writes happen exclusively on
    explicit mutation endpoints and reload.
    """
    raw = _raw_load()
    try:
        config = ConfigData.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid models.json schema: {exc}") from exc

    providers = sorted(config.providers, key=lambda p: p.id)
    reconciled = reconcile_priorities(providers, dict(config.model_priorities))

    # Apply reconciliation in memory only; do not persist on read paths.
    config.model_priorities = reconciled  # type: ignore[attr-defined]

    return config


def load_providers() -> list[ProviderEntry]:
    """Return provider entries sorted ascending by integer ``id``."""
    config = load_config()
    return sorted(config.providers, key=lambda p: p.id)


def get_model_priority_order(model: str) -> list[int]:
    """Return the ordered provider-id list for ``model`` from config."""
    config = load_config()
    return list(config.model_priorities.get(model, []))


def _next_available_id(providers: list[ProviderEntry]) -> int:
    used = {p.id for p in providers}
    candidate = 1
    while candidate in used:
        candidate += 1
    return candidate


def reconcile_priorities(
    providers: list[ProviderEntry], priorities: dict[str, list[int]]
) -> dict[str, list[int]]:
    """Prune deleted/inactive provider ids and append newly supporting ones.

    Returns a new priorities dict; does not mutate inputs.
    Only models supported by at least one current provider are retained;
    orphaned model keys (no provider lists them) are dropped.
    """
    provider_ids = {p.id for p in providers}
    model_to_providers: dict[str, set[int]] = {}
    for p in providers:
        for m in p.models:
            model_to_providers.setdefault(m, set()).add(p.id)

    # Authoritative set of active models = models listed by current providers
    all_models = set(model_to_providers)
    result: dict[str, list[int]] = {}
    for model in all_models:
        existing = [pid for pid in priorities.get(model, []) if pid in provider_ids]
        supporting = sorted(model_to_providers.get(model, set()))
        for pid in supporting:
            if pid not in existing:
                existing.append(pid)
        result[model] = existing
    return result
