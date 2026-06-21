from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from typing import Any

import httpx


def get_field(value: Any, field: str, default: Any = None) -> Any:
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(field, default)
    return getattr(value, field, default)


def first_present(value: Any, fields: tuple[str, ...]) -> Any:
    for field in fields:
        candidate = get_field(value, field)
        if candidate is not None:
            return candidate
    provider_fields = get_field(value, "provider_specific_fields")
    if isinstance(provider_fields, dict):
        for field in fields:
            candidate = provider_fields.get(field)
            if candidate is not None:
                return candidate
    return None


def gateway_base_url() -> str:
    return os.getenv("WORKFLOW_GATEWAY_BASE_URL", "http://127.0.0.1:8000/v1").rstrip("/")


def gateway_api_key() -> str | None:
    return os.getenv("WORKFLOW_GATEWAY_API_KEY") or os.getenv("LLM_API_KEY")


class GatewayStreamClient:
    async def stream_chat(self, payload: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        headers = {"content-type": "application/json"}
        api_key = gateway_api_key()
        if api_key:
            headers["authorization"] = f"Bearer {api_key}"

        timeout = float(os.getenv("WORKFLOW_GATEWAY_TIMEOUT_SECONDS", "300"))
        async with httpx.AsyncClient(timeout=timeout) as client:
            async with client.stream(
                "POST",
                f"{gateway_base_url()}/chat/completions",
                headers=headers,
                json=payload,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    chunk = json.loads(data)
                    if "error" in chunk:
                        raise RuntimeError(chunk["error"].get("message") or chunk["error"])
                    yield chunk
