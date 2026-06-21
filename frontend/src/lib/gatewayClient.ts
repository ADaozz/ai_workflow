import { parseWorkflowDsl, type WorkflowDsl } from './workflowSchema'
import { normalizeWorkflowEvent, type WorkflowGenerationEvent } from './workflowEvents'

const WORKFLOW_GENERATE_URL = import.meta.env.VITE_WORKFLOW_GENERATE_URL || '/api/workflows/generate/stream'

export async function streamGenerateWorkflowDsl(
  prompt: string,
  model: string,
  temperature: number,
  enableThinking: boolean,
  currentWorkflow: WorkflowDsl,
  onEvent: (event: WorkflowGenerationEvent) => void
): Promise<WorkflowDsl> {
  const response = await fetch(WORKFLOW_GENERATE_URL, {
    method: 'POST',
    headers: {
      'content-type': 'application/json'
    },
    body: JSON.stringify({ prompt, model, temperature, enableThinking, currentWorkflow })
  })

  if (!response.ok || !response.body) {
    throw new Error(`工作流流式生成失败：${response.status} ${response.statusText}`)
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let finalWorkflow: WorkflowDsl | undefined

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''

    for (const frame of frames) {
      const parsed = parseSseFrame(frame)
      if (!parsed) continue
      const event = normalizeWorkflowEvent(parsed.event, parsed.data)
      onEvent(event)
      if (event.type === 'done') {
        finalWorkflow = event.workflow
      }
      if (event.type === 'error') {
        throw new Error(event.message)
      }
    }
  }

  if (!finalWorkflow) {
    throw new Error('工作流流式生成结束，但没有收到最终工作流')
  }
  return finalWorkflow
}

function parseSseFrame(frame: string): { event: string; data: unknown } | null {
  let event = 'message'
  const dataLines: string[] = []

  for (const line of frame.split('\n')) {
    if (line.startsWith('event:')) {
      event = line.slice(6).trim()
    }
    if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim())
    }
  }

  if (!dataLines.length) return null
  return {
    event,
    data: JSON.parse(dataLines.join('\n'))
  }
}
