<script setup lang="ts">
import { computed } from 'vue'
import { Bug, ChevronLeft, ChevronRight, SlidersHorizontal } from 'lucide-vue-next'
import type { Node } from '@vue-flow/core'
import { getNodeMeta } from '../lib/nodeCatalog'
import type { FlowNodeData } from '../lib/flowTransform'
import PortsPreview from './config/PortsPreview.vue'
import LlmConfigPanel from './config/LlmConfigPanel.vue'
import KnowledgeConfigPanel from './config/KnowledgeConfigPanel.vue'
import ConditionConfigPanel from './config/ConditionConfigPanel.vue'
import HttpConfigPanel from './config/HttpConfigPanel.vue'
import ScriptConfigPanel from './config/ScriptConfigPanel.vue'

const props = defineProps<{
  node?: Node<FlowNodeData>
  collapsed?: boolean
}>()

const emit = defineEmits<{ updateConfig: [key: string, value: unknown]; validate: []; toggle: [] }>()

const data = computed(() => props.node?.data)
const meta = computed(() => (data.value ? getNodeMeta(data.value.kind) : undefined))
</script>

<template>
  <aside class="config-panel" :class="{ collapsed }">
    <header class="panel-head">
      <div><SlidersHorizontal :size="15" /> <span>节点配置</span></div>
      <button class="config-toggle" :title="collapsed ? '展开配置栏' : '折叠配置栏'" @click="emit('toggle')">
        <ChevronLeft v-if="collapsed" :size="16" />
        <ChevronRight v-else :size="16" />
      </button>
    </header>

    <template v-if="!collapsed && data && meta">
      <section class="node-inspector">
        <span class="inspector-icon" :style="{ color: meta.accent, background: meta.accentSoft }">
          <component :is="meta.icon" :size="20" />
        </span>
        <div>
          <h3>{{ data.label }}</h3>
          <code>id: {{ data.id }}</code>
        </div>
      </section>

      <section class="form-stack">
        <PortsPreview title="输入参数" empty-text="该节点不需要上游输入。" :ports="data.inputs" />
        <PortsPreview title="输出参数" empty-text="该节点没有显式输出。" :ports="data.outputs" />

        <LlmConfigPanel
          v-if="data.kind === 'llm'"
          :data="data"
          @update-config="(key, value) => emit('updateConfig', key, value)"
        />
        <KnowledgeConfigPanel
          v-else-if="data.kind === 'knowledge'"
          :data="data"
          @update-config="(key, value) => emit('updateConfig', key, value)"
        />
        <ConditionConfigPanel
          v-else-if="data.kind === 'condition'"
          :data="data"
          @update-config="(key, value) => emit('updateConfig', key, value)"
        />
        <HttpConfigPanel
          v-else-if="data.kind === 'http'"
          :data="data"
          @update-config="(key, value) => emit('updateConfig', key, value)"
        />
        <ScriptConfigPanel
          v-else-if="data.kind === 'script'"
          :data="data"
          @update-config="(key, value) => emit('updateConfig', key, value)"
        />
      </section>
    </template>

    <div v-else-if="collapsed" class="config-collapsed-body">
      <SlidersHorizontal :size="18" />
      <span>节点配置</span>
    </div>

    <footer v-if="!collapsed" class="panel-foot">
      <button class="ghost-button wide" @click="emit('validate')"><Bug :size="15" /> 测试节点 / DSL</button>
    </footer>
  </aside>
</template>
