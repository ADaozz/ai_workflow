import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { addEdge, applyEdgeChanges, applyNodeChanges, type Connection, type Edge, type EdgeChange, type Node, type NodeChange } from '@vue-flow/core'
import { ZodError } from 'zod'
import { streamGenerateWorkflowDsl } from '../lib/gatewayClient'
import {
  dslToFlow,
  flowToDsl,
  workflowEdgeToFlowEdge,
  workflowNodeToFlowNode,
  type FlowNodeData
} from '../lib/flowTransform'
import { layoutWorkflow } from '../lib/layout'
import { Boxes } from 'lucide-vue-next'
import { makeNode, type NodeMeta } from '../lib/nodeCatalog'
import { deleteWorkflowRecord, listWorkflowRecords, pickEditableWorkflow, publishWorkflowDraft, saveWorkflowDraft } from '../lib/workflowApi'
import { parseWorkflowDsl, starterWorkflow, type NodeKind, type WorkflowDsl, type WorkflowRecord } from '../lib/workflowSchema'

export const useWorkflowStore = defineStore('workflow', () => {
  const workflow = ref<WorkflowDsl>(starterWorkflow)
  const initial = dslToFlow(starterWorkflow)
  const nodes = ref<any[]>(initial.nodes)
  const edges = ref<any[]>(initial.edges)
  const selectedNodeId = ref('llm_answer')
  const selectedEdgeId = ref('')
  const prompt = ref(starterWorkflow.metadata.prompt ?? '')
  const reasoningStream = ref('')
  const outputStream = ref('')
  const validationLog = ref<string[]>(['DSL 结构校验已就绪', 'AI 网关流式通道已就绪', '自动布局引擎已就绪'])
  const operationTimeline = ref<string[]>([])
  const runLog = ref<string[]>(['状态：就绪', '最近运行：12ms'])
  const isGenerating = ref(false)
  const generationModel = ref('qwen3.5-plus')
  const generationTemperature = ref(0.5)
  const enableThinking = ref(true)
  const lastError = ref('')
  const workflowRecords = ref<WorkflowRecord[]>([])
  const isSaving = ref(false)
  const isPublishing = ref(false)
  const isLoadingBoard = ref(false)
  const isDeletingWorkflow = ref(false)
  const savedSnapshot = ref('')

  const selectedNode = computed<any | undefined>(() => nodes.value.find((node) => node.id === selectedNodeId.value))
  const currentDsl = computed(() => flowToDsl(workflow.value, nodes.value as Node<FlowNodeData>[], edges.value as Edge[]))
  const hasUnsavedChanges = computed(() => stableWorkflowString(currentDsl.value) !== savedSnapshot.value)

  function onNodesChange(changes: NodeChange[]) {
    nodes.value = applyNodeChanges(changes as never, nodes.value as never) as any[]
  }

  function onEdgesChange(changes: EdgeChange[]) {
    edges.value = applyEdgeChanges(changes as never, edges.value as never) as any[]
  }

  function onConnect(connection: Connection) {
    edges.value = addEdge(
      {
        ...connection,
        type: 'default',
        animated: true,
        style: { stroke: '#6b5f80', strokeWidth: 2 }
      },
      edges.value as never
    ) as any[]
  }

  function selectNode(id: string) {
    selectedNodeId.value = id
    selectedEdgeId.value = ''
  }

  function selectEdge(id: string) {
    selectedEdgeId.value = id
    selectedNodeId.value = ''
  }

  async function autoLayout() {
    nodes.value = await layoutWorkflow(nodes.value, edges.value)
  }

  async function loadWorkflowDsl(nextWorkflow: unknown) {
    const parsed = parseWorkflowDsl(nextWorkflow)
    workflow.value = parsed
    const flow = dslToFlow(parsed)
    nodes.value = await layoutWorkflow(flow.nodes, flow.edges)
    edges.value = flow.edges
    selectedNodeId.value = parsed.nodes.find((node) => node.kind === 'llm')?.id ?? parsed.nodes[0]?.id ?? ''
    selectedEdgeId.value = ''
  }

  async function loadSavedWorkflow(nextWorkflow: unknown) {
    await loadWorkflowDsl(nextWorkflow)
    savedSnapshot.value = stableWorkflowString(currentDsl.value)
    runLog.value = ['状态：已载入', `流程：${workflow.value.name}`]
  }

  async function createNewWorkflow(mode: 'blank' | 'sample') {
    const nextWorkflow = mode === 'sample' ? makeSampleWorkflow() : makeBlankWorkflow()
    await loadWorkflowDsl(nextWorkflow)
    savedSnapshot.value = ''
    reasoningStream.value = ''
    outputStream.value = ''
    operationTimeline.value = []
    validationLog.value = [
      mode === 'sample' ? '已创建样例画布' : '已创建空白画布',
      '当前流程尚未保存'
    ]
    runLog.value = ['状态：新建未保存', `画布：${mode === 'sample' ? '样例' : '空白'}`]
  }

  async function generateFromPrompt() {
    if (!prompt.value.trim() || isGenerating.value) return
    isGenerating.value = true
    lastError.value = ''
    reasoningStream.value = ''
    outputStream.value = ''
    validationLog.value = ['已接收编排需求', 'AI 正在基于当前画布增量生成...', '等待新增或更新的节点和连线事件...']
    operationTimeline.value = ['收到用户需求，开始增量编排']

    try {
      const baseWorkflow = parseWorkflowDsl(currentDsl.value)
      const generated = await streamGenerateWorkflowDsl(
        prompt.value,
        generationModel.value,
        generationTemperature.value,
        enableThinking.value,
        baseWorkflow,
        (event) => {
        if (event.type === 'reasoning') {
          reasoningStream.value += event.text
        }
        if (event.type === 'workflow') {
          workflow.value = {
            ...workflow.value,
            ...event.workflow
          } as WorkflowDsl
          outputStream.value += `工作流：${event.workflow.name ?? event.workflow.workflowId ?? '草稿'}\n`
        }
        if (event.type === 'node') {
          const index = nodes.value.length
          nodes.value = [
            ...nodes.value.filter((node) => node.id !== event.node.id),
            workflowNodeToFlowNode(event.node, index)
          ]
          outputStream.value += `节点：${event.node.label}\n`
          pushTimeline(`新增节点：${event.node.label}`)
        }
        if (event.type === 'edge') {
          edges.value = [
            ...edges.value.filter((edge) => edge.id !== (event.edge.id ?? '')),
            workflowEdgeToFlowEdge(event.edge, edges.value.length)
          ]
          outputStream.value += `连线：${event.edge.label ?? `${event.edge.source} -> ${event.edge.target}`}\n`
          pushTimeline(`新增连线：${event.edge.label ?? `${event.edge.source} -> ${event.edge.target}`}`)
        }
        if (event.type === 'node.updated') {
          const existingIndex = nodes.value.findIndex((node) => node.id === event.node.id)
          if (existingIndex >= 0) {
            nodes.value = nodes.value.map((node, index) =>
              node.id === event.node.id ? { ...workflowNodeToFlowNode(event.node, index), position: node.position } : node
            )
          } else {
            nodes.value = [...nodes.value, workflowNodeToFlowNode(event.node, nodes.value.length)]
          }
          outputStream.value += `更新节点：${event.node.label}\n`
          pushTimeline(`更新节点：${event.node.label}`)
        }
        if (event.type === 'edge.updated') {
          const existingIndex = edges.value.findIndex((edge) => edge.id === event.edge.id)
          if (existingIndex >= 0) {
            edges.value = edges.value.map((edge, index) =>
              edge.id === event.edge.id ? workflowEdgeToFlowEdge(event.edge, index) : edge
            )
          } else {
            edges.value = [...edges.value, workflowEdgeToFlowEdge(event.edge, edges.value.length)]
          }
          outputStream.value += `更新连线：${event.edge.label ?? `${event.edge.source} -> ${event.edge.target}`}\n`
          pushTimeline(`更新连线：${event.edge.label ?? `${event.edge.source} -> ${event.edge.target}`}`)
        }
        if (event.type === 'node.deleted') {
          nodes.value = nodes.value.filter((node) => node.id !== event.id)
          edges.value = edges.value.filter((edge) => edge.source !== event.id && edge.target !== event.id)
          if (selectedNodeId.value === event.id) {
            selectedNodeId.value = nodes.value[0]?.id ?? ''
          }
          outputStream.value += `删除节点：${event.label ?? event.id}\n`
          pushTimeline(`删除节点：${event.label ?? event.id}`)
          if (event.removedEdges?.length) {
            outputStream.value += `同步删除关联连线：${event.removedEdges.length} 条\n`
            pushTimeline(`同步删除关联连线：${event.removedEdges.length} 条`)
          }
        }
        if (event.type === 'edge.deleted') {
          edges.value = edges.value.filter((edge) => edge.id !== event.id)
          outputStream.value += `删除连线：${event.label ?? event.id}\n`
          pushTimeline(`删除连线：${event.label ?? event.id}`)
        }
        if (event.type === 'validate') {
          validationLog.value.push(event.message ?? `校验通过：${event.target ?? 'workflow'}`)
          pushTimeline(event.message ?? `校验通过：${event.target ?? 'workflow'}`)
        }
        if (event.type === 'repair') {
          validationLog.value.push(`自动修复：${event.message}`)
          pushTimeline(`AI 修复：${event.message}`)
        }
        if (event.type === 'done') {
          validationLog.value.push(`已保存草稿版本：${event.draftVersionId ?? event.workflow.versionInfo.id}`)
          pushTimeline(`已保存草稿版本：${event.draftVersionId ?? event.workflow.versionInfo.id}`)
        }
        }
      )
      await loadWorkflowDsl(generated)
      validationLog.value.push('DSL 已转换为画布节点和连线')
      validationLog.value.push('自动整理布局完成')
      runLog.value = ['状态：已生成', `节点：${generated.nodes.length}`, `连线：${generated.edges.length}`]
    } catch (error) {
      const message = formatError(error)
      lastError.value = message
      validationLog.value.push(`生成失败：${message}`)
    } finally {
      isGenerating.value = false
    }
  }

  async function saveCurrentWorkflow() {
    if (isSaving.value) return false
    isSaving.value = true
    try {
      const parsed = parseWorkflowDsl(currentDsl.value)
      const saved = await saveWorkflowDraft(parsed)
      await loadSavedWorkflow(saved)
      validationLog.value.push(`已保存草稿版本：${saved.draftVersionId ?? saved.versionInfo.id}`)
      await refreshWorkflowBoard()
      return true
    } catch (error) {
      const message = formatError(error)
      lastError.value = message
      validationLog.value.push(`保存失败：${message}`)
      return false
    } finally {
      isSaving.value = false
    }
  }

  async function publishCurrentWorkflow() {
    if (isPublishing.value) return false
    isPublishing.value = true
    try {
      if (hasUnsavedChanges.value) {
        const saved = await saveCurrentWorkflow()
        if (!saved) return false
      }
      const workflowId = workflow.value.workflowId ?? workflow.value.id
      const published = await publishWorkflowDraft(workflowId, workflow.value.draftVersionId ?? workflow.value.versionInfo.id)
      await loadSavedWorkflow(published)
      validationLog.value.push(`已发布版本：${published.publishedVersionId ?? published.versionInfo.id}`)
      await refreshWorkflowBoard()
      return true
    } catch (error) {
      const message = formatError(error)
      lastError.value = message
      validationLog.value.push(`发布失败：${message}`)
      return false
    } finally {
      isPublishing.value = false
    }
  }

  async function refreshWorkflowBoard() {
    isLoadingBoard.value = true
    try {
      workflowRecords.value = await listWorkflowRecords()
    } catch (error) {
      const message = formatError(error)
      lastError.value = message
      validationLog.value.push(`流程看板加载失败：${message}`)
    } finally {
      isLoadingBoard.value = false
    }
  }

  async function loadWorkflowFromRecord(record: WorkflowRecord) {
    const selected = pickEditableWorkflow(record)
    if (!selected) {
      validationLog.value.push(`流程无可载入版本：${record.name}`)
      return
    }
    await loadSavedWorkflow(selected)
  }

  async function deleteWorkflowFromBoard(record: WorkflowRecord) {
    if (isDeletingWorkflow.value) return false
    isDeletingWorkflow.value = true
    try {
      await deleteWorkflowRecord(record.workflowId)
      workflowRecords.value = workflowRecords.value.filter((item) => item.workflowId !== record.workflowId)
      if ((workflow.value.workflowId ?? workflow.value.id) === record.workflowId) {
        await loadWorkflowDsl(starterWorkflow)
        savedSnapshot.value = ''
        validationLog.value.push(`已删除当前流程：${record.name}`)
      } else {
        validationLog.value.push(`已删除流程：${record.name}`)
      }
      return true
    } catch (error) {
      const message = formatError(error)
      lastError.value = message
      validationLog.value.push(`删除失败：${message}`)
      return false
    } finally {
      isDeletingWorkflow.value = false
    }
  }

  function validateCurrentDsl() {
    try {
      const parsed = parseWorkflowDsl(currentDsl.value)
      workflow.value = parsed
      validationLog.value.push(`手动校验通过：${parsed.nodes.length} 个节点`)
      lastError.value = ''
    } catch (error) {
      const message = formatError(error)
      lastError.value = message
      validationLog.value.push(`手动校验失败：${message}`)
    }
  }

  function addNodeFromCatalog(meta: NodeMeta) {
    const newNode = makeNode(meta.kind, nodes.value.length + 1)
    nodes.value.push({
      id: newNode.id,
      type: 'workflow',
      position: { x: 180 + nodes.value.length * 40, y: 160 + nodes.value.length * 32 },
      data: newNode,
      draggable: true
    })
    selectedNodeId.value = newNode.id
    selectedEdgeId.value = ''
    validationLog.value.push(`已添加${meta.label}节点`)
  }

  function deleteNodeById(nodeId: string) {
    const target = nodes.value.find((node) => node.id === nodeId)
    if (!target) return false
    const removedEdgesCount = edges.value.filter((edge) => edge.source === nodeId || edge.target === nodeId).length
    nodes.value = nodes.value.filter((node) => node.id !== nodeId)
    edges.value = edges.value.filter((edge) => edge.source !== nodeId && edge.target !== nodeId)
    if (selectedNodeId.value === nodeId) {
      selectedNodeId.value = nodes.value[0]?.id ?? ''
    }
    selectedEdgeId.value = ''
    const label = target.data?.label ?? nodeId
    validationLog.value.push(`已删除节点：${label}`)
    pushTimeline(removedEdgesCount ? `删除节点：${label}，同步删除 ${removedEdgesCount} 条连线` : `删除节点：${label}`)
    return true
  }

  function deleteEdgeById(edgeId: string) {
    const target = edges.value.find((edge) => edge.id === edgeId)
    if (!target) return false
    edges.value = edges.value.filter((edge) => edge.id !== edgeId)
    if (selectedEdgeId.value === edgeId) {
      selectedEdgeId.value = ''
    }
    const label = typeof target.label === 'string' && target.label ? target.label : `${target.source} -> ${target.target}`
    validationLog.value.push(`已删除连线：${label}`)
    pushTimeline(`删除连线：${label}`)
    return true
  }

  function deleteSelectedElements() {
    const selectedNodeIds = new Set<string>(
      nodes.value.filter((node) => node.selected).map((node) => String(node.id))
    )
    if (selectedNodeId.value) {
      selectedNodeIds.add(selectedNodeId.value)
    }

    const selectedEdgeIds = new Set<string>(
      edges.value.filter((edge) => edge.selected).map((edge) => String(edge.id))
    )
    if (selectedEdgeId.value) {
      selectedEdgeIds.add(selectedEdgeId.value)
    }

    let changed = false
    for (const nodeId of selectedNodeIds) {
      changed = deleteNodeById(nodeId) || changed
    }
    for (const edgeId of selectedEdgeIds) {
      changed = deleteEdgeById(edgeId) || changed
    }
    return changed
  }

  function addCustomNode(kind: NodeKind = 'http') {
    addNodeFromCatalog({ kind, label: '自定义节点', icon: Boxes, accent: '#94a3b8', accentSoft: 'rgba(148,163,184,.16)' })
  }

  function updateSelectedConfig(key: string, value: unknown) {
    const node = selectedNode.value
    if (!node) return
    const data = node.data as FlowNodeData
    node.data = {
      ...data,
      config: {
        ...data.config,
        [key]: value
      }
    }
  }

  function pushTimeline(message: string) {
    operationTimeline.value = [...operationTimeline.value.slice(-39), message]
  }

  return {
    workflow,
    nodes,
    edges,
    selectedNodeId,
    selectedEdgeId,
    selectedNode,
    prompt,
    reasoningStream,
    outputStream,
    validationLog,
    operationTimeline,
    runLog,
    isGenerating,
    isSaving,
    isPublishing,
    isLoadingBoard,
    isDeletingWorkflow,
    generationModel,
    generationTemperature,
    enableThinking,
    lastError,
    workflowRecords,
    hasUnsavedChanges,
    currentDsl,
    onNodesChange,
    onEdgesChange,
    onConnect,
    selectNode,
    selectEdge,
    autoLayout,
    generateFromPrompt,
    saveCurrentWorkflow,
    publishCurrentWorkflow,
    createNewWorkflow,
    refreshWorkflowBoard,
    loadWorkflowFromRecord,
    deleteWorkflowFromBoard,
    validateCurrentDsl,
    addNodeFromCatalog,
    addCustomNode,
    deleteNodeById,
    deleteEdgeById,
    deleteSelectedElements,
    updateSelectedConfig
  }
})

