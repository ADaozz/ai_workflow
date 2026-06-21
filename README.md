# AI 工作流编排平台

这是一个 Vue3 + FastAPI 的 AI 驱动工作流编排原型，核心目标是让用户通过自然语言持续生成、修改、校验和运行工作流 DSL。前端负责可视化编辑和即时渲染，后端负责调用本地 LLM Gateway、流式解析 DSL 事件、自动修复、版本管理和节点执行。

## 核心能力

- AI 流式生成工作流：生成过程中节点、连线、删除、更新事件会立即推送到前端画布。
- 同流程对话记忆：后端保存 `generationHistory`，每次生成都会带上当前 DSL 和最近生成对话。
- 增量编辑：AI 不重建完整流程，只输出本次新增、修改、删除所需的 DSL 事件。
- DSL 校验与自动修复：后端应用事件后校验 DSL，失败时默认最多触发 2 轮 AI 修复。
- 安全增量应用：删除节点/连线事件会先暂存，新增和修复稳定后再提交，避免简单增量生成把现有画布拆坏。
- 中文可见思考：可见 `reasoning_content` 只展示中文短句，英文规则复述会被兜底为中文提示。
- 保存不等于发布：保存生成新的草稿版本，发布指定版本，支持回滚和版本 diff。
- 新建画布：支持空白画布和样例画布；未保存时新建会弹窗提示保存或放弃改动。
- 可折叠工作区：左侧节点栏和右侧节点配置栏都支持折叠，画布会自动扩展。
- 右侧节点配置：LLM、知识库、HTTP、脚本、条件节点配置独立组件化并支持折叠。
- HTTP 节点调试：HTTP 节点提供类似 Postman 的参数配置和后端测试接口。
- 脚本节点执行：本地 Python 环境执行 `main(payload, context)`，暂未沙箱化，但接口已隔离。
- 执行引擎：支持 script / http / llm 节点真实执行，knowledge 目前返回占位结果；旧数据里的 start 节点保留兼容。

## 技术栈

前端：

- Vue3
- Vue Flow：画布、节点、拖拽、连线、缩放、小地图
- ELKjs：自动整理布局
- Pinia：编辑状态
- Zod：前端 DSL 校验
- Element Plus / lucide-vue-next：UI 与图标

后端：

- FastAPI
- LiteLLM：OpenAI-compatible LLM Gateway
- SQLAlchemy + SQLite：流程、版本、历史、运行日志
- Alembic：数据库迁移骨架
- Pydantic：DSL、事件、节点配置校验
- httpx：Gateway、HTTP 节点执行

## 目录结构

```text
.
├── frontend/                       # Vue3 前端
│   └── src/
│       ├── components/             # 页面组件
│       ├── components/config/      # 节点配置面板拆分组件
│       ├── lib/                    # DSL schema、API client、布局、事件协议
│       └── stores/                 # Pinia workflow store
├── alembic/                        # 数据库迁移
├── .workflow_data/                 # 本地 SQLite/旧 JSON 数据
├── llm_gateway.py                  # OpenAI-compatible Gateway + workflow API 挂载
├── workflow_api.py                 # 工作流 REST/SSE API
├── workflow_schema.py              # Workflow DSL、强类型节点配置
├── workflow_events.py              # 正式事件协议
├── workflow_prompt.py              # AI 生成/修复提示词构建
├── gateway_stream.py               # Gateway streaming client
├── workflow_event_applier.py       # AI 事件应用与 DSL 校验
├── workflow_repair.py              # AI 自动修复 agent
├── workflow_generation_service.py  # 工作流生成编排服务
├── workflow_generator.py           # 兼容导出层
├── workflow_db.py                  # SQLAlchemy models/session
├── workflow_store.py               # 保存、发布、回滚、版本、运行日志
├── workflow_executor.py            # 工作流执行器
├── http_node_runner.py             # HTTP 节点执行/测试
└── script_runner.py                # 本地 Python 脚本执行器
```

## 环境准备

当前项目使用 Python 3.13 和 Node.js/Vite。

后端依赖：

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

