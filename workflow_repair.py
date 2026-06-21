from __future__ import annotations

import json
from collections.abc import AsyncIterator

from gateway_stream import GatewayStreamClient, get_field
from workflow_event_applier import WorkflowEventApplier, is_pending_edge_repair
from workflow_events import StreamEvent
from workflow_prompt import WorkflowPromptBuilder
from workflow_schema import GenerateWorkflowRequest, WorkflowDsl


class WorkflowRepairAgent:
    def __init__(
        self,
        prompt_builder: WorkflowPromptBuilder,
        gateway_client: GatewayStreamClient,
        applier: WorkflowEventApplier,
    ) -> None:
        self.prompt_builder = prompt_builder
        self.gateway_client = gateway_client
        self.applier = applier

    async def repair(
        self,
        request: GenerateWorkflowRequest,
        workflow: WorkflowDsl,
        repair_messages: list[str],
        attempt: int,
    ) -> AsyncIterator[StreamEvent]:
        repair_request = self.prompt_builder.build_repair_request(
            request,
            workflow,
            repair_messages,
            attempt,
        )
        content_buffer = ""
        pending_edges: list[StreamEvent] = []

        async for chunk in self.gateway_client.stream_chat(
            self.prompt_builder.build_generation_payload(repair_request)
        ):
            choice = (get_field(chunk, "choices", []) or [{}])[0]
            delta_obj = get_field(choice, "delta")
            delta = get_field(delta_obj, "content")
            if not delta:
                continue

            content_buffer += str(delta)
            lines = content_buffer.splitlines(keepends=True)
            if lines and not lines[-1].endswith(("\n", "\r")):
                content_buffer = lines.pop()
            else:
                content_buffer = ""

            for raw_line in lines:
                line = raw_line.strip()
                if not line:
                    continue
                for event in self.applier.apply_line(line, workflow):
                    if is_pending_edge_repair(event):
                        pending_edges.append(event)
                        continue
                    yield event
                for event in flush_pending_edges(self.applier, pending_edges, workflow):
                    yield event

        trailing = content_buffer.strip()
        if trailing:
            for event in self.applier.apply_line(trailing, workflow):
                if is_pending_edge_repair(event):
                    pending_edges.append(event)
                    continue
                yield event

        for event in flush_pending_edges(self.applier, pending_edges, workflow, force=True):
            yield event


def flush_pending_edges(
    applier: WorkflowEventApplier,
    pending_edges: list[StreamEvent],
    workflow: WorkflowDsl,
    force: bool = False,
) -> list[StreamEvent]:
    if not pending_edges:
        return []

    emitted: list[StreamEvent] = []
    remaining: list[StreamEvent] = []
    for pending in pending_edges:
        pending_event = pending.data.get("pendingEvent")
        if not isinstance(pending_event, dict):
            if force:
                emitted.append(pending)
            continue

        retry_line = json.dumps(pending_event, ensure_ascii=False)
        retry_still_pending = False
        for event in applier.apply_line(retry_line, workflow):
            if is_pending_edge_repair(event):
                retry_still_pending = True
                if force:
                    emitted.append(
                        StreamEvent(
                            type="repair",
                            data={
                                "message": f"连线等待节点后仍无法校验：{event.data.get('message')}",
                                "raw": event.data.get("raw"),
                            },
                        )
                    )
                continue
            emitted.append(event)

        if retry_still_pending and not force:
            remaining.append(pending)

    pending_edges[:] = remaining
    return emitted
