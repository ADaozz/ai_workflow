from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from pydantic import ValidationError

from workflow_events import StreamEvent
from workflow_prompt import normalize_llm_model
from workflow_schema import WorkflowDsl, WorkflowEdge, WorkflowNode


class WorkflowEventApplier:
    def apply_line(
        self,
        line: str,
        workflow: WorkflowDsl,
        stage_deletes: bool = False,
    ) -> list[StreamEvent]:
        try:
            raw = json.loads(line)
            normalized = _normalize_raw_event(raw)
            event = StreamEvent.model_validate(normalized)
        except (json.JSONDecodeError, ValidationError, ValueError) as exc:
            return [
                StreamEvent(
                    type="repair",
                    data={"message": f"忽略无法解析的生成片段: {exc}", "raw": line},
                )
            ]
        return list(self.apply_event(event, workflow, normalized, stage_deletes=stage_deletes))

    def apply_event(
        self,
        event: StreamEvent,
        workflow: WorkflowDsl,
        raw: dict[str, Any] | None = None,
        stage_deletes: bool = False,
    ) -> Iterator[StreamEvent]:
        raw_event = raw or event.model_dump(mode="json")
        if event.type == "workflow":
            yield StreamEvent(
                type="repair",
                data={"message": "已忽略 AI 输出的工作流元数据，workflowId 由后端维护", "raw": event.data},
            )
            return

        if event.type == "node":
            yield from self._apply_node(event, workflow, raw_event)
            return

        if event.type == "edge":
            yield from self._apply_edge(event, workflow, raw_event, update=False)
            return

        if event.type == "node.updated":
            yield from self._apply_node_update(event, workflow, raw_event)
            return

        if event.type == "edge.updated":
            yield from self._apply_edge(event, workflow, raw_event, update=True)
            return

        if event.type == "node.deleted":
            if stage_deletes:
                yield from self._stage_node_delete(event, workflow)
                return
            yield from self._apply_node_delete(event, workflow)
            return

        if event.type == "edge.deleted":
            if stage_deletes:
                yield from self._stage_edge_delete(event, workflow)
                return
            yield from self._apply_edge_delete(event, workflow)
            return

        if event.type == "done":
            return

        yield event

    def _apply_node(
        self,
        event: StreamEvent,
        workflow: WorkflowDsl,
        raw: dict[str, Any],
    ) -> Iterator[StreamEvent]:
        try:
            node = WorkflowNode.model_validate(_normalize_node_payload(event.data["node"]))
            existing_index = next(
                (index for index, existing in enumerate(workflow.nodes) if existing.id == node.id),
                None,
            )
            if existing_index is not None:
                workflow.nodes[existing_index] = node
                yield StreamEvent(type="node.updated", data={"node": node.model_dump(mode="json")})
                yield StreamEvent(type="validate", data={"ok": True, "target": node.id, "message": f"已更新节点：{node.label}"})
                return
            workflow.nodes.append(node)
            yield StreamEvent(type="node", data={"node": node.model_dump(mode="json")})
            yield StreamEvent(type="validate", data={"ok": True, "target": node.id, "message": f"已新增节点：{node.label}"})
        except (KeyError, ValidationError, ValueError) as exc:
            yield StreamEvent(type="repair", data={"message": str(exc), "raw": event.data, "pendingEvent": raw})

    def _apply_node_update(
        self,
        event: StreamEvent,
        workflow: WorkflowDsl,
        raw: dict[str, Any],
    ) -> Iterator[StreamEvent]:
        try:
            node = WorkflowNode.model_validate(_normalize_node_payload(event.data["node"]))
            existing_index = next(
                (index for index, existing in enumerate(workflow.nodes) if existing.id == node.id),
                None,
            )
            if existing_index is None:
                workflow.nodes.append(node)
                yield StreamEvent(type="node", data={"node": node.model_dump(mode="json")})
            else:
                workflow.nodes[existing_index] = node
                yield StreamEvent(type="node.updated", data={"node": node.model_dump(mode="json")})
            yield StreamEvent(type="validate", data={"ok": True, "target": node.id, "message": f"已应用节点变更：{node.label}"})
        except (KeyError, ValidationError, ValueError) as exc:
            yield StreamEvent(type="repair", data={"message": str(exc), "raw": event.data, "pendingEvent": raw})

    def _apply_edge(
        self,
        event: StreamEvent,
        workflow: WorkflowDsl,
        raw: dict[str, Any],
        update: bool,
    ) -> Iterator[StreamEvent]:
        try:
            edge = WorkflowEdge.model_validate(event.data["edge"])
            candidate = workflow.model_copy(deep=True)
            existing_index = next(
                (index for index, existing in enumerate(candidate.edges) if existing.id == edge.id),
                None,
            )
            if existing_index is None:
                candidate.edges.append(edge)
            else:
                candidate.edges[existing_index] = edge
            WorkflowDsl.model_validate(candidate.model_dump())
            if existing_index is None:
                workflow.edges.append(edge)
                yield StreamEvent(type="edge", data={"edge": edge.model_dump(mode="json")})
            else:
                workflow.edges[existing_index] = edge
                yield StreamEvent(type="edge.updated", data={"edge": edge.model_dump(mode="json")})
            yield StreamEvent(type="validate", data={"ok": True, "target": edge.id, "message": f"已应用连线：{edge.label or edge.id}"})
        except (KeyError, ValidationError, ValueError) as exc:
            data = {"message": str(exc), "raw": event.data}
            if not update:
                data["pendingEvent"] = raw
            yield StreamEvent(type="repair", data=data)

    def _apply_node_delete(self, event: StreamEvent, workflow: WorkflowDsl) -> Iterator[StreamEvent]:
        node_id = str(event.data.get("id") or event.data.get("nodeId") or "")
        if not node_id:
            yield StreamEvent(type="repair", data={"message": "删除节点事件缺少 id", "raw": event.data})
            return
        existing = next((node for node in workflow.nodes if node.id == node_id), None)
        if existing is None:
            yield StreamEvent(type="repair", data={"message": f"节点不存在，无法删除: {node_id}", "raw": event.data})
            return

        candidate = workflow.model_copy(deep=True)
        removed_edges = [
            edge for edge in candidate.edges if edge.source == node_id or edge.target == node_id
        ]
        candidate.nodes = [node for node in candidate.nodes if node.id != node_id]
        candidate.edges = [
            edge for edge in candidate.edges if edge.source != node_id and edge.target != node_id
        ]
        try:
            WorkflowDsl.model_validate(candidate.model_dump())
        except (ValidationError, ValueError) as exc:
            yield StreamEvent(type="repair", data={"message": str(exc), "raw": event.data})
            return

        workflow.nodes = candidate.nodes
        workflow.edges = candidate.edges
        yield StreamEvent(
            type="node.deleted",
            data={
                "id": node_id,
                "label": existing.label,
                "reason": event.data.get("reason"),
                "removedEdges": [edge.model_dump(mode="json") for edge in removed_edges],
            },
        )
        yield StreamEvent(type="validate", data={"ok": True, "target": node_id, "message": f"已删除节点：{existing.label}"})

    def _stage_node_delete(self, event: StreamEvent, workflow: WorkflowDsl) -> Iterator[StreamEvent]:
        node_id = str(event.data.get("id") or event.data.get("nodeId") or "")
        if not node_id:
            yield StreamEvent(type="repair", data={"message": "删除节点事件缺少 id", "raw": event.data})
            return
        existing = next((node for node in workflow.nodes if node.id == node_id), None)
        if existing is None:
            yield StreamEvent(type="repair", data={"message": f"节点不存在，无法删除: {node_id}", "raw": event.data})
            return
        removed_edges = [
            edge for edge in workflow.edges if edge.source == node_id or edge.target == node_id
        ]
        yield StreamEvent(
            type="node.deleted",
            data={
                "id": node_id,
                "label": existing.label,
                "reason": event.data.get("reason"),
                "removedEdges": [edge.model_dump(mode="json") for edge in removed_edges],
                "_staged": True,
            },
        )

    def _apply_edge_delete(self, event: StreamEvent, workflow: WorkflowDsl) -> Iterator[StreamEvent]:
        edge_id = str(event.data.get("id") or event.data.get("edgeId") or "")
        if not edge_id:
            yield StreamEvent(type="repair", data={"message": "删除连线事件缺少 id", "raw": event.data})
            return
        existing = next((edge for edge in workflow.edges if edge.id == edge_id), None)
        if existing is None:
            yield StreamEvent(type="repair", data={"message": f"连线不存在，无法删除: {edge_id}", "raw": event.data})
            return

        candidate = workflow.model_copy(deep=True)
        candidate.edges = [edge for edge in candidate.edges if edge.id != edge_id]
        try:
            WorkflowDsl.model_validate(candidate.model_dump())
        except (ValidationError, ValueError) as exc:
            yield StreamEvent(type="repair", data={"message": str(exc), "raw": event.data})
            return

        workflow.edges = candidate.edges
        yield StreamEvent(
            type="edge.deleted",
            data={
                "id": edge_id,
                "label": existing.label,
                "source": existing.source,
                "target": existing.target,
                "reason": event.data.get("reason"),
            },
        )
        yield StreamEvent(type="validate", data={"ok": True, "target": edge_id, "message": f"已删除连线：{existing.label or edge_id}"})

    def _stage_edge_delete(self, event: StreamEvent, workflow: WorkflowDsl) -> Iterator[StreamEvent]:
        edge_id = str(event.data.get("id") or event.data.get("edgeId") or "")
        if not edge_id:
            yield StreamEvent(type="repair", data={"message": "删除连线事件缺少 id", "raw": event.data})
            return
        existing = next((edge for edge in workflow.edges if edge.id == edge_id), None)
        if existing is None:
            yield StreamEvent(type="repair", data={"message": f"连线不存在，无法删除: {edge_id}", "raw": event.data})
            return
        yield StreamEvent(
            type="edge.deleted",
            data={
                "id": edge_id,
                "label": existing.label,
                "source": existing.source,
                "target": existing.target,
                "reason": event.data.get("reason"),
                "_staged": True,
            },
        )


