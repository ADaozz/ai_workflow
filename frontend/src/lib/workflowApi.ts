import { parseWorkflowDsl, type WorkflowDsl, type WorkflowRecord, workflowRecordSchema } from './workflowSchema'

const WORKFLOW_API_BASE = import.meta.env.VITE_WORKFLOW_API_BASE || '/api/workflows'

export async function listWorkflowRecords(): Promise<WorkflowRecord[]> {
  const response = await fetch(WORKFLOW_API_BASE)
  if (!response.ok) {
    throw new Error(`获取流程看板失败：${response.status} ${response.statusText}`)
  }
  const payload = await response.json()
  return (payload.data ?? [])
    .map((item: unknown) => {
      const parsed = workflowRecordSchema.safeParse(item)
      if (!parsed.success) {
        console.warn('跳过无法解析的流程记录', parsed.error.issues)
        return null
      }
      return parsed.data
    })
    .filter((item: WorkflowRecord | null): item is WorkflowRecord => item !== null)
    .sort((left: WorkflowRecord, right: WorkflowRecord) => {
      const leftTime = new Date(left.updatedAt ?? left.createdAt ?? 0).getTime()
      const rightTime = new Date(right.updatedAt ?? right.createdAt ?? 0).getTime()
      return rightTime - leftTime
    })
}

export async function saveWorkflowDraft(workflow: WorkflowDsl): Promise<WorkflowDsl> {
  const response = await fetch(WORKFLOW_API_BASE, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ workflow })
  })
  if (!response.ok) {
    throw new Error(`保存流程失败：${response.status} ${response.statusText}`)
  }
  const payload = await response.json()
  return parseWorkflowDsl(payload.workflow)
}

export async function publishWorkflowDraft(workflowId: string, versionId?: string | null): Promise<WorkflowDsl> {
  const response = await fetch(`${WORKFLOW_API_BASE}/${encodeURIComponent(workflowId)}/publish`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ versionId: versionId ?? null })
  })
  if (!response.ok) {
    throw new Error(`发布流程失败：${response.status} ${response.statusText}`)
  }
  const payload = await response.json()
  return parseWorkflowDsl(payload.workflow)
}

export async function deleteWorkflowRecord(workflowId: string): Promise<void> {
  const response = await fetch(`${WORKFLOW_API_BASE}/${encodeURIComponent(workflowId)}`, {
    method: 'DELETE'
  })
  if (!response.ok) {
    throw new Error(`删除流程失败：${response.status} ${response.statusText}`)
  }
}

export async function rollbackWorkflowVersion(workflowId: string, versionId: string): Promise<WorkflowDsl> {
  const response = await fetch(
    `${WORKFLOW_API_BASE}/${encodeURIComponent(workflowId)}/rollback/${encodeURIComponent(versionId)}`,
    { method: 'POST' }
  )
  if (!response.ok) {
    throw new Error(`回滚流程失败：${response.status} ${response.statusText}`)
  }
  const payload = await response.json()
  return parseWorkflowDsl(payload.workflow)
}

export async function diffWorkflowVersions(
  workflowId: string,
  left: string,
  right: string
): Promise<Record<string, unknown>> {
  const params = new URLSearchParams({ left, right })
  const response = await fetch(`${WORKFLOW_API_BASE}/${encodeURIComponent(workflowId)}/diff?${params.toString()}`)
  if (!response.ok) {
    throw new Error(`对比流程版本失败：${response.status} ${response.statusText}`)
  }
  return response.json()
}

export async function runWorkflow(
  workflowId: string,
  workflow: WorkflowDsl,
  input: Record<string, unknown> = {}
): Promise<Record<string, unknown>> {
  const response = await fetch(`${WORKFLOW_API_BASE}/${encodeURIComponent(workflowId)}/execute`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ workflow, input })
  })
  if (!response.ok) {
    throw new Error(`运行流程失败：${response.status} ${response.statusText}`)
  }
  return response.json()
}

export async function testHttpNode(
  config: Record<string, unknown>,
  payload: Record<string, unknown> = {},
  context: Record<string, unknown> = {}
): Promise<Record<string, unknown>> {
  const response = await fetch(`${WORKFLOW_API_BASE}/http/test`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ config, payload, context })
  })
  if (!response.ok) {
    throw new Error(`HTTP 节点测试失败：${response.status} ${response.statusText}`)
  }
  return response.json()
}

export function pickEditableWorkflow(record: WorkflowRecord): WorkflowDsl | null {
  const versionId = record.draftVersionId ?? record.publishedVersionId
  return versionId ? record.versions[versionId] ?? null : null
}
