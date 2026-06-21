from __future__ import annotations

import json
import os
import time
from collections.abc import AsyncIterator
from typing import Any

from pydantic import ValidationError

from gateway_stream import GatewayStreamClient, first_present, get_field
from workflow_event_applier import WorkflowEventApplier, is_pending_edge_repair
from workflow_events import StreamEvent
from workflow_prompt import WorkflowPromptBuilder
from workflow_repair import WorkflowRepairAgent, flush_pending_edges
from workflow_schema import (
    GenerationHistoryEntry,
    GenerateWorkflowRequest,
    WorkflowDsl,
    WorkflowMetadata,
    WorkflowVersion,
    new_id,
    utc_now_iso,
)
from workflow_store import WorkflowStore


def sse(event: str, data: dict[str, Any]) -> bytes:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


class WorkflowStreamGenerator:
    def __init__(self, store: WorkflowStore | None = None) -> None:
        self.store = store or WorkflowStore()
        self.prompt_builder = WorkflowPromptBuilder()
        self.gateway_client = GatewayStreamClient()
        self.applier = WorkflowEventApplier()
        self.repair_agent = WorkflowRepairAgent(
            self.prompt_builder,
            self.gateway_client,
            self.applier,
        )

    async def generate(self, request: GenerateWorkflowRequest) -> AsyncIterator[bytes]:
        workflow = self._initial_workflow(request)
        changed_nodes: list[str] = []
        changed_edges: list[str] = []
        assistant_events: list[str] = []
        repair_messages: list[str] = []
        pending_edges: list[StreamEvent] = []
        staged_deletes: list[StreamEvent] = []
        content_buffer = ""
        reasoning_fallback_sent = False

        yield sse("workflow", {"workflow": workflow.model_dump(mode="json")})

        try:
            async for chunk in self.gateway_client.stream_chat(
                self.prompt_builder.build_generation_payload(request)
            ):
                choice = (get_field(chunk, "choices", []) or [{}])[0]
                delta_obj = get_field(choice, "delta")
                reasoning = first_present(delta_obj, ("reasoning_content", "reasoning"))
                delta = get_field(delta_obj, "content")
                if request.enableThinking and reasoning:
                    visible_reasoning = _visible_chinese_reasoning(str(reasoning))
                    if visible_reasoning:
                        yield sse("reasoning", {"text": visible_reasoning})
                    elif not reasoning_fallback_sent:
                        reasoning_fallback_sent = True
                        yield sse("reasoning", {"text": "正在根据当前画布分析本次增量变更。"})
                if not delta:
                    continue

                content_buffer += str(delta)
                lines = content_buffer.splitlines(keepends=True)
                if lines and not lines[-1].endswith(("\n", "\r")):
                    content_buffer = lines.pop()
                else:
                    content_buffer = ""

                for raw_line in lines:
                    async for event in self._apply_line(raw_line.strip(), workflow, pending_edges, staged_deletes):
                        if event.type == "repair":
                            repair_messages.append(str(event.data.get("message", "")))
                        _record_generation_change(event, changed_nodes, changed_edges, assistant_events)
                        yield sse(event.type, event.data)

            trailing = content_buffer.strip()
            if trailing:
                async for event in self._apply_line(trailing, workflow, pending_edges, staged_deletes):
                    if event.type == "repair":
                        repair_messages.append(str(event.data.get("message", "")))
                    _record_generation_change(event, changed_nodes, changed_edges, assistant_events)
                    yield sse(event.type, event.data)

            for event in flush_pending_edges(self.applier, pending_edges, workflow, force=True):
                if event.type == "repair":
                    repair_messages.append(str(event.data.get("message", "")))
                _record_generation_change(event, changed_nodes, changed_edges, assistant_events)
                yield sse(event.type, event.data)

            async for event in self._repair_until_valid(
                request,
                workflow,
                repair_messages,
                changed_nodes,
                changed_edges,
                assistant_events,
            ):
                yield sse(event.type, event.data)

            if self._validate_workflow(workflow) is None and not _has_actionable_repair_messages(repair_messages):
                for event in self._apply_staged_deletes(staged_deletes, workflow):
                    if event.type == "repair":
                        repair_messages.append(str(event.data.get("message", "")))
                    _record_generation_change(event, changed_nodes, changed_edges, assistant_events)
                    yield sse(event.type, event.data)
            elif staged_deletes:
                yield sse(
                    "repair",
                    {
                        "message": "新增或修复未稳定完成，已保留原有节点和连线，未提交删除事件。",
                    },
                )

            _append_generation_history(workflow, request.prompt, changed_nodes, changed_edges, assistant_events)
            final_workflow = WorkflowDsl.model_validate(workflow.model_dump())
            record = self.store.save_draft(final_workflow)
            yield sse(
                "done",
                {
                    "workflow": final_workflow.model_dump(mode="json"),
                    "workflowId": record.workflowId,
                    "draftVersionId": record.draftVersionId,
                },
            )
        except Exception as exc:
            yield sse(
                "error",
                {
                    "message": str(exc),
                    "type": exc.__class__.__name__,
                    "ts": int(time.time()),
                },
            )

    def _initial_workflow(self, request: GenerateWorkflowRequest) -> WorkflowDsl:
        if request.currentWorkflow is not None:
            workflow = WorkflowDsl.model_validate(request.currentWorkflow.model_dump())
            workflow.metadata.generatedBy = "ai"
            workflow.metadata.prompt = request.prompt
            return workflow

        workflow_id = new_id("wf")
        return WorkflowDsl(
            id=workflow_id,
            workflowId=workflow_id,
            name=request.name or "AI 生成工作流",
            versionInfo=WorkflowVersion(),
            nodes=[],
            edges=[],
            metadata=WorkflowMetadata(generatedBy="ai", prompt=request.prompt),
        )

    async def _apply_line(
        self,
        line: str,
        workflow: WorkflowDsl,
        pending_edges: list[StreamEvent],
        staged_deletes: list[StreamEvent],
    ) -> AsyncIterator[StreamEvent]:
        if not line:
            return
        for event in self.applier.apply_line(line, workflow, stage_deletes=True):
            if event.type in {"node.deleted", "edge.deleted"} and event.data.get("_staged"):
                staged_deletes.append(event)
                continue
            if is_pending_edge_repair(event):
                pending_edges.append(event)
                continue
            yield event
        for event in flush_pending_edges(self.applier, pending_edges, workflow):
            yield event

    def _apply_staged_deletes(
        self,
        staged_deletes: list[StreamEvent],
        workflow: WorkflowDsl,
    ) -> list[StreamEvent]:
        if not staged_deletes:
            return []

        emitted: list[StreamEvent] = []
        seen: set[tuple[str, str]] = set()
        for staged in staged_deletes:
            event_id = str(staged.data.get("id") or "")
            key = (staged.type, event_id)
            if not event_id or key in seen:
                continue
            seen.add(key)
            data = dict(staged.data)
            data.pop("_staged", None)
            event = StreamEvent(type=staged.type, data=data)
            emitted.extend(self.applier.apply_event(event, workflow, stage_deletes=False))

        staged_deletes.clear()
        return emitted

    async def _repair_until_valid(
        self,
        request: GenerateWorkflowRequest,
        workflow: WorkflowDsl,
        repair_messages: list[str],
        changed_nodes: list[str],
        changed_edges: list[str],
        assistant_events: list[str],
    ) -> AsyncIterator[StreamEvent]:
        max_attempts = _repair_max_attempts()
        for attempt in range(1, max_attempts + 1):
            validation_error = self._validate_workflow(workflow)
            if validation_error is None and not repair_messages:
                return
            if validation_error is None and not _has_actionable_repair_messages(repair_messages):
                repair_messages.clear()
                return

            errors = repair_messages[-8:]
            if validation_error is not None:
                errors.append(validation_error)
            yield StreamEvent(
                type="repair",
                data={
                    "message": f"检测到校验错误，AI 正在自动修复（第 {attempt}/{max_attempts} 轮）...",
                    "errors": errors,
                },
            )

            before_error_count = len(repair_messages)
            async for event in self.repair_agent.repair(request, workflow, errors, attempt):
                if event.type == "repair":
                    repair_messages.append(str(event.data.get("message", "")))
                _record_generation_change(event, changed_nodes, changed_edges, assistant_events)
                yield event

            repair_messages[:] = repair_messages[before_error_count:]
            if self._validate_workflow(workflow) is None and not repair_messages:
                yield StreamEvent(type="validate", data={"ok": True, "message": "AI 自动修复完成，DSL 校验通过"})
                return

        final_error = self._validate_workflow(workflow)
        if final_error is not None:
            yield StreamEvent(
                type="repair",
                data={
                    "message": f"AI 自动修复 {max_attempts} 轮后仍未通过校验，已保留当前可恢复 DSL",
                    "errors": [final_error, *repair_messages[-5:]],
                },
            )

    def _validate_workflow(self, workflow: WorkflowDsl) -> str | None:
        try:
            WorkflowDsl.model_validate(workflow.model_dump())
        except (ValidationError, ValueError) as exc:
            return str(exc)
        return None


