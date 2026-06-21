import type { NodeKind, WorkflowNode } from './workflowSchema'
import {
  Boxes,
  Brain,
  Cable,
  Code2,
  Database,
  GitBranch,
  type LucideIcon
} from 'lucide-vue-next'

export type NodeMeta = {
  kind: NodeKind
  label: string
  icon: LucideIcon
  accent: string
  accentSoft: string
}

export const nodeCatalog: NodeMeta[] = [
  { kind: 'llm', label: '大模型', icon: Brain, accent: '#8b5cf6', accentSoft: 'rgba(139,92,246,.2)' },
  { kind: 'knowledge', label: '知识库检索', icon: Database, accent: '#ffb690', accentSoft: 'rgba(255,182,144,.16)' },
  { kind: 'condition', label: '条件分支', icon: GitBranch, accent: '#38bdf8', accentSoft: 'rgba(56,189,248,.16)' },
  { kind: 'http', label: 'HTTP 请求', icon: Cable, accent: '#c4b5fd', accentSoft: 'rgba(196,181,253,.16)' },
  { kind: 'script', label: '脚本执行', icon: Code2, accent: '#67e8f9', accentSoft: 'rgba(103,232,249,.16)' }
]

export const customNodeMeta = {
  icon: Boxes,
  accent: '#94a3b8',
  accentSoft: 'rgba(148,163,184,.16)'
}

export function getNodeMeta(kind: NodeKind): NodeMeta {
  return nodeCatalog.find((item) => item.kind === kind) ?? nodeCatalog[1]
}

export function makeNode(kind: NodeKind, index: number): WorkflowNode {
  const meta = getNodeMeta(kind)
  const base = `${kind}_${index}`

  if (kind === 'llm') {
    return {
      id: base,
      kind,
      label: '大模型回复',
      status: 'ready',
      inputs: [
        { id: 'input_prompt', label: '用户问题', type: 'string' },
        { id: 'context', label: '检索上下文', type: 'object' }
      ],
      outputs: [{ id: 'final_response', label: '最终回复', type: 'string' }],
      config: { model: 'qwen-plus', temperature: 0.2, maxTokens: 2048, systemPrompt: '' }
    }
  }

  if (kind === 'script') {
    return {
      id: base,
      kind,
      label: 'Python 脚本',
      status: 'ready',
      inputs: [
        { id: 'payload', label: '输入数据', type: 'object' },
        { id: 'context', label: '上下文', type: 'object' }
      ],
      outputs: [
        { id: 'result', label: '执行结果', type: 'object' },
        { id: 'stdout', label: '标准输出', type: 'string' }
      ],
      config: {
        runtime: 'python3',
        timeout: 30,
        previousScript:
          'def main(payload, context):\n    return {\n        "result": payload\n    }\n',
        script:
          'def main(payload, context):\n    # 在这里处理上游输入，返回 dict 作为节点输出\n    return {\n        "result": payload,\n        "stdout": "ok"\n    }\n'
      }
    }
  }

  if (kind === 'http') {
    return {
      id: base,
      kind,
      label: 'HTTP 请求',
      status: 'ready',
      inputs: [
        { id: 'payload', label: '请求载荷', type: 'object' },
        { id: 'context', label: '上下文变量', type: 'object' }
      ],
      outputs: [
        { id: 'status', label: '状态码', type: 'number' },
        { id: 'headers', label: '响应头', type: 'object' },
        { id: 'body', label: '响应体', type: 'any' },
        { id: 'duration', label: '耗时毫秒', type: 'number' }
      ],
      config: {
        method: 'POST',
        url: 'https://api.example.com/action',
        description: '',
        auth: { type: 'none', token: '', keyName: 'Authorization', username: '', password: '' },
        queryParams: [],
        headers: [{ enabled: true, key: 'Content-Type', value: 'application/json', description: '' }],
        bodyType: 'json',
        body: '{\n  "input": "{{payload}}"\n}',
        timeout: 30,
        followRedirects: true,
        retry: { enabled: false, count: 0, intervalMs: 1000 },
        responseType: 'json',
        successStatusCodes: '200-299',
        extract: {
          statusPath: 'status',
          headersPath: 'headers',
          bodyPath: 'body'
        }
      }
    }
  }

  return {
    id: base,
    kind,
    label: meta.label,
    status: kind === 'knowledge' ? 'draft' : 'ready',
    inputs: kind === 'start' ? [] : [{ id: 'input', label: '输入', type: 'string' }],
    outputs: [{ id: 'output', label: '输出', type: kind === 'knowledge' ? 'object' : 'string' }],
    config: {}
  }
}
