"""Test ChatOpenAIWithReasoning streaming reasoning through the local gateway.

Required:
    .env.local with LITELLM_API_KEYS, or export LITELLM_API_KEYS manually.

Run with automatic gateway startup:
    .venv/bin/python test_chatopenai_gateway_reasoning.py --start-gateway

Or test an already running gateway:
    .venv/bin/python test_chatopenai_gateway_reasoning.py
"""

from __future__ import annotations

import argparse
import atexit
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from dotenv import load_dotenv

from chat_openai_with_reasoning import ChatOpenAIWithReasoning


DEFAULT_GATEWAY_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_DASHSCOPE_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_CLIENT_MODEL = "qwen3.5-plus"
DEFAULT_GATEWAY_API_KEY = "local-test-key"
ENV_FILES = (
    Path("~/.config/llm-gateway/env").expanduser(),
    Path(".env.local"),
)

for env_file in ENV_FILES:
    load_dotenv(env_file, override=False)


def wait_for_health(base_url: str, timeout_seconds: float = 30.0) -> None:
    deadline = time.time() + timeout_seconds
    url = f"{base_url.rstrip('/')}/healthz"
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
        time.sleep(0.5)
    raise RuntimeError(f"Gateway did not become healthy at {url}: {last_error}")


def start_gateway(args: argparse.Namespace) -> subprocess.Popen[str]:
    upstream_api_keys = os.getenv("LITELLM_API_KEYS") or os.getenv("LITELLM_API_KEY")
    if not upstream_api_keys:
        raise RuntimeError("Missing LITELLM_API_KEYS or LITELLM_API_KEY")

    env = os.environ.copy()
    env.setdefault("LITELLM_API_KEYS", upstream_api_keys)
    env.setdefault("LITELLM_API_BASE", DEFAULT_DASHSCOPE_BASE_URL)
    env.setdefault("LITELLM_MODEL_PREFIX", "openai/")
    env.setdefault("LITELLM_ALLOWED_MODELS", "qwen3.5-plus,qwen3.7-plus,qwen-plus")
    env.setdefault("LITELLM_ENABLE_THINKING", "true")
    env.setdefault("GATEWAY_API_KEYS", args.gateway_api_key)

    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "llm_gateway:app",
            "--host",
            args.host,
            "--port",
            str(args.port),
        ],
        env=env,
        text=True,
    )
    atexit.register(process.terminate)
    wait_for_health(args.gateway_url)
    return process


def stream_model(args: argparse.Namespace) -> Iterator[tuple[str, str]]:
    llm = ChatOpenAIWithReasoning(
        model=args.client_model,
        api_key=args.gateway_api_key,
        base_url=f"{args.gateway_url.rstrip('/')}/v1",
        streaming=True,
        stream_usage=True,
        temperature=0,
        extra_body={"enable_thinking": True},
        timeout=120,
    )

    messages = [
        SystemMessage(content="你是一个严谨的中文助手。"),
        HumanMessage(
            content=(
                "请先简短思考，再回答：9.11 和 9.9 哪个数字更大？"
                "回答最后只给出明确结论。"
            )
        ),
    ]

    for chunk in llm.stream(messages):
        reasoning = chunk.additional_kwargs.get("reasoning_content")
        if reasoning:
            yield "reasoning", reasoning
        if chunk.content:
            yield "answer", str(chunk.content)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-gateway", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--gateway-url", default=DEFAULT_GATEWAY_BASE_URL)
    parser.add_argument("--gateway-api-key", default=DEFAULT_GATEWAY_API_KEY)
    parser.add_argument("--client-model", default=DEFAULT_CLIENT_MODEL)
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    process: subprocess.Popen[str] | None = None
    if args.start_gateway:
        process = start_gateway(args)

    saw_reasoning = False
    saw_answer = False
    try:
        print("== streaming ==")
        for kind, text in stream_model(args):
            if kind == "reasoning":
                saw_reasoning = True
            else:
                saw_answer = True
            print(text, end="", flush=True)
        print()
    finally:
        if process is not None:
            process.terminate()
            process.wait(timeout=10)

    print(f"saw_reasoning={saw_reasoning}")
    print(f"saw_answer={saw_answer}")
    return 0 if saw_reasoning and saw_answer else 1


if __name__ == "__main__":
    raise SystemExit(main())
