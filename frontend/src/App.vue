<script setup lang="ts">
import { VueFlow } from '@vue-flow/core'
import { MiniMap } from '@vue-flow/minimap'
import { storeToRefs } from 'pinia'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { BrainCircuit, CheckCircle2, FileJson2, LayoutDashboard, Loader2, Search, Settings, Sparkles, Terminal, Trash2, X } from 'lucide-vue-next'
import TopNav from './components/TopNav.vue'
import LeftSidebar from './components/LeftSidebar.vue'
import ConfigPanel from './components/ConfigPanel.vue'
import WorkflowNode from './components/WorkflowNode.vue'
import { useWorkflowStore } from './stores/workflow'
import { getNodeMeta } from './lib/nodeCatalog'

const store = useWorkflowStore()
const {
  workflow,
  nodes,
  edges,
  selectedNode,
  selectedNodeId,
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
  workflowRecords,
  hasUnsavedChanges
} = storeToRefs(store)

const activeKind = computed(() => selectedNode.value?.data?.kind ?? 'llm')
const sidebarCollapsed = ref(false)
const configCollapsed = ref(false)
const reasoningPanel = ref<HTMLElement | null>(null)
const outputPanel = ref<HTMLElement | null>(null)
const validationPanel = ref<HTMLElement | null>(null)
const settingsOpen = ref(false)
const boardOpen = ref(false)
const boardQuery = ref('')
const deleteCandidate = ref<any | null>(null)
const refreshConfirmOpen = ref(false)
const newCanvasOpen = ref(false)
const newCanvasMode = ref<'blank' | 'sample'>('blank')
const canvasMenu = ref<{
  open: boolean
  type: 'node' | 'edge'
  id: string
  label: string
  x: number
  y: number
}>({
  open: false,
  type: 'node',
  id: '',
  label: '',
  x: 0,
  y: 0
})
const showStreamPanels = computed(
  () =>
    isGenerating.value ||
    Boolean(reasoningStream.value) ||
    Boolean(outputStream.value) ||
    validationLog.value.length > 3 ||
    operationTimeline.value.length > 0
)
const filteredWorkflowRecords = computed(() => {
  const keyword = boardQuery.value.trim().toLowerCase()
  if (!keyword) return workflowRecords.value
  return workflowRecords.value.filter((record) => {
    const values = [
      record.name,
      record.workflowId,
      workflowStatus(record),
      formatEast8Time(record.updatedAt)
    ]
    return values.some((value) => value.toLowerCase().includes(keyword))
  })
})
const currentWorkflowId = computed(() => workflow.value.workflowId ?? workflow.value.id)

function miniMapNodeColor(node: any) {
  return node?.data?.kind ? getNodeMeta(node.data.kind).accentSoft : '#2d3449'
}

function miniMapNodeStrokeColor(node: any) {
  return node?.data?.kind ? getNodeMeta(node.data.kind).accent : '#958ea0'
}

function scrollToLatest(element: HTMLElement | null) {
  if (!element) return
  element.scrollTop = element.scrollHeight
}

watch([reasoningStream, outputStream, () => validationLog.value.length], async () => {
  await nextTick()
  scrollToLatest(reasoningPanel.value)
  scrollToLatest(outputPanel.value)
  scrollToLatest(validationPanel.value)
})

function handleBeforeUnload(event: BeforeUnloadEvent) {
  if (!hasUnsavedChanges.value) return
  event.preventDefault()
  event.returnValue = '当前流程还没有保存，刷新会丢失未保存改动。'
}

function handleRefreshShortcut(event: KeyboardEvent) {
  const isReloadShortcut = event.key === 'F5' || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'r')
  if (!isReloadShortcut || !hasUnsavedChanges.value) return
  event.preventDefault()
  refreshConfirmOpen.value = true
}

function handleCanvasDeleteShortcut(event: KeyboardEvent) {
  if (!['Delete', 'Backspace'].includes(event.key)) return
  if (settingsOpen.value || boardOpen.value || deleteCandidate.value || refreshConfirmOpen.value || newCanvasOpen.value) return
  if (isEditableEventTarget(event.target)) return
  const deleted = store.deleteSelectedElements()
  if (!deleted) return
  event.preventDefault()
  closeCanvasMenu()
}

function isEditableEventTarget(target: EventTarget | null) {
  if (!(target instanceof HTMLElement)) return false
  const tagName = target.tagName.toLowerCase()
  return tagName === 'input' || tagName === 'textarea' || tagName === 'select' || target.isContentEditable
}

