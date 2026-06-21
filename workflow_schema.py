from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from workflow_events import StreamEvent, StreamEventType


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class PortType(str, Enum):
    string = "string"
    number = "number"
    boolean = "boolean"
    object = "object"
    array = "array"
    any = "any"


class NodeKind(str, Enum):
    start = "start"
    llm = "llm"
    knowledge = "knowledge"
    condition = "condition"
    tool = "tool"
    http = "http"
    script = "script"


class NodeStatus(str, Enum):
    ready = "ready"
    draft = "draft"
    running = "running"
    success = "success"
    error = "error"


class VersionState(str, Enum):
    draft = "draft"
    published = "published"
    archived = "archived"


class WorkflowStatus(str, Enum):
    draft = "draft"
    published = "published"


class WorkflowPort(BaseModel):
    id: str
    label: str
    type: PortType = PortType.string


class KeyValueItem(BaseModel):
    enabled: bool = True
    key: str = ""
    value: str = ""
    description: str = ""


class LlmNodeConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = "qwen-plus"
    systemPrompt: str = "请根据输入内容完成当前节点任务，并输出结构化结果。"
    temperature: float | None = None
    maxTokens: int | None = None
    providerLabel: str | None = None


class KnowledgeNodeConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    collection: str = "default_knowledge_base"
    topK: int = Field(default=5, gt=0)
    filter: dict[str, Any] | None = None


class HttpAuthConfig(BaseModel):
    type: Literal["none", "bearer", "basic", "apiKey"] = "none"
    token: str = ""
    keyName: str = "Authorization"
    username: str = ""
    password: str = ""


class HttpRetryConfig(BaseModel):
    enabled: bool = False
    count: int = Field(default=0, ge=0)
    intervalMs: int = Field(default=1000, ge=0)


class HttpExtractConfig(BaseModel):
    statusPath: str = "status"
    headersPath: str = "headers"
    bodyPath: str = "body"


class HttpNodeConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"] = "GET"
    url: str = ""
    description: str = ""
    auth: HttpAuthConfig = Field(default_factory=HttpAuthConfig)
    queryParams: list[KeyValueItem] = Field(default_factory=list)
    headers: list[KeyValueItem] = Field(default_factory=list)
    bodyType: Literal["none", "json", "form", "x-www-form-urlencoded", "raw"] = "json"
    body: str = ""
    timeout: int = Field(default=30, gt=0)
    followRedirects: bool = True
    retry: HttpRetryConfig = Field(default_factory=HttpRetryConfig)
    responseType: Literal["json", "text", "blob", "auto"] = "json"
    successStatusCodes: str = "200-299"
    extract: HttpExtractConfig = Field(default_factory=HttpExtractConfig)


class ScriptNodeConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    runtime: Literal["python3"] = "python3"
    timeout: int = Field(default=30, gt=0)
    previousScript: str = ""
    script: str = "def main(payload, context):\n    return {\"payload\": payload, \"context\": context}\n"


class ConditionNodeConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    rules: list[str] = Field(default_factory=list)
    expression: str | None = None
    defaultOutput: str | None = None


def validate_node_config(kind: NodeKind, config: dict[str, Any]) -> dict[str, Any]:
    if kind == NodeKind.llm:
        return LlmNodeConfig.model_validate(config).model_dump(mode="json", exclude_none=True)
    if kind == NodeKind.knowledge:
        return KnowledgeNodeConfig.model_validate(config).model_dump(mode="json", exclude_none=True)
    if kind == NodeKind.http:
        normalized = dict(config)
        if "method" in normalized:
            normalized["method"] = str(normalized["method"]).upper()
        return HttpNodeConfig.model_validate(normalized).model_dump(mode="json", exclude_none=True)
    if kind == NodeKind.script:
        return ScriptNodeConfig.model_validate(config).model_dump(mode="json", exclude_none=True)
    if kind == NodeKind.condition:
        return ConditionNodeConfig.model_validate(config).model_dump(mode="json", exclude_none=True)
    return config


