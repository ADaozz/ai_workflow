<script setup lang="ts">
import type { FlowNodeData } from '../../lib/flowTransform'

defineProps<{ data: FlowNodeData }>()
const emit = defineEmits<{ updateConfig: [key: string, value: unknown] }>()
</script>

<template>
  <label class="field">
    <span>分支规则</span>
    <textarea
      rows="4"
      :value="Array.isArray(data.config.rules) ? data.config.rules.join('\n') : ''"
      @input="emit('updateConfig', 'rules', ($event.target as HTMLTextAreaElement).value.split('\n').filter(Boolean))"
    />
  </label>
</template>