def _record_generation_change(
    event: StreamEvent,
    changed_nodes: list[str],
    changed_edges: list[str],
    assistant_events: list[str],
) -> None:
    if event.data.get("_staged"):
        return

    if event.type in {"node", "node.updated"}:
        node = event.data.get("node") or {}
        node_id = str(node.get("id") or "")
        label = str(node.get("label") or node_id)
        if node_id and node_id not in changed_nodes:
            changed_nodes.append(node_id)
        action = "新增节点" if event.type == "node" else "更新节点"
        assistant_events.append(f"{action}：{label}")
    if event.type in {"edge", "edge.updated"}:
        edge = event.data.get("edge") or {}
        edge_id = str(edge.get("id") or "")
        if edge_id and edge_id not in changed_edges:
            changed_edges.append(edge_id)
        action = "新增连线" if event.type == "edge" else "更新连线"
        label = edge.get("label") or f"{edge.get('source')} -> {edge.get('target')}"
        assistant_events.append(f"{action}：{label}")
    if event.type == "node.deleted":
        node_id = str(event.data.get("id") or "")
        if node_id and node_id not in changed_nodes:
            changed_nodes.append(node_id)
        for edge in event.data.get("removedEdges") or []:
            edge_id = str(edge.get("id") or "")
            if edge_id and edge_id not in changed_edges:
                changed_edges.append(edge_id)
        assistant_events.append(f"删除节点：{event.data.get('label') or node_id}")
    if event.type == "edge.deleted":
        edge_id = str(event.data.get("id") or "")
        if edge_id and edge_id not in changed_edges:
            changed_edges.append(edge_id)
        assistant_events.append(f"删除连线：{event.data.get('label') or edge_id}")