class WorkflowNode(BaseModel):
    id: str
    kind: NodeKind
    label: str
    status: NodeStatus = NodeStatus.ready
    inputs: list[WorkflowPort] = Field(default_factory=list)
    outputs: list[WorkflowPort] = Field(default_factory=list)
    config: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_kind_config(self) -> "WorkflowNode":
        self.config = validate_node_config(self.kind, self.config)
        return self


class WorkflowEdge(BaseModel):
    id: str = Field(default_factory=lambda: new_id("edge"))
    source: str
    target: str
    sourceHandle: str | None = None
    targetHandle: str | None = None
    label: str | None = None


class GenerationHistoryEntry(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    changedNodes: list[str] = Field(default_factory=list)
    changedEdges: list[str] = Field(default_factory=list)
    createdAt: str = Field(default_factory=utc_now_iso)


class WorkflowVersion(BaseModel):
    id: str = Field(default_factory=lambda: new_id("ver"))
    number: int = 1
    state: VersionState = VersionState.draft
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)
    publishedAt: str | None = None


class WorkflowMetadata(BaseModel):
    generatedBy: str | None = None
    prompt: str | None = None
    reusable: bool = True
    tags: list[str] = Field(default_factory=list)


class WorkflowDsl(BaseModel):
    id: str = Field(default_factory=lambda: new_id("wf"))
    workflowId: str | None = None
    name: str
    version: str = "0.1.0"
    draftVersionId: str | None = None
    publishedVersionId: str | None = None
    status: WorkflowStatus = WorkflowStatus.draft
    versionInfo: WorkflowVersion = Field(default_factory=WorkflowVersion)
    nodes: list[WorkflowNode] = Field(default_factory=list)
    edges: list[WorkflowEdge] = Field(default_factory=list)
    generationHistory: list[GenerationHistoryEntry] = Field(default_factory=list)
    metadata: WorkflowMetadata = Field(default_factory=WorkflowMetadata)

    @model_validator(mode="after")
    def normalize_and_validate_graph(self) -> "WorkflowDsl":
        if self.workflowId is None:
            self.workflowId = self.id
        if self.draftVersionId is None and self.versionInfo.state == VersionState.draft:
            self.draftVersionId = self.versionInfo.id

        node_ids = {node.id for node in self.nodes}
        if len(node_ids) != len(self.nodes):
            raise ValueError("node id 必须唯一")

        output_handles = {
            (node.id, port.id)
            for node in self.nodes
            for port in node.outputs
        }
        input_handles = {
            (node.id, port.id)
            for node in self.nodes
            for port in node.inputs
        }

        for edge in self.edges:
            if edge.source not in node_ids:
                raise ValueError(f"edge {edge.id} 的 source 节点不存在")
            if edge.target not in node_ids:
                raise ValueError(f"edge {edge.id} 的 target 节点不存在")
            if edge.sourceHandle and (edge.source, edge.sourceHandle) not in output_handles:
                raise ValueError(f"edge {edge.id} 的 sourceHandle 不存在")
            if edge.targetHandle and (edge.target, edge.targetHandle) not in input_handles:
                raise ValueError(f"edge {edge.id} 的 targetHandle 不存在")

        return self


class WorkflowRecord(BaseModel):
    workflowId: str
    name: str
    draftVersionId: str | None = None
    publishedVersionId: str | None = None
    versions: dict[str, WorkflowDsl] = Field(default_factory=dict)
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)


class SaveWorkflowRequest(BaseModel):
    workflow: WorkflowDsl


class PublishWorkflowRequest(BaseModel):
    versionId: str | None = None


class GenerateWorkflowRequest(BaseModel):
    prompt: str
    workflowId: str | None = None
    name: str | None = None
    model: str | None = None
    temperature: float = Field(default=0.5, ge=0, le=2)
    enableThinking: bool = False
    currentWorkflow: WorkflowDsl | None = None


class ScriptRunRequest(BaseModel):
    script: str
    inputs: dict[str, Any] = Field(default_factory=dict)
    timeout: int = 30


class ScriptRunResult(BaseModel):
    ok: bool
    result: Any = None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None


class WorkflowRunRequest(BaseModel):
    workflow: WorkflowDsl | None = None
    versionId: str | None = None
    input: dict[str, Any] = Field(default_factory=dict)


class HttpNodeTestRequest(BaseModel):
    config: dict[str, Any]
    payload: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)
