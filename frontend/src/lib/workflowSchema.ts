import { z } from 'zod'

export const nodeKindSchema = z.enum(['start', 'llm', 'knowledge', 'condition', 'tool', 'http', 'script'])
export type NodeKind = z.infer<typeof nodeKindSchema>

export const portSchema = z.object({
  id: z.string().min(1),
  label: z.string().min(1),
  type: z.enum(['string', 'number', 'boolean', 'object', 'array', 'any']).default('string')
})

export const workflowNodeSchema = z.object({
  id: z.string().min(1),
  kind: nodeKindSchema,
  label: z.string().min(1),
  status: z.enum(['ready', 'draft', 'running', 'success', 'error']).default('ready'),
  inputs: z.array(portSchema).default([]),
  outputs: z.array(portSchema).default([]),
  config: z.record(z.unknown()).default({})
})

export const workflowEdgeSchema = z.object({
  id: z.string().min(1).optional(),
  source: z.string().min(1),
  target: z.string().min(1),
  sourceHandle: z.string().min(1).nullable().optional().transform((value) => value ?? undefined),
  targetHandle: z.string().min(1).nullable().optional().transform((value) => value ?? undefined),
  label: z.string().nullable().optional().transform((value) => value ?? undefined)
})

export const workflowVersionSchema = z.object({
  id: z.string().min(1),
  number: z.number().int().positive().default(1),
  state: z.enum(['draft', 'published', 'archived']).default('draft'),
  createdAt: z.string().optional(),
  updatedAt: z.string().optional(),
  publishedAt: z.string().nullable().optional()
})

export const generationHistoryEntrySchema = z.object({
  role: z.enum(['user', 'assistant']),
  content: z.string(),
  changedNodes: z.array(z.string()).default([]),
  changedEdges: z.array(z.string()).default([]),
  createdAt: z.string().optional()
})

export const workflowDslSchema = z.object({
  id: z.string().min(1),
  workflowId: z.string().min(1).optional().nullable(),
  name: z.string().min(1),
  version: z.string().default('0.1.0'),
  draftVersionId: z.string().min(1).optional().nullable(),
  publishedVersionId: z.string().min(1).optional().nullable(),
  status: z.enum(['draft', 'published']).default('draft'),
  versionInfo: workflowVersionSchema.default({
    id: 'ver_seed',
    number: 1,
    state: 'draft'
  }),
  nodes: z.array(workflowNodeSchema).default([]),
  edges: z.array(workflowEdgeSchema).default([]),
  generationHistory: z.array(generationHistoryEntrySchema).default([]),
  metadata: z
    .object({
      generatedBy: z.string().optional(),
      prompt: z.string().optional()
    })
    .default({})
})

export const workflowRecordSchema = z.object({
  workflowId: z.string().min(1),
  name: z.string().min(1),
  draftVersionId: z.string().min(1).optional().nullable(),
  publishedVersionId: z.string().min(1).optional().nullable(),
  versions: z.record(workflowDslSchema).default({}),
  createdAt: z.string().optional(),
  updatedAt: z.string().optional()
})

export type WorkflowDsl = z.infer<typeof workflowDslSchema>
export type WorkflowPort = z.infer<typeof portSchema>
export type WorkflowNode = z.infer<typeof workflowNodeSchema>
export type WorkflowEdge = z.infer<typeof workflowEdgeSchema>
export type WorkflowRecord = z.infer<typeof workflowRecordSchema>

export const starterWorkflow: WorkflowDsl = {
  id: 'support-ticket-flow',
  workflowId: 'support-ticket-flow',
  name: '智能客服工单流',
  version: '0.1.0',
  draftVersionId: 'ver_seed',
  publishedVersionId: null,
  status: 'draft',
  versionInfo: {
    id: 'ver_seed',
    number: 1,
    state: 'draft'
  },
  generationHistory: [],
  metadata: {
    generatedBy: 'seed',
    prompt: '生成一个智能客服工单流程：先识别用户意图，再检索知识库，最后由大模型生成回复'
  },
  nodes: [
    {
      id: 'intent_classifier',
      kind: 'condition',
      label: '意图识别',
      status: 'ready',
      inputs: [{ id: 'input', label: '用户输入', type: 'string' }],
      outputs: [
        { id: 'technical_query', label: '技术问题', type: 'string' },
        { id: 'general_inquiry', label: '普通咨询', type: 'string' }
      ],
      config: {
        rules: ['技术问题', '普通咨询']
      }
    },
    {
      id: 'knowledge_retrieval',
      kind: 'knowledge',
      label: '知识库检索',
      status: 'draft',
      inputs: [{ id: 'query', label: '检索问题', type: 'string' }],
      outputs: [{ id: 'context_chunks', label: '知识片段', type: 'object' }],
      config: {
        collection: '客服知识库',
        topK: 5
      }
    },
    {
      id: 'llm_answer',
      kind: 'llm',
      label: '大模型回复',
      status: 'ready',
      inputs: [
        { id: 'input_prompt', label: '用户问题', type: 'string' },
        { id: 'context', label: '检索上下文', type: 'object' }
      ],
      outputs: [{ id: 'final_response', label: '最终回复', type: 'string' }],
      config: {
        model: 'qwen-plus',
        providerLabel: 'Qwen Plus (Gateway)',
        temperature: 0.2,
        maxTokens: 2048,
        systemPrompt:
          '你是企业客服助手。请基于{检索上下文}回答用户的{用户问题}；如果知识库中没有答案，请明确说明无法从当前资料中确认。'
      }
    }
  ],
  edges: [
    {
      source: 'intent_classifier',
      sourceHandle: 'technical_query',
      target: 'knowledge_retrieval',
      targetHandle: 'query',
      label: '技术问题'
    },
    {
      source: 'knowledge_retrieval',
      sourceHandle: 'context_chunks',
      target: 'llm_answer',
      targetHandle: 'context',
      label: '知识上下文'
    },
    {
      source: 'intent_classifier',
      sourceHandle: 'general_inquiry',
      target: 'llm_answer',
      targetHandle: 'input_prompt',
      label: '普通咨询'
    }
  ]
}

export function parseWorkflowDsl(value: unknown): WorkflowDsl {
  return workflowDslSchema.parse(value)
}

export function parseWorkflowRecord(value: unknown): WorkflowRecord {
  return workflowRecordSchema.parse(value)
}
