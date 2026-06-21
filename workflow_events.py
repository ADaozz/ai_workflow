from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


LLM_EVENT_TYPES = {
    "node",
    "edge",
    "node.updated",
    "edge.updated",
    "node.deleted",
    "edge.deleted",
    "done",
}

SERVER_EVENT_TYPES = {
    "reasoning",
    "workflow",
    "validate",
    "repair",
    "done",
    "error",
}

StreamEventType = Literal[
    "reasoning",
    "workflow",
    "node",
    "edge",
    "node.updated",
    "edge.updated",
    "node.deleted",
    "edge.deleted",
    "validate",
    "repair",
    "done",
    "error",
]


class StreamEvent(BaseModel):
    type: StreamEventType
    data: dict[str, Any] = Field(default_factory=dict)

    @field_validator("data")
    @classmethod
    def require_data(cls, value: dict[str, Any]) -> dict[str, Any]:
        return value or {}


def is_llm_allowed_event(event_type: str) -> bool:
    return event_type in LLM_EVENT_TYPES