def is_pending_edge_repair(event: StreamEvent) -> bool:
    if event.type != "repair" or "pendingEvent" not in event.data:
        return False
    message = str(event.data.get("message", ""))
    return "source 节点不存在" in message or "target 节点不存在" in message


def _normalize_raw_event(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("生成事件必须是 JSON object")

    if raw.get("done") is True:
        return {"type": "done", "data": {}}

    for event_type, payload_key in (
        ("node", "node"),
        ("edge", "edge"),
        ("node.updated", "node"),
        ("edge.updated", "edge"),
    ):
        if event_type in raw and isinstance(raw[event_type], dict):
            return {"type": event_type, "data": {payload_key: raw[event_type]}}

    for event_type in ("node.deleted", "edge.deleted"):
        if event_type in raw and isinstance(raw[event_type], dict):
            return {"type": event_type, "data": raw[event_type]}

    event_type = raw.get("type")
    if not isinstance(event_type, str):
        return raw

    if event_type == "done":
        return {"type": "done", "data": raw.get("data") or {}}

    if isinstance(raw.get("data"), dict):
        data = dict(raw["data"])
    else:
        data = {}

    if event_type in {"node", "node.updated"}:
        if "node" not in data:
            node = data if {"id", "kind", "label"} & set(data) else {
                key: value for key, value in raw.items() if key not in {"type", "data"}
            }
            if node:
                data["node"] = node
        return {"type": event_type, "data": data}

    if event_type in {"edge", "edge.updated"}:
        if "edge" not in data:
            edge = data if {"id", "source", "target"} & set(data) else {
                key: value for key, value in raw.items() if key not in {"type", "data"}
            }
            if edge:
                data["edge"] = edge
        return {"type": event_type, "data": data}

    if event_type in {"node.deleted", "edge.deleted"}:
        if not data:
            data = {key: value for key, value in raw.items() if key not in {"type", "data"}}
        if "node" in data and isinstance(data["node"], dict):
            data = data["node"]
        if "edge" in data and isinstance(data["edge"], dict):
            data = data["edge"]
        return {"type": event_type, "data": data}

    return raw


def _normalize_node_payload(raw_node: dict[str, Any]) -> dict[str, Any]:
    node = dict(raw_node)
    config = dict(node.get("config") or {})
    kind = str(node.get("kind") or "")

    if kind == "llm":
        config["model"] = normalize_llm_model(config.get("model"))
        if not config.get("systemPrompt"):
            config["systemPrompt"] = (
                config.get("prompt")
                or config.get("instruction")
                or config.get("template")
                or "请根据输入内容完成当前节点任务，并输出结构化结果。"
            )
        config.pop("prompt", None)

    if kind == "knowledge":
        if not config.get("collection"):
            config["collection"] = (
                config.get("knowledgeBase")
                or config.get("knowledgeBaseId")
                or config.get("database")
                or "default_knowledge_base"
            )
        try:
            top_k = int(config.get("topK", config.get("top_k", 5)))
        except (TypeError, ValueError):
            top_k = 5
        config["topK"] = max(top_k, 1)

    if kind == "script":
        config["runtime"] = "python3"
        try:
            timeout = int(config.get("timeout", 30))
        except (TypeError, ValueError):
            timeout = 30
        config["timeout"] = max(timeout, 1)
        config.setdefault("previousScript", "")
        config.setdefault(
            "script",
            "def main(payload, context):\n    return {\"payload\": payload, \"context\": context}\n",
        )

    if kind == "http":
        config["method"] = str(config.get("method", "POST")).upper()
        auth = config.get("auth")
        if not isinstance(auth, dict):
            auth = {}
        auth.setdefault("type", "none")
        auth.setdefault("token", "")
        auth.setdefault("keyName", "Authorization")
        auth.setdefault("username", "")
        auth.setdefault("password", "")
        config["auth"] = auth
        config.setdefault("queryParams", [])
        config.setdefault("headers", [{"enabled": True, "key": "Content-Type", "value": "application/json", "description": ""}])
        config.setdefault("bodyType", "json")
        config.setdefault("body", "")
        try:
            timeout = int(config.get("timeout", 30))
        except (TypeError, ValueError):
            timeout = 30
        config["timeout"] = max(timeout, 1)
        config.setdefault("followRedirects", True)
        retry = config.get("retry")
        if not isinstance(retry, dict):
            retry = {}
        retry.setdefault("enabled", False)
        retry["count"] = max(int(retry.get("count", 0) or 0), 0)
        retry["intervalMs"] = max(int(retry.get("intervalMs", 1000) or 0), 0)
        config["retry"] = retry
        config.setdefault("responseType", "json")
        config.setdefault("successStatusCodes", "200-299")
        extract = config.get("extract")
        if not isinstance(extract, dict):
            extract = {}
        extract.setdefault("statusPath", "status")
        extract.setdefault("headersPath", "headers")
        extract.setdefault("bodyPath", "body")
        config["extract"] = extract

    node["config"] = config
    node.setdefault("inputs", [])
    node.setdefault("outputs", [])
    node.setdefault("status", "draft")
    return node
