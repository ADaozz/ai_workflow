<script setup lang="ts">
import type { WorkflowPort } from '../../lib/workflowSchema'

defineProps<{
  title: string
  emptyText: string
  ports: WorkflowPort[]
}>()
</script>

<template>
  <section class="param-section">
    <div class="section-title">{{ title }}</div>
    <div v-if="ports.length" class="param-table">
      <div class="param-row head">
        <span>参数名</span>
        <span>变量 ID</span>
        <span>类型</span>
      </div>
      <div v-for="port in ports" :key="port.id" class="param-row">
        <strong>{{ port.label }}</strong>
        <code>{{ port.id }}</code>
        <em>{{ port.type }}</em>
      </div>
    </div>
    <p v-else class="empty-tip">{{ emptyText }}</p>
  </section>
</template>
