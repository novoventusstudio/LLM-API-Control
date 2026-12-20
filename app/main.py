"""FastAPI application exposing OpenAI-compatible LLM gateway endpoints."""

from __future__ import annotations

import ipaddress
import json
import logging
import time
from typing import Any

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from openai import APIError, APIConnectionError, AuthenticationError, RateLimitError
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config_manager import (
    ensure_models_file,
    load_config,
    load_providers,
    save_config,
    reconcile_priorities,
    ProviderEntry,
)
from app.router import ModelNotConfiguredError, close_all_clients, failover_chat_completion
from app.server_config import (
    ensure_server_config_file,
    load_server_config,
    save_config as save_server_config,
)

LOGGER = logging.getLogger(__name__)


def _is_loopback(host: str | None) -> bool:
    if not host:
        return False
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host.lower() in ("localhost", "localhost.localdomain")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_server_config_file()
    yield
    await close_all_clients()


app = FastAPI(
    title="LLM API Control & Failover Gateway",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.middleware("http")
async def enforce_console_localhost(request: Request, call_next):
    """Restrict console routes (/, /static/*) to loopback access only."""
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        client_host = request.client.host if request.client else None
        if not _is_loopback(client_host):
            return JSONResponse(
                status_code=403,
                content={"detail": "Console access restricted to localhost"},
            )
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    LOGGER.warning(
        "422 validation error on %s %s: %s",
        request.method,
        request.url.path,
        exc.errors(),
    )
    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors()},
    )


# ---------------------------------------------------------------------------
# Root & static
# ---------------------------------------------------------------------------

@app.get("/", response_class=FileResponse)
def root() -> str:
    return "static/index.html"


# ---------------------------------------------------------------------------
# Config CRUD endpoints
# ---------------------------------------------------------------------------

class ProviderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | None = Field(default=None, gt=0)
    name: str | None = None
    api_key: str
    base_url: str
    models: list[str] = Field(default_factory=list)

    @field_validator("id", mode="before")
    @classmethod
    def _coerce_id(cls, value: Any) -> Any:
        if value is None or value == "":
            return None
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


class ProviderUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    models: list[str] | None = None

    @field_validator("models", mode="before")
    @classmethod
    def _validate_models(cls, value: Any) -> Any:
        if value is None:
            return None
        if not isinstance(value, list):
            raise ValueError("models must be a list of strings")
        for item in value:
            if not isinstance(item, str):
                raise ValueError("every item in models must be a string")
        return value


class ModelPrioritiesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order: list[int]


def _mask_key(key: str) -> str:
    if not key or key == "REPLACE_WITH_YOUR_API_KEY":
        return "sk-***NOT_CONFIGURED***"
    visible = key[-4:] if len(key) >= 4 else key
    return "sk-***" + visible


def _config_to_public(config) -> dict[str, Any]:
    return {
        "providers": [
            {
                "id": p.id,
                "name": p.name,
                "api_key": _mask_key(p.api_key),
                "base_url": p.base_url,
                "models": p.models,
            }
            for p in sorted(config.providers, key=lambda x: x.id)
        ],
        "model_priorities": dict(config.model_priorities),
    }


@app.get("/api/config")
def get_config() -> dict[str, Any]:
    config = load_config()
    return _config_to_public(config)


@app.get("/api/providers")
def list_providers() -> dict[str, Any]:
    config = load_config()
    return {
        "providers": [
            {
                "id": p.id,
                "name": p.name,
                "api_key": _mask_key(p.api_key),
                "base_url": p.base_url,
                "models": p.models,
            }
            for p in sorted(config.providers, key=lambda x: x.id)
        ]
    }


@app.post("/api/providers")
def create_provider(req: ProviderCreateRequest) -> dict[str, Any]:
    config = load_config()
    existing_ids = {p.id for p in config.providers}

    pid = req.id
    if pid is None:
        pid = 1
        while pid in existing_ids:
            pid += 1
    elif pid in existing_ids:
        raise HTTPException(status_code=409, detail=f"Provider id {pid} already exists")

    new_provider = ProviderEntry(
        id=pid,
        name=req.name,
        api_key=req.api_key,
        base_url=req.base_url,
        models=req.models,
    )
    config.providers.append(new_provider)

    # Reconcile priorities: append new provider id to models it supports
    priorities = reconcile_priorities(
        config.providers,
        dict(config.model_priorities),
    )
    config.model_priorities = priorities  # type: ignore[attr-defined]

    save_config(config.model_dump())  # type: ignore[attr-defined]
    return {"status": "created", "provider": new_provider.model_dump(), "model_priorities": priorities}


