import {
  parseWorkflowDsl,
  workflowEdgeSchema,
  workflowNodeSchema,
  type WorkflowDsl,
  type WorkflowEdge,
  type WorkflowNode
} from './workflowSchema'

export const llmWorkflowEventTypes = [
  'node',
  'edge',
  'node.updated',
  'edge.updated',
  'node.deleted',
  'edge.deleted',
  'done'
] as const

export const serverWorkflowEventTypes = ['reasoning', 'workflow', 'validate', 'repair', 'done', 'error'] as const

export type WorkflowGenerationEvent =
  | { type: 'reasoning'; text: string }
  | { type: 'workflow'; workflow: Partial<WorkflowDsl> }
  | { type: 'node'; node: WorkflowNode }
  | { type: 'edge'; edge: WorkflowEdge }
  | { type: 'node.updated'; node: WorkflowNode }
  | { type: 'edge.updated'; edge: WorkflowEdge }
  | { type: 'node.deleted'; id: string; label?: string; reason?: string; removedEdges?: WorkflowEdge[] }
  | { type: 'edge.deleted'; id: string; label?: string; source?: string; target?: string; reason?: string }
  | { type: 'validate'; ok: boolean; target?: string; message?: string }
  | { type: 'repair'; message: string; target?: string; raw?: unknown; errors?: string[] }
  | { type: 'done'; workflow: WorkflowDsl; workflowId?: string; draftVersionId?: string }
  | { type: 'error'; message: string }

export function normalizeWorkflowEvent(event: string, data: any): WorkflowGenerationEvent {
  if (event === 'reasoning') {
    return { type: 'reasoning', text: String(data.text ?? '') }
  }
  if (event === 'workflow') {
    return { type: 'workflow', workflow: data.workflow ?? data }
  }
  if (event === 'node') {
    return { type: 'node', node: workflowNodeSchema.parse(data.node) }
  }
  if (event === 'edge') {
    return { type: 'edge', edge: workflowEdgeSchema.parse(data.edge) }
  }
  if (event === 'node.updated') {
    return { type: 'node.updated', node: workflowNodeSchema.parse(data.node) }
  }
  if (event === 'edge.updated') {
    return { type: 'edge.updated', edge: workflowEdgeSchema.parse(data.edge) }
  }
  if (event === 'node.deleted') {
    return {
      type: 'node.deleted',
      id: String(data.id ?? ''),
      label: data.label,
      reason: data.reason,
      removedEdges: Array.isArray(data.removedEdges)
        ? data.removedEdges.map((edge: unknown) => workflowEdgeSchema.parse(edge))
        : []
    }
  }
  if (event === 'edge.deleted') {
    return {
      type: 'edge.deleted',
      id: String(data.id ?? ''),
      label: data.label,
      source: data.source,
      target: data.target,
      reason: data.reason
    }
  }
  if (event === 'validate') {
    return {
      type: 'validate',
      ok: Boolean(data.ok),
      target: data.target,
      message: data.message
    }
  }
  if (event === 'repair') {
    return {
      type: 'repair',
      message: String(data.message ?? 'AI 自动修复中'),
      target: data.target,
      raw: data.raw,
      errors: Array.isArray(data.errors) ? data.errors.map(String) : undefined
    }
  }
  if (event === 'done') {
    return {
      type: 'done',
      workflow: parseWorkflowDsl(data.workflow),
      workflowId: data.workflowId,
      draftVersionId: data.draftVersionId
    }
  }
  if (event === 'error') {
    return { type: 'error', message: String(data.message ?? '工作流生成失败') }
  }

  return { type: 'repair', message: `忽略未知生成事件: ${event}`, raw: data }
}
