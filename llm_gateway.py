"""OpenAI-compatible LLM gateway backed by the LiteLLM SDK.

Run:
    uvicorn llm_gateway:app --host 0.0.0.0 --port 8000

The gateway intentionally keeps the response envelope OpenAI-compatible while
preserving reasoning tokens in the vendor-compatible `reasoning_content` field.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from litellm import acompletion

from workflow_api import router as workflow_router

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - python-dotenv is installed via litellm.
    load_dotenv = None


app = FastAPI(title="LiteLLM OpenAI-Compatible Gateway", version="0.1.0")
app.include_router(workflow_router)

OPENAI_COMPATIBLE_OBJECT = "chat.completion"
OPENAI_COMPATIBLE_CHUNK_OBJECT = "chat.completion.chunk"
DEFAULT_ALLOWED_MODELS = ("qwen3.5-plus", "qwen3.7-plus", "qwen-plus")
ENV_FILES = (
    Path("~/.config/llm-gateway/env").expanduser(),
    Path(".env.local"),
)

if load_dotenv is not None:
    for env_file in ENV_FILES:
        load_dotenv(env_file, override=False)


def _configured_api_keys() -> set[str]:
    raw = os.getenv("GATEWAY_API_KEYS", "").strip()
    if not raw:
        return set()
    return {key.strip() for key in raw.split(",") if key.strip()}


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    return token.strip()


async def _require_gateway_auth(authorization: str | None) -> None:
    allowed = _configured_api_keys()
    if not allowed:
        return
    token = _bearer_token(authorization)
    if token not in allowed:
        raise HTTPException(status_code=401, detail="API key 不合法")


def _jsonable(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if hasattr(value, "model_dump"):
        return _jsonable(value.model_dump(exclude_none=True))
    if hasattr(value, "dict"):
        return _jsonable(value.dict())
    return value


def _get_field(value: Any, field: str, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(field, default)
    return getattr(value, field, default)


def _first_present(value: Any, fields: tuple[str, ...]) -> Any:
    for field in fields:
        candidate = _get_field(value, field)
        if candidate is not None:
            return candidate
    provider_fields = _get_field(value, "provider_specific_fields")
    if isinstance(provider_fields, dict):
        for field in fields:
            candidate = provider_fields.get(field)
            if candidate is not None:
                return candidate
    return None


def _completion_id(prefix: str = "chatcmpl") -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _allowed_models() -> tuple[str, ...]:
    raw = os.getenv("LITELLM_ALLOWED_MODELS", "").strip()
    if not raw:
        return DEFAULT_ALLOWED_MODELS
    return tuple(model.strip() for model in raw.split(",") if model.strip())


def _client_model(payload: dict[str, Any]) -> str:
    model = payload.get("model") or os.getenv("LITELLM_MODEL")
    if not model:
        raise HTTPException(status_code=400, detail="缺少必填字段：model")
    model_name = str(model)
    if "/" in model_name:
        model_name = model_name.rsplit("/", 1)[-1]
    allowed = _allowed_models()
    if model_name not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的模型：{model_name}。可用模型：{', '.join(allowed)}",
        )
    return model_name


def _upstream_model(client_model: str) -> str:
    configured_model = os.getenv("LITELLM_MODEL")
    if configured_model and configured_model.rsplit("/", 1)[-1] == client_model:
        return configured_model

    prefix = os.getenv("LITELLM_MODEL_PREFIX", "openai/").strip()
    if not prefix:
        return client_model
    if not prefix.endswith("/"):
        prefix = f"{prefix}/"
    return f"{prefix}{client_model}"


def _upstream_api_keys() -> list[str | None]:
    raw_keys = os.getenv("LITELLM_API_KEYS", "").strip()
    if raw_keys:
        return [key.strip() for key in raw_keys.split(",") if key.strip()]

    single_key = os.getenv("LITELLM_API_KEY")
    if single_key:
        return [single_key]

    return [None]


def _base_litellm_kwargs(payload: dict[str, Any]) -> dict[str, Any]:
    kwargs = dict(payload)
    kwargs["model"] = _upstream_model(_client_model(payload))
    kwargs.pop("api_key", None)
    kwargs.pop("enable_thinking", None)

    api_base = os.getenv("LITELLM_API_BASE")
    api_version = os.getenv("LITELLM_API_VERSION")
    if api_base:
        kwargs["api_base"] = api_base
    if api_version:
        kwargs["api_version"] = api_version

    extra_body = dict(kwargs.get("extra_body") or {})
    requested_enable_thinking = _requested_enable_thinking(payload)
    if requested_enable_thinking is None:
        default_enable_thinking = os.getenv("LITELLM_ENABLE_THINKING", "true").lower()
        requested_enable_thinking = default_enable_thinking in {"1", "true", "yes", "on"}
    extra_body["enable_thinking"] = requested_enable_thinking
    kwargs["extra_body"] = extra_body

    return kwargs


def _requested_enable_thinking(payload: dict[str, Any]) -> bool | None:
    if "enable_thinking" in payload:
        return _coerce_bool(payload["enable_thinking"])
    extra_body = payload.get("extra_body")
    if isinstance(extra_body, dict) and "enable_thinking" in extra_body:
        return _coerce_bool(extra_body["enable_thinking"])
    return None


def _coerce_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _with_api_key(kwargs: dict[str, Any], api_key: str | None) -> dict[str, Any]:
    keyed_kwargs = dict(kwargs)
    if api_key:
        keyed_kwargs["api_key"] = api_key
    return keyed_kwargs


def _normalize_finish_reason(reason: Any) -> str | None:
    if reason is None:
        return None
    return str(reason)


def _normalize_message(message: Any) -> dict[str, Any]:
    normalized: dict[str, Any] = {
        "role": _get_field(message, "role", "assistant"),
        "content": _get_field(message, "content"),
    }

    reasoning_content = _first_present(message, ("reasoning_content", "reasoning"))
    if reasoning_content is not None:
        normalized["reasoning_content"] = reasoning_content

    tool_calls = _get_field(message, "tool_calls")
    if tool_calls is not None:
        normalized["tool_calls"] = _jsonable(tool_calls)

    function_call = _get_field(message, "function_call")
    if function_call is not None:
        normalized["function_call"] = _jsonable(function_call)

    return normalized


def _normalize_delta(delta: Any) -> dict[str, Any]:
    normalized: dict[str, Any] = {}

    role = _get_field(delta, "role")
    if role is not None:
        normalized["role"] = role

    content = _get_field(delta, "content")
    if content is not None:
        normalized["content"] = content

    reasoning_content = _first_present(delta, ("reasoning_content", "reasoning"))
    if reasoning_content is not None:
        normalized["reasoning_content"] = reasoning_content

    tool_calls = _get_field(delta, "tool_calls")
    if tool_calls is not None:
        normalized["tool_calls"] = _jsonable(tool_calls)

    function_call = _get_field(delta, "function_call")
    if function_call is not None:
        normalized["function_call"] = _jsonable(function_call)

    return normalized


def _normalize_usage(usage: Any) -> dict[str, int] | None:
    if usage is None:
        return None
    usage_dict = _jsonable(usage)
    if not isinstance(usage_dict, dict):
        return None
    return {
        "prompt_tokens": int(usage_dict.get("prompt_tokens") or 0),
        "completion_tokens": int(usage_dict.get("completion_tokens") or 0),
        "total_tokens": int(usage_dict.get("total_tokens") or 0),
    }


def _normalize_non_stream_response(response: Any, model: str) -> dict[str, Any]:
    response_id = _get_field(response, "id") or _completion_id()
    created = int(_get_field(response, "created") or time.time())
    choices = _get_field(response, "choices", []) or []

    normalized_choices: list[dict[str, Any]] = []
    for index, choice in enumerate(choices):
        message = _get_field(choice, "message")
        normalized_choices.append(
            {
                "index": int(_get_field(choice, "index", index) or index),
                "message": _normalize_message(message),
                "finish_reason": _normalize_finish_reason(
                    _get_field(choice, "finish_reason")
                ),
            }
        )

    usage = _normalize_usage(_get_field(response, "usage"))
    payload: dict[str, Any] = {
        "id": response_id,
        "object": OPENAI_COMPATIBLE_OBJECT,
        "created": created,
        "model": str(_get_field(response, "model", model) or model),
        "choices": normalized_choices,
        "usage": usage,
    }
    return payload


def _normalize_stream_chunk(chunk: Any, model: str) -> dict[str, Any]:
    response_id = _get_field(chunk, "id") or _completion_id()
    created = int(_get_field(chunk, "created") or time.time())
    choices = _get_field(chunk, "choices", []) or []

    normalized_choices: list[dict[str, Any]] = []
    for index, choice in enumerate(choices):
        delta = _get_field(choice, "delta")
        normalized_choices.append(
            {
                "index": int(_get_field(choice, "index", index) or index),
                "delta": _normalize_delta(delta),
                "finish_reason": _normalize_finish_reason(
                    _get_field(choice, "finish_reason")
                ),
            }
        )

    payload: dict[str, Any] = {
        "id": response_id,
        "object": OPENAI_COMPATIBLE_CHUNK_OBJECT,
        "created": created,
        "model": str(_get_field(chunk, "model", model) or model),
        "choices": normalized_choices,
    }

    usage = _normalize_usage(_get_field(chunk, "usage"))
    if usage is not None:
        payload["usage"] = usage

    return payload


def _sse(payload: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n".encode(
        "utf-8"
    )


def _done_sse() -> bytes:
    return b"data: [DONE]\n\n"


async def _iter_litellm_stream(stream: Any) -> AsyncIterator[Any]:
    if hasattr(stream, "__aiter__"):
        async for chunk in stream:
            yield chunk
        return

    for chunk in stream:
        yield chunk


async def _stream_completion(payload: dict[str, Any]) -> AsyncIterator[bytes]:
    kwargs = _base_litellm_kwargs(payload)
    kwargs["stream"] = True
    client_model = _client_model(payload)
    errors: list[Exception] = []

    for api_key in _upstream_api_keys():
        yielded_any = False
        try:
            stream = await acompletion(**_with_api_key(kwargs, api_key))
            async for chunk in _iter_litellm_stream(stream):
                normalized = _normalize_stream_chunk(chunk, client_model)
                if normalized["choices"] or "usage" in normalized:
                    yielded_any = True
                    yield _sse(normalized)
            yield _done_sse()
            return
        except Exception as exc:
            errors.append(exc)
            if yielded_any:
                break

    last_error = errors[-1] if errors else RuntimeError("没有配置上游 API key")
    error_payload = {
        "error": {
            "message": str(last_error),
            "type": last_error.__class__.__name__,
            "param": None,
            "code": None,
        }
    }
    yield _sse(error_payload)
    yield _done_sse()


async def _completion_with_failover(kwargs: dict[str, Any]) -> Any:
    errors: list[Exception] = []
    for api_key in _upstream_api_keys():
        try:
            return await acompletion(**_with_api_key(kwargs, api_key))
        except Exception as exc:
            errors.append(exc)

    last_error = errors[-1] if errors else RuntimeError("没有配置上游 API key")
    raise last_error


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models")
async def list_models(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    await _require_gateway_auth(authorization)
    return {
        "object": "list",
        "data": [
            {
                "id": model,
                "object": "model",
                "created": 0,
                "owned_by": "llm-gateway",
            }
            for model in _allowed_models()
        ],
    }


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Any:
    await _require_gateway_auth(authorization)

    try:
        payload = await request.json()
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="请求体不是合法 JSON") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体必须是 JSON object")
    if "messages" not in payload or not isinstance(payload["messages"], list):
        raise HTTPException(status_code=400, detail="缺少必填字段：messages")

    stream = bool(payload.get("stream"))
    if stream:
        return StreamingResponse(
            _stream_completion(payload),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    kwargs = _base_litellm_kwargs(payload)
    kwargs["stream"] = False
    client_model = _client_model(payload)
    try:
        response = await _completion_with_failover(kwargs)
    except Exception as exc:
        return JSONResponse(
            status_code=502,
            content={
                "error": {
                    "message": str(exc),
                    "type": exc.__class__.__name__,
                    "param": None,
                    "code": None,
                }
            },
        )
    return JSONResponse(_normalize_non_stream_response(response, client_model))