@app.put("/api/providers/{provider_id}")
def update_provider(
    provider_id: int = Path(..., gt=0),
    req: ProviderUpdateRequest = ...,
) -> dict[str, Any]:
    config = load_config()
    idx = None
    for i, p in enumerate(config.providers):
        if p.id == provider_id:
            idx = i
            break
    if idx is None:
        raise HTTPException(status_code=404, detail=f"Provider id {provider_id} not found")

    current = config.providers[idx]
    update_data = req.model_dump(exclude_unset=True)
    old_models = set(current.models)

    for field, value in update_data.items():
        setattr(current, field, value)

    new_models = set(current.models)

    # Reconcile priorities: prune removed models, add new ones
    priorities = reconcile_priorities(
        config.providers,
        dict(config.model_priorities),
    )
    config.model_priorities = priorities  # type: ignore[attr-defined]

    save_config(config.model_dump())  # type: ignore[attr-defined]
    return {
        "status": "updated",
        "provider": {
            "id": current.id,
            "name": current.name,
            "api_key": _mask_key(current.api_key),
            "base_url": current.base_url,
            "models": current.models,
        },
        "model_priorities": priorities,
    }


@app.delete("/api/providers/{provider_id}")
def delete_provider(provider_id: int = Path(..., gt=0)) -> dict[str, Any]:
    config = load_config()
    idx = None
    for i, p in enumerate(config.providers):
        if p.id == provider_id:
            idx = i
            break
    if idx is None:
        raise HTTPException(status_code=404, detail=f"Provider id {provider_id} not found")

    deleted = config.providers.pop(idx)  # type: ignore[attr-defined]

    # Reconcile priorities: prune deleted provider id from all lists
    priorities = reconcile_priorities(
        config.providers,
        dict(config.model_priorities),
    )
    config.model_priorities = priorities  # type: ignore[attr-defined]

    save_config(config.model_dump())  # type: ignore[attr-defined]
    return {
        "status": "deleted",
        "provider": {
            "id": deleted.id,
            "name": deleted.name,
            "api_key": _mask_key(deleted.api_key),
            "base_url": deleted.base_url,
            "models": deleted.models,
        },
        "model_priorities": priorities,
    }


@app.put("/api/model-priorities/{model_name}")
def set_model_priorities(
    model_name: str = Path(...),
    req: ModelPrioritiesRequest = ...,
) -> dict[str, Any]:
    config = load_config()
    provider_ids = {p.id for p in config.providers}

    # Reject models not supported by any active provider
    active_models = set()
    for p in config.providers:
        for m in p.models:
            active_models.add(m)
    if model_name not in active_models:
        raise HTTPException(
            status_code=404,
            detail=f"Model '{model_name}' is not supported by any configured provider.",
        )

    # Filter to valid existing provider ids, preserve order, dedupe
    cleaned: list[int] = []
    seen: set[int] = set()
    for pid in req.order:
        if pid in provider_ids and pid not in seen:
            cleaned.append(pid)
            seen.add(pid)

    config.model_priorities[model_name] = cleaned  # type: ignore[attr-defined]

    save_config(config.model_dump())  # type: ignore[attr-defined]
    return {
        "status": "saved",
        "model": model_name,
        "order": cleaned,
    }


# ---------------------------------------------------------------------------
# Reload
# ---------------------------------------------------------------------------

@app.post("/api/reload")
def reload() -> dict[str, Any]:
    ensure_models_file()
    config = load_config()
    return {
        "status": "reloaded",
        "providers": len(config.providers),
        "provider_ids": [p.id for p in config.providers],
        "model_priorities": dict(config.model_priorities),
    }


# ---------------------------------------------------------------------------
# Server runtime settings
# ---------------------------------------------------------------------------

class ServerConfigUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    port: int | None = Field(default=None, ge=1, le=65535)
    localhost_only: bool | None = None


@app.get("/api/server-config")
def get_server_config() -> dict[str, Any]:
    config = load_server_config()
    return {
        "port": config.port,
        "localhost_only": config.localhost_only,
        "host": config.resolved_host(),
    }


