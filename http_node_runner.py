from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from workflow_schema import HttpNodeConfig


TEMPLATE_PATTERN = re.compile(r"\{\{\s*([^}]+?)\s*\}\}")


async def run_http_node(
    config: dict[str, Any],
    payload: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = HttpNodeConfig.model_validate(config)
    if not cfg.url:
        return {"ok": False, "error": "HTTP 节点缺少 URL"}

    variables = {"payload": payload or {}, "context": context or {}}
    url = render_template(cfg.url, variables)
    headers = _enabled_key_values(cfg.headers, variables)
    params = _enabled_key_values(cfg.queryParams, variables)
    _apply_auth(headers, cfg.auth, variables)
    body = _build_body(cfg.bodyType, cfg.body, variables)

    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            timeout=cfg.timeout,
            follow_redirects=cfg.followRedirects,
        ) as client:
            response = await client.request(
                cfg.method,
                url,
                params=params,
                headers=headers,
                **body,
            )
    except Exception as exc:
        return {
            "ok": False,
            "error": str(exc),
            "duration": int((time.perf_counter() - started) * 1000),
        }

    duration = int((time.perf_counter() - started) * 1000)
    response_body = _decode_response(response, cfg.responseType)
    ok = _status_matches(response.status_code, cfg.successStatusCodes)
    return {
        "ok": ok,
        "status": response.status_code,
        "headers": dict(response.headers),
        "body": response_body,
        "duration": duration,
        "error": None if ok else f"HTTP 状态码 {response.status_code} 不在成功范围 {cfg.successStatusCodes}",
    }


def render_template(value: str, variables: dict[str, Any]) -> str:
    def replace(match: re.Match[str]) -> str:
        path = match.group(1).strip()
        resolved = _resolve_path(variables, path)
        if isinstance(resolved, (dict, list)):
            return json.dumps(resolved, ensure_ascii=False)
        return "" if resolved is None else str(resolved)

    return TEMPLATE_PATTERN.sub(replace, value)


def _enabled_key_values(items: list[Any], variables: dict[str, Any]) -> dict[str, str]:
    result: dict[str, str] = {}
    for item in items:
        if item.enabled is False or not item.key:
            continue
        result[render_template(item.key, variables)] = render_template(item.value, variables)
    return result


def _apply_auth(headers: dict[str, str], auth: Any, variables: dict[str, Any]) -> None:
    auth_type = getattr(auth, "type", "none")
    if auth_type == "bearer":
        token = render_template(getattr(auth, "token", ""), variables)
        if token:
            headers["Authorization"] = f"Bearer {token}"
    elif auth_type == "apiKey":
        key_name = render_template(getattr(auth, "keyName", "Authorization"), variables)
        token = render_template(getattr(auth, "token", ""), variables)
        if key_name and token:
            headers[key_name] = token
    elif auth_type == "basic":
        import base64

        username = render_template(getattr(auth, "username", ""), variables)
        password = render_template(getattr(auth, "password", ""), variables)
        token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"


def _build_body(body_type: str, body: str, variables: dict[str, Any]) -> dict[str, Any]:
    rendered = render_template(body or "", variables)
    if body_type == "none":
        return {}
    if body_type == "json":
        if not rendered.strip():
            return {"json": {}}
        try:
            return {"json": json.loads(rendered)}
        except json.JSONDecodeError:
            return {"content": rendered}
    if body_type in {"form", "x-www-form-urlencoded"}:
        try:
            parsed = json.loads(rendered) if rendered.strip() else {}
            if isinstance(parsed, dict):
                return {"data": parsed}
        except json.JSONDecodeError:
            pass
        return {"content": rendered}
    return {"content": rendered}


def _decode_response(response: httpx.Response, response_type: str) -> Any:
    if response_type == "text":
        return response.text
    if response_type == "blob":
        return response.content.decode("utf-8", errors="replace")
    if response_type in {"json", "auto"}:
        try:
            return response.json()
        except ValueError:
            return response.text
    return response.text


def _status_matches(status: int, expression: str) -> bool:
    parts = [part.strip() for part in expression.split(",") if part.strip()]
    if not parts:
        return 200 <= status <= 299
    for part in parts:
        if "-" in part:
            left, _, right = part.partition("-")
            try:
                if int(left) <= status <= int(right):
                    return True
            except ValueError:
                continue
        else:
            try:
                if status == int(part):
                    return True
            except ValueError:
                continue
    return False


def _resolve_path(data: dict[str, Any], path: str) -> Any:
    current: Any = data
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            current = getattr(current, part, None)
        if current is None:
            return None
    return current
