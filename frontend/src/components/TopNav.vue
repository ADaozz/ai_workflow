<script setup lang="ts">
import { FilePlus2, History, Menu, Play, Settings } from 'lucide-vue-next'

defineProps<{
  workflowName: string
  hasUnsavedChanges: boolean
  isSaving: boolean
  isPublishing: boolean
}>()
defineEmits<{
  openSettings: []
  openBoard: []
  openNewCanvas: []
  save: []
  publish: []
}>()
</script>

<template>
  <header class="top-nav">
    <div class="nav-left">
      <button class="icon-button" title="菜单"><Menu :size="20" /></button>
      <h1>AI 工作流编排</h1>
      <nav class="crumbs">
        <span>应用</span>
        <span>/</span>
        <strong>{{ workflowName }}</strong>
      </nav>
    </div>
    <div class="nav-actions">
      <button class="icon-button" title="运行"><Play :size="15" /></button>
      <button class="ghost-button compact nav-list-button" title="新建画布" @click="$emit('openNewCanvas')">
        <FilePlus2 :size="15" />
        <span>新建画布</span>
      </button>
      <button class="ghost-button compact nav-list-button" title="流程列表" @click="$emit('openBoard')">
        <History :size="15" />
        <span>流程列表</span>
      </button>
      <button class="icon-button" title="设置" @click="$emit('openSettings')"><Settings :size="15" /></button>
      <span class="nav-divider" />
      <button class="ghost-button" :disabled="isSaving" @click="$emit('save')">
        {{ isSaving ? '保存中' : hasUnsavedChanges ? '保存 *' : '已保存' }}
      </button>
      <button class="primary-button" :disabled="isPublishing" @click="$emit('publish')">
        {{ isPublishing ? '发布中' : '发布' }}
      </button>
      <div class="avatar">AI</div>
    </div>
  </header>
</template>
