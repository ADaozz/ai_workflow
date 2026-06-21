from __future__ import annotations

import json
import os
from typing import Any

import httpx

from gateway_stream import gateway_api_key, gateway_base_url
from http_node_runner import run_http_node
from script_runner import LocalPythonScriptRunner, ScriptRunner
from workflow_schema import WorkflowDsl, WorkflowNode, new_id, utc_now_iso
from workflow_store import WorkflowStore


class WorkflowExecutor:
    def __init__(
        self,
        store: WorkflowStore,
        script_runner: ScriptRunner | None = None,
    ) -> None:
        self.store = store
        self.script_runner = script_runner or LocalPythonScriptRunner()

    async def run(
        self,
        workflow: WorkflowDsl,
        input_payload: dict[str, Any] | None = None,
        version_id: str | None = None,
    ) -> dict[str, Any]:
        run = {
            "runId": new_id("run"),
            "workflowId": workflow.workflowId or workflow.id,
            "workflowName": workflow.name,
            "versionId": version_id or workflow.draftVersionId or workflow.versionInfo.id,
            "status": "running",
            "input": input_payload or {},
            "output": {},
            "nodeLogs": [],
            "startedAt": utc_now_iso(),
            "finishedAt": None,
            "error": None,
        }
        node_outputs: dict[str, dict[str, Any]] = {}
        context: dict[str, Any] = {"input": input_payload or {}, "nodes": node_outputs}

        try:
            for node in self._topological_nodes(workflow):
                node_input = self._node_input(workflow, node, node_outputs, input_payload or {})
                node_log = {
                    "nodeId": node.id,
                    "nodeLabel": node.label,
                    "nodeKind": node.kind.value if hasattr(node.kind, "value") else str(node.kind),
                    "status": "running",
                    "input": node_input,
                    "output": {},
                    "startedAt": utc_now_iso(),
                    "finishedAt": None,
                    "error": None,
                }
                try:
                    output = await self._run_node(node, node_input, context)
                    node_outputs[node.id] = output
                    context["nodes"] = node_outputs
                    node_log["output"] = output
                    node_log["status"] = "success"
                except Exception as exc:
                    node_log["status"] = "error"
                    node_log["error"] = str(exc)
                    raise
                finally:
                    node_log["finishedAt"] = utc_now_iso()
                    run["nodeLogs"].append(node_log)

            run["status"] = "success"
            run["output"] = {"nodes": node_outputs, "last": next(reversed(node_outputs.values()), {}) if node_outputs else {}}
        except Exception as exc:
            run["status"] = "error"
            run["error"] = str(exc)
        finally:
            run["finishedAt"] = utc_now_iso()

        return self.store.save_run(run)

    def _topological_nodes(self, workflow: WorkflowDsl) -> list[WorkflowNode]:
        nodes = {node.id: node for node in workflow.nodes}
        indegree = {node.id: 0 for node in workflow.nodes}
        outgoing: dict[str, list[str]] = {node.id: [] for node in workflow.nodes}
        for edge in workflow.edges:
            if edge.source in nodes and edge.target in nodes:
                outgoing[edge.source].append(edge.target)
                indegree[edge.target] += 1

        queue = [node_id for node_id, count in indegree.items() if count == 0]
        ordered: list[WorkflowNode] = []
        while queue:
            node_id = queue.pop(0)
            ordered.append(nodes[node_id])
            for target in outgoing[node_id]:
                indegree[target] -= 1
                if indegree[target] == 0:
                    queue.append(target)

        if len(ordered) != len(workflow.nodes):
            raise RuntimeError("工作流存在环，暂不支持执行")
        return ordered

    def _node_input(
        self,
        workflow: WorkflowDsl,
        node: WorkflowNode,
        node_outputs: dict[str, dict[str, Any]],
        input_payload: dict[str, Any],
    ) -> dict[str, Any]:
        values: dict[str, Any] = {}
        for port in node.inputs:
            incoming = [
                edge for edge in workflow.edges if edge.target == node.id and edge.targetHandle == port.id
            ]
            if incoming:
                source = incoming[-1]
                source_output = node_outputs.get(source.source, {})
                values[port.id] = source_output.get(source.sourceHandle or port.id, source_output)
            elif port.id in input_payload:
                values[port.id] = input_payload[port.id]
            else:
                values[port.id] = input_payload
        return values

    async def _run_node(
        self,
        node: WorkflowNode,
        node_input: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        kind = node.kind.value if hasattr(node.kind, "value") else str(node.kind)
        if kind == "start":
            return self._map_outputs(node, node_input or context.get("input", {}))
        if kind == "script":
            result = await self.script_runner.run(
                str(node.config.get("script", "")),
                {"payload": node_input, "context": context},
                int(node.config.get("timeout", 30)),
            )
            if not result.ok:
                raise RuntimeError(result.error or "脚本执行失败")
            output = result.result if isinstance(result.result, dict) else {"result": result.result}
            output.setdefault("stdout", result.stdout)
            output.setdefault("stderr", result.stderr)
            return output
        if kind == "http":
            result = await run_http_node(node.config, node_input, context)
            if not result.get("ok"):
                raise RuntimeError(str(result.get("error") or "HTTP 请求失败"))
            return result
        if kind == "llm":
            content = await self._run_llm(node, node_input)
            first_output = node.outputs[0].id if node.outputs else "output"
            return {first_output: content, "content": content}
        if kind == "knowledge":
            return {
                "context_chunks": [],
                "results": [],
                "message": "知识库执行暂未接入，已返回空检索结果",
            }
        if kind == "condition":
            return self._map_outputs(node, next(iter(node_input.values()), node_input))
        return self._map_outputs(node, node_input)

    async def _run_llm(self, node: WorkflowNode, node_input: dict[str, Any]) -> str:
        headers = {"content-type": "application/json"}
        api_key = gateway_api_key()
        if api_key:
            headers["authorization"] = f"Bearer {api_key}"
        payload = {
            "model": node.config.get("model") or os.getenv("LITELLM_MODEL", "qwen3.5-plus"),
            "temperature": node.config.get("temperature", 0.2),
            "stream": False,
            "messages": [
                {"role": "system", "content": node.config.get("systemPrompt", "请处理当前节点输入。")},
                {"role": "user", "content": json.dumps(node_input, ensure_ascii=False)},
            ],
        }
        if node.config.get("maxTokens"):
            payload["max_tokens"] = node.config["maxTokens"]
        async with httpx.AsyncClient(timeout=float(os.getenv("WORKFLOW_GATEWAY_TIMEOUT_SECONDS", "300"))) as client:
            response = await client.post(f"{gateway_base_url()}/chat/completions", headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        return str(data.get("choices", [{}])[0].get("message", {}).get("content") or "")

    def _map_outputs(self, node: WorkflowNode, value: Any) -> dict[str, Any]:
        if not node.outputs:
            return {"output": value}
        if isinstance(value, dict):
            mapped = {port.id: value.get(port.id, value) for port in node.outputs}
            mapped.update(value)
            return mapped
        return {port.id: value for port in node.outputs}
