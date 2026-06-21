"""Minimal environment-backed settings used by chat_openai_with_reasoning.py."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMSettings:
    model: str | None = os.getenv("LLM_MODEL")
    api_key: str | None = os.getenv("LLM_API_KEY")
    base_url: str | None = os.getenv("LLM_BASE_URL")
    timeout_seconds: float | None = (
        float(os.environ["LLM_TIMEOUT_SECONDS"])
        if os.getenv("LLM_TIMEOUT_SECONDS")
        else None
    )


@dataclass(frozen=True)
class Settings:
    llm: LLMSettings


def get_settings() -> Settings:
    return Settings(llm=LLMSettings())