@app.put("/api/server-config")
def update_server_config(req: ServerConfigUpdateRequest) -> dict[str, Any]:
    config = load_server_config()
    update_data = req.model_dump(exclude_unset=True)

    if "port" in update_data:
        config.port = update_data["port"]
    if "localhost_only" in update_data:
        config.localhost_only = update_data["localhost_only"]

    save_server_config(config.model_dump())
    return {
        "status": "saved",
        "port": config.port,
        "localhost_only": config.localhost_only,
        "host": config.resolved_host(),
        "restart_required": True,
    }


# ---------------------------------------------------------------------------
# Pydantic request / response models for chat
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionsRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str
    messages: list[ChatMessage]
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)
    stream: bool = False
    top_p: float | None = Field(default=None, ge=0, le=1)
    n: int | None = Field(default=None, ge=1)
    presence_penalty: float | None = Field(default=None, ge=-2, le=2)
    frequency_penalty: float | None = Field(default=None, ge=-2, le=2)
    seed: int | None = None
    stop: str | list[str] | None = None
    user: str | None = None
    logit_bias: dict[str, int] | None = None
    response_format: dict[str, Any] | None = None
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | None = None
    stream_options: dict[str, Any] | None = None

    @field_validator("max_tokens", mode="before")
    @classmethod
    def _normalize_max_tokens(cls, value: Any) -> Any:
        if value == "" or value == {} or value is None:
            return None
        return value

    def to_openai_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in self.messages],
        }
        optional = [
            "temperature",
            "max_tokens",
            "stream",
            "top_p",
            "n",
            "presence_penalty",
            "frequency_penalty",
            "seed",
            "stop",
            "user",
            "logit_bias",
            "response_format",
            "tools",
            "tool_choice",
            "stream_options",
        ]
        for field in optional:
            value = getattr(self, field, None)
            if value is not None:
                kwargs[field] = value
        return kwargs


# ---------------------------------------------------------------------------
# OpenAI-compatible endpoints
# ---------------------------------------------------------------------------

@app.get("/health")
def health() -> dict[str, Any]:
    config = load_config()
    all_models = sorted({m for p in config.providers for m in p.models})
    return {
        "status": "ok",
        "providers": len(config.providers),
        "provider_ids": [p.id for p in config.providers],
        "total_models": len(all_models),
        "models": all_models,
    }


@app.get("/v1/models")
def list_models() -> dict[str, Any]:
    config = load_config()
    seen: dict[str, str] = {}
    for provider in config.providers:
        for model in provider.models:
            if model not in seen:
                seen[model] = f"provider-{provider.id}"
    data = [
        {
            "id": model,
            "object": "model",
            "created": int(time.time()),
            "owned_by": owner,
        }
        for model, owner in sorted(seen.items())
    ]
    return {"object": "list", "data": data}


@app.post("/v1/chat/completions")
async def chat_completions(req: ChatCompletionsRequest) -> Any:
    try:
        if req.stream:
            generator, provider_id = await _stream_chat(req)
            return StreamingResponse(
                generator,
                media_type="text/event-stream",
                headers={"X-Provider-Id": str(provider_id)},
            )
        response, provider_id = await failover_chat_completion(
            **req.to_openai_kwargs(),
        )
        result = _to_openai_response(response, req.model)
        result["_provider_id"] = provider_id
        return result
    except ModelNotConfiguredError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (AuthenticationError, RateLimitError, APIConnectionError, APIError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=503, detail=str(exc)) from exc


async def _stream_chat(req: ChatCompletionsRequest):
    """Returns (async_generator, provider_id) for streaming chat completions.

    The provider_id reflects the actual provider that succeeds in opening
    the stream after any failover attempts.
    """
    kwargs = req.to_openai_kwargs()
    kwargs["stream"] = True
    response, provider_id = await failover_chat_completion(**kwargs)

    async def stream_generator():
        try:
            async for chunk in response:
                data = chunk.model_dump_json(exclude_unset=True)
                yield f"data: {data}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:  # noqa: BLE001
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"

    return stream_generator, provider_id


def _to_openai_response(response: Any, model: str) -> dict[str, Any]:
    choice = response.choices[0]
    return {
        "id": response.id,
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": choice.index,
                "message": {
                    "role": choice.message.role,
                    "content": choice.message.content or "",
                },
                "finish_reason": choice.finish_reason,
            }
        ],
        "usage": {
            "prompt_tokens": getattr(response.usage, "prompt_tokens", 0)
            if response.usage
            else 0,
            "completion_tokens": getattr(response.usage, "completion_tokens", 0)
            if response.usage
            else 0,
            "total_tokens": getattr(response.usage, "total_tokens", 0)
            if response.usage
            else 0,
        },
    }