前端依赖：

```bash
cd frontend
npm install
```

## LLM Gateway 配置

不要把真实 API Key 写入仓库。推荐放到本机用户配置：

```bash
mkdir -p ~/.config/llm-gateway
chmod 700 ~/.config/llm-gateway
$EDITOR ~/.config/llm-gateway/env
chmod 600 ~/.config/llm-gateway/env
```

示例：

```bash
LITELLM_API_BASE=https://dashscope.aliyuncs.com/compatible-mode/v1
LITELLM_MODEL_PREFIX=openai/
LITELLM_ALLOWED_MODELS=qwen3.5-plus,qwen3.7-plus,qwen-plus
LITELLM_API_KEYS=primary-key,backup-key-1
LITELLM_ENABLE_THINKING=true

WORKFLOW_GATEWAY_BASE_URL=http://127.0.0.1:8000/v1
WORKFLOW_DATABASE_URL=sqlite:///.workflow_data/workflows.db
WORKFLOW_REPAIR_MAX_ATTEMPTS=2
```

可选客户端鉴权：

```bash
GATEWAY_API_KEYS=local-key-1,local-key-2
```

如果设置了 `GATEWAY_API_KEYS`，请求 Gateway 时需要：

```http
Authorization: Bearer local-key-1
```

## 启动开发环境

启动后端：

```bash
source .venv/bin/activate
uvicorn llm_gateway:app --host 0.0.0.0 --port 8000
```

启动前端：

```bash
cd frontend
npm run dev
```

默认地址：

- 前端：`http://localhost:5173/`
- 后端健康检查：`http://127.0.0.1:8000/healthz`
- OpenAI-compatible Gateway：`http://127.0.0.1:8000/v1`
- 工作流 API：`http://127.0.0.1:8000/api/workflows`

## 构建与检查

前端构建：

```bash
cd frontend
npm run build
```

后端语法检查：

```bash
source .venv/bin/activate
python -m py_compile \
  workflow_schema.py workflow_events.py workflow_db.py workflow_store.py \
  workflow_prompt.py gateway_stream.py workflow_event_applier.py \
  workflow_repair.py workflow_generation_service.py workflow_generator.py \
  http_node_runner.py workflow_executor.py workflow_api.py llm_gateway.py script_runner.py
```

## AI 生成数据流

```text
用户输入自然语言需求
        ↓
前端 POST /api/workflows/generate/stream
        ↓
WorkflowGenerationService
        ↓
WorkflowPromptBuilder 构建中文提示词
        ↓
GatewayStreamClient 调用 /v1/chat/completions
        ↓
LLM 流式输出 NDJSON 事件
        ↓
WorkflowEventApplier 增量应用事件
        ↓
Pydantic 校验 DSL
        ↓
失败时 WorkflowRepairAgent 默认最多修复 2 轮
        ↓
保存草稿版本，SSE done 返回最终 DSL
```

生成链路补充约束：

- `workflowId`、`versionId`、流程名称等元数据由后端维护，LLM 不参与生成。
- AI 输出删除事件时，后端先暂存删除，等新增节点/连线和修复完成后再真正提交删除。
- 可见思考必须是中文，最多展示短句摘要；如果上游返回英文推理标题或长篇规则复述，后端会输出中文兜底提示。
- 脚本节点的 `script` 必须是合法 JSON 字符串，换行写成 `\n`，不能输出裸 Python 多行代码。

## LLM 事件协议

AI 只允许输出这些事件：

```json
{"type":"node","data":{"node":{}}}
{"type":"edge","data":{"edge":{}}}
{"type":"node.updated","data":{"node":{}}}
{"type":"edge.updated","data":{"edge":{}}}
{"type":"node.deleted","data":{"id":"node_id","reason":"不再需要"}}
{"type":"edge.deleted","data":{"id":"edge_id","reason":"业务路径调整"}}
{"type":"done","data":{}}
```

后端维护 `workflowId`、`versionId`、`name`、保存版本等元数据。LLM 不应该生成这些字段。

节点类型：