function formatError(error: unknown): string {
  if (error instanceof ZodError) {
    return error.issues.map((issue) => `${issue.path.join('.')}: ${issue.message}`).join('; ')
  }
  return error instanceof Error ? error.message : String(error)
}

function stableWorkflowString(workflow: WorkflowDsl): string {
  return JSON.stringify(workflow)
}

function makeBlankWorkflow(): WorkflowDsl {
  const workflowId = localId('wf')
  const versionId = localId('ver')
  return {
    id: workflowId,
    workflowId,
    name: '未命名工作流',
    version: '0.1.0',
    draftVersionId: versionId,
    publishedVersionId: null,
    status: 'draft',
    versionInfo: {
      id: versionId,
      number: 1,
      state: 'draft'
    },
    generationHistory: [],
    metadata: {
      generatedBy: 'user',
      prompt: ''
    },
    nodes: [],
    edges: []
  }
}

function makeSampleWorkflow(): WorkflowDsl {
  const workflowId = localId('wf')
  const versionId = localId('ver')
  return {
    ...cloneWorkflow(starterWorkflow),
    id: workflowId,
    workflowId,
    name: '样例工作流',
    draftVersionId: versionId,
    publishedVersionId: null,
    status: 'draft',
    versionInfo: {
      id: versionId,
      number: 1,
      state: 'draft'
    },
    generationHistory: [],
    metadata: {
      generatedBy: 'sample',
      prompt: starterWorkflow.metadata.prompt
    }
  }
}

function cloneWorkflow(workflow: WorkflowDsl): WorkflowDsl {
  return JSON.parse(JSON.stringify(workflow)) as WorkflowDsl
}

function localId(prefix: string): string {
  const value = typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID().replaceAll('-', '').slice(0, 12)
    : `${Date.now().toString(16)}${Math.random().toString(16).slice(2, 8)}`
  return `${prefix}_${value}`
}