def _append_generation_history(
    workflow: WorkflowDsl,
    prompt: str,
    changed_nodes: list[str],
    changed_edges: list[str],
    assistant_events: list[str],
) -> None:
    now = utc_now_iso()
    summary = "；".join(assistant_events[:12])
    if not summary:
        summary = "本次未产生可应用的节点或连线变更。"
    workflow.generationHistory.extend(
        [
            GenerationHistoryEntry(role="user", content=prompt, createdAt=now),
            GenerationHistoryEntry(
                role="assistant",
                content=summary,
                changedNodes=changed_nodes,
                changedEdges=changed_edges,
                createdAt=now,
            ),
        ]
    )
    workflow.generationHistory = workflow.generationHistory[-40:]


def _has_actionable_repair_messages(messages: list[str]) -> bool:
    actionable_markers = (
        "source 节点不存在",
        "target 节点不存在",
        "sourceHandle 不存在",
        "targetHandle 不存在",
        "节点不存在",
        "端口",
        "缺少 id",
    )
    return any(any(marker in message for marker in actionable_markers) for message in messages)


def _repair_max_attempts() -> int:
    try:
        return max(1, min(int(os.getenv("WORKFLOW_REPAIR_MAX_ATTEMPTS", "2")), 3))
    except ValueError:
        return 2


def _visible_chinese_reasoning(text: str) -> str | None:
    stripped = text.strip()
    if not stripped:
        return None

    lowered = stripped.lower()
    english_markers = (
        "thinking process",
        "analyze the request",
        "workflow dsl",
        "output format",
        "allowed events",
        "implementation strategy",
        "constraint",
        "requirements",
    )
    if any(marker in lowered for marker in english_markers):
        return None

    cjk_count = sum(1 for char in stripped if "\u4e00" <= char <= "\u9fff")
    alpha_count = sum(1 for char in stripped if char.isalpha())
    if alpha_count and cjk_count / max(alpha_count, 1) < 0.35:
        return None

    return _limit_reasoning_text(stripped)


def _limit_reasoning_text(text: str) -> str:
    sentences: list[str] = []
    current = ""
    for char in text:
        current += char
        if char in "。！？\n":
            sentence = current.strip()
            if sentence:
                sentences.append(sentence)
            current = ""
        if len(sentences) >= 3:
            break
    if len(sentences) < 3 and current.strip():
        sentences.append(current.strip())

    limited = "".join(sentences[:3]).strip()
    if len(limited) > 180:
        limited = limited[:180].rstrip() + "..."
    return limited