- `llm`
- `knowledge`
- `condition`
- `http`
- `script`

`start` 和 `tool` 节点前后端都已从新建入口和 AI 生成提示词中隐藏，仅保留旧数据兼容。

## DSL 约束

节点基础结构：

```json
{
  "id": "node_id",
  "kind": "llm",
  "label": "大模型回复",
  "status": "draft",
  "inputs": [{"id": "input", "label": "输入", "type": "string"}],
  "outputs": [{"id": "output", "label": "输出", "type": "string"}],
  "config": {}
}
```

连线基础结构：

```json
{
  "id": "edge_id",
  "source": "source_node_id",
  "target": "target_node_id",
  "sourceHandle": "output_port_id",
  "targetHandle": "input_port_id",
  "label": "传递数据"
}
```

校验规则：

- node id 唯一。
- edge 的 source/target 必须引用存在的节点。
- edge 的 sourceHandle 必须引用 source 节点已有输出端口。
- edge 的 targetHandle 必须引用 target 节点已有输入端口。
- AI 不生成 position/style/Vue Flow 字段。
- 空白画布允许 `nodes: []`，便于从零开始手动拖拽或让 AI 增量生成。

## 前端交互

- 左侧节点组件栏支持折叠，折叠后保留图标入口。
- 右侧节点配置栏支持折叠，折叠后保留窄栏入口，画布区域自动扩展。
- 左侧节点目录不再提供“开始”节点，避免新增无实际业务作用的节点。
- 顶部“新建画布”支持选择“空白画布”或“样例画布”。
- 如果当前流程未保存，新建画布和刷新页面都会先弹窗提醒，可选择保存或放弃改动。
- 画布节点和连线支持选中后按 `Delete` / `Backspace` 删除，也支持右键菜单删除。
- 流程列表会展示已保存、已发布流程，并标记当前页面正在编辑的流程。

## 节点配置

LLM 节点：

```json
{
  "model": "qwen-plus",
  "systemPrompt": "请根据输入内容完成当前节点任务。",
  "temperature": 0.2,
  "maxTokens": 2048
}
```

Knowledge 节点：

```json
{
  "collection": "客服知识库",
  "topK": 5
}
```

HTTP 节点：

```json
{
  "method": "POST",
  "url": "https://api.example.com/action",
  "auth": {"type": "none", "token": "", "keyName": "Authorization"},
  "queryParams": [],
  "headers": [{"enabled": true, "key": "Content-Type", "value": "application/json"}],
  "bodyType": "json",
  "body": "{\"input\":\"{{payload}}\"}",
  "timeout": 30,
  "followRedirects": true,
  "retry": {"enabled": false, "count": 0, "intervalMs": 1000},
  "responseType": "json",
  "successStatusCodes": "200-299",
  "extract": {"statusPath": "status", "headersPath": "headers", "bodyPath": "body"}
}
```

Script 节点：

```json
{
  "runtime": "python3",
  "timeout": 30,
  "previousScript": "",
  "script": "def main(payload, context):\n    return {\"result\": payload}\n"
}
```

## 保存、发布和版本

保存：

- 调用 `POST /api/workflows`
- 每次保存都会创建新的 draft version。
- 保存后流程状态仍是未发布。

发布：

- 调用 `POST /api/workflows/{workflow_id}/publish`
- 可以发布指定 `versionId`。
- 发布不会阻止后续继续保存新的草稿。

回滚：

- 调用 `POST /api/workflows/{workflow_id}/rollback/{version_id}`
- 从历史版本新建一个草稿版本。

版本对比：

- 调用 `GET /api/workflows/{workflow_id}/diff?left=ver_a&right=ver_b`

## 常用 API

流程列表：

```http
GET /api/workflows
```

获取流程：

```http
GET /api/workflows/{workflow_id}
```

保存草稿：

```http
POST /api/workflows
Content-Type: application/json

{"workflow": { "...": "WorkflowDsl" }}
```

发布版本：

```http
POST /api/workflows/{workflow_id}/publish
Content-Type: application/json

{"versionId": "ver_xxx"}
```

删除流程：