function openNodeMenu(payload: any) {
  const event = payload.event as MouseEvent
  const node = payload.node
  event.preventDefault()
  event.stopPropagation()
  store.selectNode(node.id)
  canvasMenu.value = {
    open: true,
    type: 'node',
    id: node.id,
    label: node.data?.label ?? node.id,
    x: event.clientX,
    y: event.clientY
  }
}

function openEdgeMenu(payload: any) {
  const event = payload.event as MouseEvent
  const edge = payload.edge
  event.preventDefault()
  event.stopPropagation()
  store.selectEdge(edge.id)
  canvasMenu.value = {
    open: true,
    type: 'edge',
    id: edge.id,
    label: typeof edge.label === 'string' && edge.label ? edge.label : `${edge.source} -> ${edge.target}`,
    x: event.clientX,
    y: event.clientY
  }
}

function closeCanvasMenu() {
  canvasMenu.value.open = false
}

function deleteCanvasMenuTarget() {
  if (!canvasMenu.value.open) return
  if (canvasMenu.value.type === 'node') {
    store.deleteNodeById(canvasMenu.value.id)
  } else {
    store.deleteEdgeById(canvasMenu.value.id)
  }
  closeCanvasMenu()
}

function cancelRefresh() {
  if (isSaving.value) return
  refreshConfirmOpen.value = false
}

function reloadWithoutSaving() {
  window.removeEventListener('beforeunload', handleBeforeUnload)
  window.location.reload()
}

async function saveAndReload() {
  const saved = await store.saveCurrentWorkflow()
  if (!saved) return
  window.removeEventListener('beforeunload', handleBeforeUnload)
  window.location.reload()
}

async function openWorkflowBoard() {
  boardQuery.value = ''
  boardOpen.value = true
  await store.refreshWorkflowBoard()
  await nextTick()
  scrollToCurrentWorkflow()
}

function openNewCanvasDialog() {
  newCanvasMode.value = 'blank'
  newCanvasOpen.value = true
}

function cancelNewCanvas() {
  if (isSaving.value) return
  newCanvasOpen.value = false
}

async function createNewCanvas(saveFirst = false) {
  if (saveFirst && hasUnsavedChanges.value) {
    const saved = await store.saveCurrentWorkflow()
    if (!saved) return
  }
  await store.createNewWorkflow(newCanvasMode.value)
  newCanvasOpen.value = false
  boardOpen.value = false
  settingsOpen.value = false
  closeCanvasMenu()
}

function workflowStatus(record: any) {
  return record.publishedVersionId ? '已发布' : '未发布'
}

function isCurrentWorkflow(record: any) {
  return record.workflowId === currentWorkflowId.value
}

function scrollToCurrentWorkflow() {
  const currentRow = document.querySelector('.board-row.current-workflow')
  currentRow?.scrollIntoView({ block: 'center' })
}

function formatEast8Time(value?: string) {
  if (!value) return '暂无更新时间'
  return new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false
  }).format(new Date(value))
}

async function loadBoardWorkflow(record: any) {
  await store.loadWorkflowFromRecord(record)
  boardOpen.value = false
}

function requestDeleteWorkflow(record: any) {
  deleteCandidate.value = record
}

function cancelDeleteWorkflow() {
  if (isDeletingWorkflow.value) return
  deleteCandidate.value = null
}

async function confirmDeleteWorkflow() {
  if (!deleteCandidate.value) return
  const deleted = await store.deleteWorkflowFromBoard(deleteCandidate.value)
  if (deleted) {
    deleteCandidate.value = null
  }
}

async function saveAndShowBoard() {
  const saved = await store.saveCurrentWorkflow()
  if (saved) {
    boardQuery.value = ''
    boardOpen.value = true
    await store.refreshWorkflowBoard()
    await nextTick()
    scrollToCurrentWorkflow()
  }
}

async function publishAndShowBoard() {
  const published = await store.publishCurrentWorkflow()
  if (published) {
    boardQuery.value = ''
    boardOpen.value = true
    await store.refreshWorkflowBoard()
    await nextTick()
    scrollToCurrentWorkflow()
  }
}

onMounted(() => {
  window.addEventListener('beforeunload', handleBeforeUnload)
  window.addEventListener('keydown', handleRefreshShortcut)
  window.addEventListener('keydown', handleCanvasDeleteShortcut)
  store.autoLayout()
  store.refreshWorkflowBoard()
})

onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
  window.removeEventListener('keydown', handleRefreshShortcut)
  window.removeEventListener('keydown', handleCanvasDeleteShortcut)
})
</script>

<template>
  <div class="app-shell">
    <TopNav
      :workflow-name="workflow.name"
      :has-unsaved-changes="hasUnsavedChanges"
      :is-saving="isSaving"
      :is-publishing="isPublishing"
      @open-settings="settingsOpen = true"
      @open-board="openWorkflowBoard"
      @open-new-canvas="openNewCanvasDialog"
      @save="saveAndShowBoard"
      @publish="publishAndShowBoard"
    />

    <div class="workspace" :class="{ 'sidebar-collapsed': sidebarCollapsed, 'config-collapsed': configCollapsed }">
      <LeftSidebar
        :active-kind="activeKind"
        :collapsed="sidebarCollapsed"
        @add-node="store.addNodeFromCatalog"
        @add-custom="store.addCustomNode()"
        @toggle="sidebarCollapsed = !sidebarCollapsed"
      />

      <main class="canvas-shell">
        <div class="canvas-actions">
          <button class="ghost-button layout-button" @click="store.autoLayout">
            <LayoutDashboard :size="15" />
            <span>整理布局</span>
          </button>
        </div>

        <VueFlow
          v-model:nodes="nodes"
          v-model:edges="edges"
          class="workflow-canvas"
          :min-zoom="0.25"
          :max-zoom="1.5"
          :default-viewport="{ x: 130, y: 120, zoom: 0.9 }"
          fit-view-on-init
          @nodes-change="store.onNodesChange"
          @edges-change="store.onEdgesChange"
          @connect="store.onConnect"
          @node-click="({ node }) => store.selectNode(node.id)"
          @edge-click="({ edge }) => store.selectEdge(edge.id)"
          @node-context-menu="openNodeMenu"
          @edge-context-menu="openEdgeMenu"
          @pane-click="closeCanvasMenu"
        >
          <template #node-workflow="nodeProps">
            <WorkflowNode v-bind="nodeProps" />
          </template>
          <MiniMap
            pannable
            zoomable
            position="bottom-right"
            :node-color="miniMapNodeColor"
            :node-stroke-color="miniMapNodeStrokeColor"
            :node-border-radius="6"
            mask-color="rgba(11, 19, 38, .58)"
          />
        </VueFlow>

        <div
          v-if="canvasMenu.open"
          class="canvas-context-menu"
          :style="{ left: `${canvasMenu.x}px`, top: `${canvasMenu.y}px` }"
          @click.stop
          @contextmenu.prevent
        >
          <button type="button" class="context-menu-item danger" @click="deleteCanvasMenuTarget">
            <Trash2 :size="14" />
            <span>删除{{ canvasMenu.type === 'node' ? '节点' : '连线' }}</span>
          </button>
        </div>

        <section class="ai-console" :class="{ streaming: showStreamPanels }">
          <div class="prompt-row">
            <Sparkles :size="22" />
            <input
              v-model="prompt"
              class="prompt-input"
              placeholder="描述你要 AI 生成的工作流，系统会自动生成、校验、排错并布局..."
              @keydown.enter="store.generateFromPrompt"
            />
            <button class="primary-button generate" :disabled="isGenerating" @click="store.generateFromPrompt">
              <Loader2 v-if="isGenerating" :size="16" class="spin" />
              <span>{{ isGenerating ? '生成中' : 'AI 生成' }}</span>
              <Sparkles :size="15" />
            </button>
          </div>

          <div class="stream-panels">
            <article>
              <h3><BrainCircuit :size="14" /> AI 流式思考</h3>
              <pre ref="reasoningPanel">{{ enableThinking ? (reasoningStream || '等待 reasoning_content 流式返回...') : '思考模式已关闭，将原生传递 enable_thinking=false。' }}</pre>
            </article>
            <article>
              <h3><FileJson2 :size="14" /> 工作流 DSL 流式输出</h3>
              <pre ref="outputPanel">{{ outputStream || '等待 content 流式返回，完成后自动提取 JSON 并校验...' }}</pre>
            </article>
            <article>
              <h3><LayoutDashboard :size="14" /> 操作时间线</h3>
              <ul>
                <li v-for="item in operationTimeline.slice(-8)" :key="item">{{ item }}</li>
                <li v-if="!operationTimeline.length">等待 AI 输出可应用的操作...</li>
              </ul>
            </article>
            <article>
              <h3><CheckCircle2 :size="14" /> 校验 / 自动修复</h3>
              <ul ref="validationPanel">
                <li v-for="item in validationLog.slice(-6)" :key="item">{{ item }}</li>
              </ul>
            </article>
          </div>
        </section>

        <div v-if="settingsOpen" class="settings-modal-backdrop" @click.self="settingsOpen = false">
          <section class="settings-modal" role="dialog" aria-modal="true" aria-label="生成基础设置">
            <header class="settings-modal-head">
              <div>
                <Settings :size="18" />
                <div>
                  <h3>生成基础设置</h3>
                  <p>控制 AI 生成 DSL 时使用的模型、温度和思考模式</p>
                </div>
              </div>
              <button class="icon-button" title="关闭" @click="settingsOpen = false">
                <X :size="16" />
              </button>
            </header>

            <div class="settings-modal-body">
              <label class="setting-field">
                <span>模型名称</span>
                <select v-model="generationModel" :disabled="isGenerating">
                  <option value="qwen3.5-plus">qwen3.5-plus</option>
                  <option value="qwen3.7-plus">qwen3.7-plus</option>
                  <option value="qwen-plus">qwen-plus</option>
                </select>
              </label>

              <label class="setting-field">
                <span>温度</span>
                <input
                  v-model.number="generationTemperature"
                  type="number"
                  min="0"
                  max="2"
                  step="0.1"
                  :disabled="isGenerating"
                />
              </label>

              <label class="setting-toggle">
                <span>
                  <strong>思考模式</strong>
                  <small>开启后原生请求模型返回 reasoning_content</small>
                </span>
                <input v-model="enableThinking" type="checkbox" :disabled="isGenerating" />
              </label>
            </div>

            <footer class="settings-modal-actions">
              <button class="primary-button" @click="settingsOpen = false">完成</button>
            </footer>
          </section>
        </div>

        <div v-if="boardOpen" class="board-modal-backdrop" @click.self="boardOpen = false">
          <section class="board-modal" role="dialog" aria-modal="true" aria-label="流程列表">
            <header class="board-modal-head">
              <div>
                <h3>流程列表</h3>
                <p>查看已保存、已发布的工作流，刷新后可从这里打开</p>
              </div>
              <button class="icon-button" title="关闭" @click="boardOpen = false">
                <X :size="16" />
              </button>
            </header>

            <div class="board-toolbar">
              <label class="board-search">
                <Search :size="14" />
                <input v-model="boardQuery" placeholder="搜索标题、流程 ID、状态或更新时间" />
              </label>
              <span class="board-count">{{ filteredWorkflowRecords.length }} / {{ workflowRecords.length }}</span>
            </div>

            <div class="board-table">
              <div class="board-row board-row-head">
                <span>标题</span>
                <span>状态</span>
                <span>东八区更新时间</span>
                <span>操作</span>
              </div>
              <div v-if="isLoadingBoard" class="board-empty">流程列表加载中...</div>
              <div v-else-if="!filteredWorkflowRecords.length" class="board-empty">
                {{ boardQuery.trim() ? '没有匹配的流程' : '暂无已保存流程' }}
              </div>
              <template v-else>
                <div
                  v-for="record in filteredWorkflowRecords"
                  :key="record.workflowId"
                  class="board-row"
                  :class="{ 'current-workflow': isCurrentWorkflow(record) }"
                >
                  <strong>
                    <span>{{ record.name }}</span>
                    <em v-if="isCurrentWorkflow(record)">当前</em>
                  </strong>
                  <span class="status-pill" :class="{ published: Boolean(record.publishedVersionId) }">
                    {{ workflowStatus(record) }}
                  </span>
                  <time>{{ formatEast8Time(record.updatedAt) }}</time>
                  <div class="board-actions-cell">
                    <button class="ghost-button compact" @click="loadBoardWorkflow(record)">打开</button>
                    <button
                      class="ghost-button compact danger"
                      :disabled="isDeletingWorkflow"
                      @click="requestDeleteWorkflow(record)"
                    >
                      <Trash2 :size="13" />
                      <span>删除</span>
                    </button>
                  </div>
                </div>
              </template>
            </div>
          </section>
        </div>

        <div v-if="deleteCandidate" class="confirm-modal-backdrop" @click.self="cancelDeleteWorkflow">
          <section class="confirm-modal" role="dialog" aria-modal="true" aria-label="删除流程确认">
            <header class="confirm-modal-head">
              <div>
                <h3>删除流程</h3>
                <p>确认删除「{{ deleteCandidate.name }}」？该流程的草稿和发布版本都会被移除。</p>
              </div>
            </header>
            <footer class="confirm-modal-actions">
              <button class="ghost-button" :disabled="isDeletingWorkflow" @click="cancelDeleteWorkflow">取消</button>
              <button class="primary-button danger-solid" :disabled="isDeletingWorkflow" @click="confirmDeleteWorkflow">
                <Loader2 v-if="isDeletingWorkflow" :size="15" class="spin" />
                <Trash2 v-else :size="15" />
                <span>{{ isDeletingWorkflow ? '删除中' : '确认删除' }}</span>
              </button>
            </footer>
          </section>
        </div>

        <div v-if="newCanvasOpen" class="confirm-modal-backdrop" @click.self="cancelNewCanvas">
          <section class="confirm-modal new-canvas-modal" role="dialog" aria-modal="true" aria-label="新建画布">
            <header class="confirm-modal-head">
              <div>
                <h3>新建画布</h3>
                <p v-if="hasUnsavedChanges">当前流程存在未保存改动，新建画布前请选择保存或放弃当前改动。</p>
                <p v-else>选择从空白画布开始，或载入一份可编辑的样例流程。</p>
              </div>
            </header>

            <div class="new-canvas-options">
              <button
                type="button"
                class="new-canvas-option"
                :class="{ active: newCanvasMode === 'blank' }"
                @click="newCanvasMode = 'blank'"
              >
                <strong>空白画布</strong>
                <span>不预置节点，适合从 AI 编排或手动拖拽开始。</span>
              </button>
              <button
                type="button"
                class="new-canvas-option"
                :class="{ active: newCanvasMode === 'sample' }"
                @click="newCanvasMode = 'sample'"
              >
                <strong>样例画布</strong>
                <span>载入智能客服工单样例，便于快速查看节点和连线效果。</span>
              </button>
            </div>

            <footer class="confirm-modal-actions">
              <button class="ghost-button" :disabled="isSaving" @click="cancelNewCanvas">取消</button>
              <button
                v-if="hasUnsavedChanges"
                class="ghost-button danger"
                :disabled="isSaving"
                @click="createNewCanvas(false)"
              >
                放弃改动并新建
              </button>
              <button class="primary-button" :disabled="isSaving" @click="createNewCanvas(hasUnsavedChanges)">
                <Loader2 v-if="isSaving" :size="15" class="spin" />
                <span>{{ isSaving ? '保存中' : hasUnsavedChanges ? '保存并新建' : '创建画布' }}</span>
              </button>
            </footer>
          </section>
        </div>

        <div v-if="refreshConfirmOpen" class="confirm-modal-backdrop" @click.self="cancelRefresh">
          <section class="confirm-modal unsaved-modal" role="dialog" aria-modal="true" aria-label="未保存刷新确认">
            <header class="confirm-modal-head">
              <div>
                <h3>当前流程尚未保存</h3>
                <p>刷新页面会丢失当前画布上的未保存改动。你可以先保存草稿，也可以放弃改动并继续刷新。</p>
              </div>
            </header>
            <footer class="confirm-modal-actions">
              <button class="ghost-button" :disabled="isSaving" @click="cancelRefresh">留在页面</button>
              <button class="ghost-button danger" :disabled="isSaving" @click="reloadWithoutSaving">直接刷新</button>
              <button class="primary-button" :disabled="isSaving" @click="saveAndReload">
                <Loader2 v-if="isSaving" :size="15" class="spin" />
                <span>{{ isSaving ? '保存中' : '保存并刷新' }}</span>
              </button>
            </footer>
          </section>
        </div>

        <footer class="debug-console">
          <div class="debug-title">
            <Terminal :size="14" />
            <strong>调试控制台</strong>
          </div>
          <span v-for="item in runLog" :key="item">{{ item }}</span>
          <span v-if="selectedNodeId">当前节点：{{ selectedNodeId }}</span>
        </footer>
      </main>

      <ConfigPanel
        :node="selectedNode"
        :collapsed="configCollapsed"
        @update-config="store.updateSelectedConfig"
        @validate="store.validateCurrentDsl"
        @toggle="configCollapsed = !configCollapsed"
      />
    </div>
  </div>
</template>
