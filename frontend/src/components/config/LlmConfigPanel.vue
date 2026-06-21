<script setup lang="ts">
import { Info } from 'lucide-vue-next'
import type { FlowNodeData } from '../../lib/flowTransform'

defineProps<{ data: FlowNodeData }>()
const emit = defineEmits<{ updateConfig: [key: string, value: unknown] }>()
</script>

<template>
  <label class="field">
    <span>模型选择 <Info :size="12" /></span>
    <select
      :value="String(data.config.model ?? 'qwen-plus')"
      @change="emit('updateConfig', 'model', ($event.target as HTMLSelectElement).value)"
    >
      <option value="qwen-plus">Qwen Plus (Gateway)</option>
      <option value="qwen3.5-plus">Qwen 3.5 Plus (Gateway)</option>
      <option value="qwen3.7-plus">Qwen 3.7 Plus (Gateway)</option>
    </select>
  </label>

  <label class="field">
    <span class="split-label">系统提示词 <button type="button">AI 优化</button></span>
    <div class="prompt-box">
      <div class="var-row">
        <code v-for="input in data.inputs" :key="input.id">{ {{ input.label }} }</code>
      </div>
      <textarea
        rows="7"
        :value="String(data.config.systemPrompt ?? '')"
        @input="emit('updateConfig', 'systemPrompt', ($event.target as HTMLTextAreaElement).value)"
      />
    </div>
  </label>

  <div class="advanced">
    <strong>高级设置</strong>
    <label class="range-row">
      <span>温度</span>
      <code>{{ data.config.temperature ?? 0.2 }}</code>
      <input
        type="range"
        min="0"
        max="1"
        step="0.1"
        :value="data.config.temperature ?? 0.2"
        @input="emit('updateConfig', 'temperature', Number(($event.target as HTMLInputElement).value))"
      />
    </label>
    <label class="field compact">
      <span>最大 Tokens</span>
      <input
        type="number"
        :value="data.config.maxTokens ?? 2048"
        @input="emit('updateConfig', 'maxTokens', Number(($event.target as HTMLInputElement).value))"
      />
    </label>
  </div>
</template>