```http
DELETE /api/workflows/{workflow_id}
```

AI 流式生成：

```http
POST /api/workflows/generate/stream
Content-Type: application/json

{
  "prompt": "新增一个脚本节点，做敏感词拦截",
  "model": "qwen3.5-plus",
  "temperature": 0.5,
  "enableThinking": true,
  "currentWorkflow": { "...": "WorkflowDsl" }
}
```

HTTP 节点测试：

```http
POST /api/workflows/http/test
Content-Type: application/json

{
  "config": { "...": "HttpNodeConfig" },
  "payload": {},
  "context": {}
}
```

脚本节点测试：

```http
POST /api/workflows/script/run
Content-Type: application/json

{
  "script": "def main(payload, context):\n    return {\"result\": payload}\n",
  "inputs": {"payload": {"a": 1}, "context": {}},
  "timeout": 5
}
```

执行工作流：

```http
POST /api/workflows/{workflow_id}/execute
Content-Type: application/json

{
  "workflow": { "...": "WorkflowDsl" },
  "input": {"query": "用户问题"}
}
```

## OpenAI-compatible Gateway

后端同时暴露 OpenAI-compatible chat completions：

```http
POST /v1/chat/completions
GET /v1/models
```

支持原生思考模式开关：

```json
{
  "model": "qwen3.5-plus",
  "stream": true,
  "enable_thinking": true,
  "messages": [{"role": "user", "content": "你好"}]
}
```

当上游模型返回推理内容时：

- 非流式：`choices[].message.reasoning_content`
- 流式：`choices[].delta.reasoning_content`

关闭思考模式时，客户端应传：

```json
{"enable_thinking": false}
```

`/v1/chat/completions` 会原样转给 LiteLLM 上游，不改变模型原生思考模式。工作流生成接口 `/api/workflows/generate/stream` 只会对展示给用户的 reasoning 文本做中文短句兜底，不改变 Gateway 的原生请求语义。

## LangChain 兼容客户端

项目保留 `ChatOpenAIWithReasoning`，用于在 LangChain 流式调用里保留 `reasoning_content`：

```python
from chat_openai_with_reasoning import ChatOpenAIWithReasoning

llm = ChatOpenAIWithReasoning(
    model="qwen3.5-plus",
    api_key="local-test-key",
    base_url="http://127.0.0.1:8000/v1",
    streaming=True,
    stream_usage=True,
    temperature=0,
    extra_body={"enable_thinking": True},
)
```

测试：

```bash
source .venv/bin/activate
python test_chatopenai_gateway_reasoning.py --start-gateway --port 8002 --gateway-url http://127.0.0.1:8002
```

预期输出包含：

```text
saw_reasoning=True
saw_answer=True
```

## 数据库

默认数据库：

```text
.workflow_data/workflows.db
```

旧版 JSON 数据：

```text
.workflow_data/workflows.json
```

首次初始化 SQLAlchemy store 时，如果 SQLite 为空，会自动导入旧 JSON 数据。旧数据里重复的版本 ID 会自动加流程后缀避免冲突。

Alembic 迁移：

```bash
alembic upgrade head
```

当前代码也会在启动时调用 `Base.metadata.create_all()`，方便本地原型直接运行。

## 当前限制

- Script 节点直接在本地 Python 环境执行，尚未做容器/沙箱隔离。
- Knowledge 节点执行层暂未接入真实知识库，只返回空检索占位结果。
- Workflow executor 当前是基础拓扑执行，不包含复杂分支路由、重试、取消和并发调度。
- 前端生产包体积较大，后续可以按 Vue Flow、Element Plus、编辑器面板做动态拆包。

## 后续建议

- 用 Alembic 管理真实生产迁移，逐步减少 `create_all()` 依赖。
- 为执行引擎补充条件分支、变量上下文、运行追踪、节点重试和取消。
- 为 HTTP 节点增加请求历史、环境变量、密钥脱敏和响应断言。
- 为 Script 节点接入容器隔离或受限执行环境。
- 为 workflow versions 增加前端 diff/回滚 UI。
