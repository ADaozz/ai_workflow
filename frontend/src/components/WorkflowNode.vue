<script setup lang="ts">
import { Handle, Position, type NodeProps } from '@vue-flow/core'
import { Circle, CircleDot } from 'lucide-vue-next'
import { computed } from 'vue'
import { getNodeMeta } from '../lib/nodeCatalog'
import type { FlowNodeData } from '../lib/flowTransform'

const props = defineProps<NodeProps<FlowNodeData>>()

const meta = computed(() => getNodeMeta(props.data.kind))
const isDraft = computed(() => props.data.status === 'draft')
const isSelected = computed(() => props.selected)
const promptPreview = computed(() => {
  const prompt = props.data.config.systemPrompt
  return typeof prompt === 'string' && prompt ? `"${prompt.slice(0, 92)}..."` : ''
})
</script>

<template>
  <article
    class="workflow-node"
    :class="{ selected: isSelected, draft: isDraft }"
    :style="{ '--node-accent': meta.accent, '--node-accent-soft': meta.accentSoft }"
  >
    <header class="node-head">
      <div class="node-title">
        <span class="node-icon"><component :is="meta.icon" :size="15" /></span>
        <strong>{{ data.label }}</strong>
        <span v-if="isDraft" class="draft-chip">DRAFT</span>
      </div>
      <span class="status-dot" />
    </header>

    <section class="node-body">
      <div v-for="input in data.inputs" :key="input.id" class="port-row">
        <Handle :id="input.id" type="target" :position="Position.Left" class="flow-handle input" />
        <span class="port-label"><Circle :size="11" />{{ input.label }}</span>
      </div>

      <div v-if="promptPreview" class="prompt-preview">{{ promptPreview }}</div>

      <div class="output-group">
        <div v-for="output in data.outputs" :key="output.id" class="port-row output">
          <span class="port-label strong">{{ output.label }}</span>
          <span class="type-chip">{{ output.type }}</span>
          <CircleDot :size="11" :style="{ color: meta.accent }" />
          <Handle :id="output.id" type="source" :position="Position.Right" class="flow-handle output" />
        </div>
      </div>
    </section>
  </article>
</template>
