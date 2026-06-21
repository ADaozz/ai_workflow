"""保留 `reasoning_content` 的 OpenAI 兼容版 `ChatOpenAI` 适配器。"""

from __future__ import annotations

from typing import Any

from app_config import get_settings
from langchain_core.messages.ai import AIMessageChunk
from langchain_core.outputs import ChatResult
from langchain_openai import ChatOpenAI


class ChatOpenAIWithReasoning(ChatOpenAI):
    """保留消息参数里 `reasoning_content` 的 `ChatOpenAI` 子类。"""

    def _get_request_payload(self, input_: Any, *, stop: Any = None, **kwargs: Any) -> dict[str, Any]:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        messages = payload.get("messages")
        if isinstance(messages, list):
            for message in messages:
                if not isinstance(message, dict):
                    continue
                if message.get("role") != "assistant":
                    continue
                if not message.get("tool_calls"):
                    continue
                if message.get("reasoning_content") is None:
                    message["reasoning_content"] = ""
        return payload

    def _create_chat_result(self, response: Any, generation_info: dict | None = None) -> ChatResult:
        result = super()._create_chat_result(response, generation_info)
        reasoning_content = None
        reasoning = None
        if isinstance(response, dict):
            choices = response.get("choices") or []
            if choices:
                message = choices[0].get("message") or {}
                reasoning_content = message.get("reasoning_content")
                reasoning = message.get("reasoning")
        else:
            choices = getattr(response, "choices", None) or []
            if choices:
                message = getattr(choices[0], "message", None)
                if message is not None:
                    reasoning_content = getattr(message, "reasoning_content", None)
                    reasoning = getattr(message, "reasoning", None)
        if reasoning_content is not None and result.generations:
            result.generations[0].message.additional_kwargs["reasoning_content"] = reasoning_content
        if reasoning is not None and result.generations:
            result.generations[0].message.additional_kwargs["reasoning"] = reasoning
        return result

    def _convert_chunk_to_generation_chunk(
        self,
        chunk: Any,
        default_chunk_class: type,
        base_generation_info: dict | None,
    ):
        generation_chunk = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        if generation_chunk is None:
            return None

        reasoning_content = None
        reasoning = None
        if isinstance(chunk, dict):
            choices = chunk.get("choices", []) or chunk.get("chunk", {}).get("choices", [])
            if choices:
                delta = choices[0].get("delta") or {}
                reasoning_content = delta.get("reasoning_content")
                reasoning = delta.get("reasoning")
        else:
            choices = getattr(chunk, "choices", None) or []
            if choices:
                delta = getattr(choices[0], "delta", None)
                if delta is not None:
                    reasoning_content = getattr(delta, "reasoning_content", None)
                    reasoning = getattr(delta, "reasoning", None)

        if reasoning_content is not None and isinstance(generation_chunk.message, AIMessageChunk):
            generation_chunk.message.additional_kwargs["reasoning_content"] = reasoning_content
        if reasoning is not None and isinstance(generation_chunk.message, AIMessageChunk):
            generation_chunk.message.additional_kwargs["reasoning"] = reasoning
        return generation_chunk


def build_chat_model(
    model: str | None = None,
    *,
    api_key: str | None = None,
    base_url: str | None = None,
    streaming: bool = True,
    stream_usage: bool = True,
    temperature: float | None = 0.3,
    enable_thinking: bool = True,
) -> ChatOpenAIWithReasoning:
    """创建代理使用的 OpenAI 兼容模型。

    默认值从 Nacos `llm` 配置读取，旧环境变量仅作为临时兼容兜底。

    返回的模型默认开启流式输出和思考模式。
    """
    settings = get_settings().llm

    resolved_model = model or settings.model
    resolved_api_key = api_key or settings.api_key
    resolved_base_url = base_url or settings.base_url

    if not resolved_api_key:
        raise ValueError(
            "缺少 API key。请在 Nacos 的 llm.api_key 中配置，或显式传入 api_key。"
        )
    if not resolved_base_url:
        raise ValueError(
            "缺少 base URL。请在 Nacos 的 llm.base_url 中配置，或显式传入 base_url。"
        )

    kwargs = {
        "model": resolved_model,
        "api_key": resolved_api_key,
        "base_url": resolved_base_url,
        "streaming": streaming,
        "stream_usage": stream_usage,
        "temperature": temperature,
        "extra_body": {"enable_thinking": enable_thinking} if enable_thinking else None,
    }
    if settings.timeout_seconds:
        kwargs["timeout"] = settings.timeout_seconds
    return ChatOpenAIWithReasoning(**kwargs)
