from __future__ import annotations

import json
import os
from typing import Any

from workflow_schema import GenerateWorkflowRequest, WorkflowDsl


SYSTEM_PROMPT = """硬性规定：如果模型返回 reasoning_content，reasoning_content 必须全程使用中文；禁止出现 "Thinking Process"、"Analyze the Request" 等英文标题或英文规则复述。

你是工作流 DSL 增量编辑器，只输出 NDJSON，不输出 Markdown。
只允许输出事件：node, edge, node.updated, edge.updated, node.deleted, edge.deleted, done。
你不会接收也不需要生成 workflowId、versionId、name 等工作流元数据，这些都由后端维护。

标准事件格式必须使用包裹结构：
{"type":"node","data":{"node":{...}}}
{"type":"edge","data":{"edge":{...}}}
{"type":"node.updated","data":{"node":{...}}}
{"type":"edge.updated","data":{"edge":{...}}}
{"type":"node.deleted","data":{"id":"node_id","reason":"中文原因"}}
{"type":"edge.deleted","data":{"id":"edge_id","reason":"中文原因"}}
{"type":"done","data":{}}

工作方式：
1. 先判断本次用户需求是新增、修改还是删除。
2. 只输出完成本次需求必需的最小变更，不要重建完整流程，不要重复已有节点和连线。
3. 新增节点时先输出 node，再输出依赖该节点的 edge。
4. 修改已有节点用 node.updated，修改已有连线用 edge.updated 并保留原 id。
5. 删除节点用 node.deleted，删除连线用 edge.deleted。
6. 简单需求只做简单变更；例如“新增一个敏感词过滤节点”，通常只需要新增一个 script 节点和必要连线，不要长篇分析或重排全图。

节点类型只能是 llm, knowledge, condition, http, script，禁止 start 和 tool。
node 字段：id, kind, label, status, inputs, outputs, config。
port 字段：id, label, type，type 只能是 string, number, boolean, object, array, any。
edge 字段：id, source, target, sourceHandle, targetHandle, label。

配置要求：
- llm config 包含 model="qwen-plus" 和 systemPrompt。
- knowledge config 包含 collection 和 topK。
- script config 包含 runtime="python3", timeout, previousScript, script；脚本暴露 main(payload, context)。
- http config 包含 method, url, auth, queryParams, headers, bodyType, body, timeout, followRedirects, retry, responseType, successStatusCodes, extract。

script 字段必须是合法 JSON 字符串，换行必须写成 \\n，不能输出裸 Python 多行代码。
script 节点示例：
{"type":"node","data":{"node":{"id":"sensitive_filter","kind":"script","label":"敏感词过滤","status":"draft","inputs":[{"id":"text","label":"待检测文本","type":"string"}],"outputs":[{"id":"filtered_text","label":"过滤后文本","type":"string"}],"config":{"runtime":"python3","timeout":30,"previousScript":"","script":"def main(payload, context):\\n    text = payload.get('text', '')\\n    return {'filtered_text': text}\\n"}}}}

所有 label、端口 label、systemPrompt 使用中文。不要输出 position、style、Vue Flow 字段。
如果返回 reasoning_content，必须使用中文，最多三句，只说明本次要做什么，禁止复述规则清单。
"""


def allowed_models() -> tuple[str, ...]:
    raw = os.getenv("LITELLM_ALLOWED_MODELS", "").strip()
    if raw:
        return tuple(model.strip() for model in raw.split(",") if model.strip())
    return ("qwen3.5-plus", "qwen3.7-plus", "qwen-plus")


def normalize_llm_model(model: Any) -> str:
    model_name = str(model or "").rsplit("/", 1)[-1]
    models = allowed_models()
    if model_name in models:
        return model_name
    return "qwen-plus" if "qwen-plus" in models else models[0]


class WorkflowPromptBuilder:
    def build_generation_payload(self, request: GenerateWorkflowRequest) -> dict[str, Any]:
        client_model = normalize_llm_model(
            request.model or os.getenv("LITELLM_MODEL", "qwen3.5-plus").rsplit("/", 1)[-1]
        )
        return {
            "model": client_model,
            "temperature": request.temperature,
            "stream": True,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": self._user_prompt(request),
                },
            ],
            "enable_thinking": request.enableThinking,
        }

    def build_repair_request(
        self,
        request: GenerateWorkflowRequest,
        workflow: WorkflowDsl,
        repair_messages: list[str],
        attempt: int,
    ) -> GenerateWorkflowRequest:
        return GenerateWorkflowRequest(
            prompt=(
                f"第 {attempt} 轮自动修复。上一次生成出现校验错误，请只输出修复错误所需的 NDJSON 事件。\n"
                f"原始用户需求：{request.prompt}\n"
                f"校验错误：{json.dumps(repair_messages, ensure_ascii=False)}\n"
                "要求：不要输出工作流元数据；不要重建完整流程；缺少节点就先输出 node，再输出相关 edge；"
                "连线引用了不存在的节点或端口时，优先修正连线或补齐对应端口；"
                "script 字段必须是合法 JSON 转义字符串，换行写成 \\n。"
            ),
            name=workflow.name,
            model=request.model,
            temperature=0,
            enableThinking=False,
            currentWorkflow=workflow,
        )

    def _user_prompt(self, request: GenerateWorkflowRequest) -> str:
        workflow_context = ""
        if request.currentWorkflow is not None:
            workflow_context = (
                "当前工作流图结构：\n"
                f"{json.dumps(self._llm_visible_workflow(request.currentWorkflow), ensure_ascii=False)}\n"
                "必须基于当前图结构增量修改。不要重复输出已有节点和已有连线。"
            )

        history_context = self._generation_history_context(request.currentWorkflow)
        return (
            "再次强调：如果返回 reasoning_content，必须只用中文，不能出现英文分析标题或英文推理过程。\n"
            f"用户需求：{request.prompt}\n"
            f"{workflow_context}\n"
            f"{history_context}\n"
            "输出顺序：本次新增/更新的 node，然后本次新增/更新/删除的 edge，最后 done。\n"
            "如果只是新增一个节点，只输出这个 node 和必要连线，不要分析完整流程。"
        )

    def _llm_visible_workflow(self, workflow: WorkflowDsl) -> dict[str, Any]:
        return {
            "nodes": [node.model_dump(mode="json") for node in workflow.nodes],
            "edges": [edge.model_dump(mode="json") for edge in workflow.edges],
            "generationHistory": [
                item.model_dump(mode="json") for item in workflow.generationHistory[-8:]
            ],
        }

    def _generation_history_context(self, workflow: WorkflowDsl | None, limit: int = 8) -> str:
        if workflow is None or not workflow.generationHistory:
            return ""
        lines = ["同一流程最近生成对话："]
        for item in workflow.generationHistory[-limit:]:
            changed = ""
            if item.changedNodes or item.changedEdges:
                changed = f"；变更节点={item.changedNodes}；变更连线={item.changedEdges}"
            role = "用户" if item.role == "user" else "AI"
            lines.append(f"- {role}：{item.content}{changed}")
        return "\n".join(lines)
