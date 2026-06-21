<script setup lang="ts">
import type { FlowNodeData } from '../../lib/flowTransform'

defineProps<{ data: FlowNodeData }>()
const emit = defineEmits<{ updateConfig: [key: string, value: unknown] }>()
</script>

<template>
  <label class="field">
    <span>知识库</span>
    <input
      :value="String(data.config.collection ?? '客服知识库')"
      @input="emit('updateConfig', 'collection', ($event.target as HTMLInputElement).value)"
    />
  </label>

  <label class="field compact">
    <span>召回数量 Top K</span>
    <input
      type="number"
      :value="Number(data.config.topK ?? 5)"
      @input="emit('updateConfig', 'topK', Number(($event.target as HTMLInputElement).value))"
    />
  </label>
</template>
