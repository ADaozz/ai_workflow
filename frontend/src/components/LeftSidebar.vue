<script setup lang="ts">
import { ChevronLeft, ChevronRight, Plus } from 'lucide-vue-next'
import { nodeCatalog, type NodeMeta } from '../lib/nodeCatalog'

defineProps<{ activeKind: string; collapsed: boolean }>()
const emit = defineEmits<{ addNode: [meta: NodeMeta]; addCustom: []; toggle: [] }>()
</script>

<template>
  <aside class="left-sidebar" :class="{ collapsed }">
    <button class="sidebar-toggle" :title="collapsed ? '展开节点栏' : '收起节点栏'" @click="emit('toggle')">
      <ChevronRight v-if="collapsed" :size="16" />
      <ChevronLeft v-else :size="16" />
    </button>

    <div class="side-title">
      <div class="side-title-icon">⌘</div>
      <div class="side-title-copy">
        <h2>节点组件</h2>
        <p>点击添加到画布</p>
      </div>
    </div>

    <nav class="catalog-list">
      <button
        v-for="item in nodeCatalog"
        :key="item.kind"
        class="catalog-item"
        :class="{ active: item.kind === activeKind }"
        :style="{ '--accent': item.accent, '--accent-soft': item.accentSoft }"
        @click="emit('addNode', item)"
      >
        <component :is="item.icon" :size="16" />
        <span>{{ item.label }}</span>
      </button>
    </nav>

    <button class="custom-node" @click="emit('addCustom')">
      <Plus :size="16" />
      <span>添加自定义节点</span>
    </button>
  </aside>
</template>
