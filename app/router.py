"""Routing logic and OpenAI client integration for the failover gateway.

Resolves a requested model to an ordered list of candidate providers from
``models.json`` using per-model priority mappings, then instantiates
``AsyncOpenAI`` clients for sequential failover.

AsyncOpenAI clients are cached keyed by (api_key, base_url) so repeated
requests to the same provider reuse connection pools. All cached clients are
closed on FastAPI shutdown via ``close_all_clients()``.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from openai import AsyncOpenAI

from app.config_manager import get_model_priority_order, load_providers

# Client cache keyed by (api_key, base_url) for credential/endpoint isolation.
_client_cache: dict[tuple[str, str], AsyncOpenAI] = {}
_cache_lock = asyncio.Lock()


async def get_client(api_key: str, base_url: str) -> AsyncOpenAI:
    """Return a cached AsyncOpenAI client keyed by (api_key, base_url).

    Creates a new client only when no cached client exists for the given
    credentials and endpoint, guaranteeing credential/endpoint isolation.
    """
    key = (api_key, base_url)
    async with _cache_lock:
        client = _client_cache.get(key)
        if client is None:
            client = AsyncOpenAI(api_key=api_key, base_url=base_url)
            _client_cache[key] = client
        return client


async def close_all_clients() -> None:
    """Close all cached AsyncOpenAI clients (intended for FastAPI shutdown).

    Safe to call multiple times; already-closed clients are ignored.
    """
    async with _cache_lock:
        for key, client in list(_client_cache.items()):
            try:
                await client.aclose()
            except Exception:  # noqa: BLE001
                LOGGER.warning(
                    "Failed to close AsyncOpenAI client for api_key=%s, base_url=%s",
                    key[0],
                    key[1],
                )
            _client_cache.pop(key, None)


class ModelNotConfiguredError(Exception):
    """Raised when no configured provider supports the requested model."""


async def resolve_candidates(model: str) -> list[tuple[Any, AsyncOpenAI]]:
    """Return (provider_entry, AsyncOpenAI) candidates for ``model``.

    Ordering:
      1. Providers listed in ``model_priorities[model]`` (preserving that
         order), filtered to providers that exist and currently list
         ``model`` in their ``models`` list.
      2. Any remaining providers supporting ``model`` not explicitly listed,
         appended sorted by integer ``id`` ascending.

    Raises ``ModelNotConfiguredError`` when no provider supports ``model``.
    """
    providers = load_providers()
    provider_by_id = {p.id: p for p in providers}

    priority_ids = get_model_priority_order(model)
    ordered_ids: list[int] = []
    seen: set[int] = set()

    # 1. Per-model priority order first
    for pid in priority_ids:
        if pid in seen:
            continue
        provider = provider_by_id.get(pid)
        if provider is None or model not in provider.models:
            continue
        ordered_ids.append(pid)
        seen.add(pid)

    # 2. Append remaining supporting providers sorted by id ascending
    for provider in sorted(providers, key=lambda p: p.id):
        if provider.id in seen:
            continue
        if model in provider.models:
            ordered_ids.append(provider.id)
            seen.add(provider.id)

    if not ordered_ids:
        raise ModelNotConfiguredError(
            f"Model '{model}' is not configured in any provider."
        )

    candidates: list[tuple[Any, AsyncOpenAI]] = []
    for pid in ordered_ids:
        provider = provider_by_id[pid]
        client = await get_client(provider.api_key, provider.base_url)
        candidates.append((provider, client))

    return candidates


async def failover_chat_completion(
    model: str,
    *,
    messages: list[dict[str, str]],
    temperature: float | None = None,
    max_tokens: int | None = None,
    stream: bool = False,
    extra_params: dict[str, Any] | None = None,
    **kwargs: Any,
) -> tuple[Any, int]:
    """Execute a chat completion with sequential failover across providers.

    Returns a tuple of (response, provider_id). Candidates are ordered by
    per-model priority (from ``model_priorities``). On upstream failure,
    logs a warning (never the raw api_key) and falls back to the next
    candidate. Returns the first successful response, or raises the last
    error if all candidates fail.
    """
    import logging

    LOGGER = logging.getLogger(__name__)

    candidates = await resolve_candidates(model)
    last_error: Exception | None = None

    merged_extra = dict(extra_params or {})
    merged_extra.update(kwargs)

    for provider, client in candidates:
        try:
            request_kwargs: dict[str, Any] = {
                "model": model,
                "messages": messages,
            }
            if temperature is not None:
                request_kwargs["temperature"] = temperature
            if max_tokens is not None:
                request_kwargs["max_tokens"] = max_tokens
            if stream is not None:
                request_kwargs["stream"] = stream
            if merged_extra:
                request_kwargs.update(merged_extra)

            if stream:
                response = await client.chat.completions.create(**request_kwargs)
                return response, provider.id

            response = await client.chat.completions.create(**request_kwargs)
            return response, provider.id

        except Exception as exc:  # noqa: BLE001
            last_error = exc
            LOGGER.warning(
                "Provider id=%s failed for model=%s: %s",
                provider.id,
                model,
                exc,
            )
            continue

    raise RuntimeError(
        f"All providers failed for model={model}. Last error: {last_error}"
    ) from last_error
