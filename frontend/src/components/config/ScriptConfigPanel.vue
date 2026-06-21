<script setup lang="ts">
import { computed, ref } from 'vue'
import { GitCompare, Maximize2, X } from 'lucide-vue-next'
import type { FlowNodeData } from '../../lib/flowTransform'

const props = defineProps<{ data: FlowNodeData }>()
const emit = defineEmits<{ updateConfig: [key: string, value: unknown] }>()

const diffModalOpen = ref(false)
const previousScriptLines = computed(() => String(props.data.config.previousScript ?? '').split('\n'))
const currentScriptLines = computed(() => String(props.data.config.script ?? '').split('\n'))
const sideBySideDiff = computed(() => makeSideBySideDiff(previousScriptLines.value, currentScriptLines.value))

type DiffPair = {
  oldLine?: number
  oldText: string
  oldKind: 'same' | 'remove' | 'empty'
  newLine?: number
  newText: string
  newKind: 'same' | 'add' | 'empty'
}

function makeSideBySideDiff(previous: string[], current: string[]): DiffPair[] {
  const rows: DiffPair[] = []
  const max = Math.max(previous.length, current.length)
  for (let index = 0; index < max; index += 1) {
    const before = previous[index]
    const after = current[index]
    rows.push({
      oldLine: before === undefined ? undefined : index + 1,
      oldText: before ?? '',
      oldKind: before === undefined ? 'empty' : before === after ? 'same' : 'remove',
      newLine: after === undefined ? undefined : index + 1,
      newText: after ?? '',
      newKind: after === undefined ? 'empty' : before === after ? 'same' : 'add'
    })
  }
  return rows
}
</script>

<template>
  <label class="field compact">
    <span>运行环境</span>
    <select
      :value="String(data.config.runtime ?? 'python3')"
      @change="emit('updateConfig', 'runtime', ($event.target as HTMLSelectElement).value)"
    >
      <option value="python3">Python 3</option>
    </select>
  </label>

  <label class="field compact">
    <span>超时时间（秒）</span>
    <input
      type="number"
      min="1"
      :value="Number(data.config.timeout ?? 30)"
      @input="emit('updateConfig', 'timeout', Number(($event.target as HTMLInputElement).value))"
    />
  </label>

  <label class="field">
    <span class="split-label">Python 脚本 <button type="button">AI 生成脚本</button></span>
    <textarea
      class="code-editor"
      rows="14"
      spellcheck="false"
      :value="String(data.config.script ?? '')"
      @input="emit('updateConfig', 'script', ($event.target as HTMLTextAreaElement).value)"
    />
  </label>

  <section class="diff-section compact-diff-entry">
    <div class="section-title">脚本版本对比</div>
    <button class="diff-open-button" @click="diffModalOpen = true">
      <GitCompare :size="15" />
      <span>查看代码版本对比</span>
      <Maximize2 :size="14" />
    </button>
  </section>

  <Teleport to="body">
    <div v-if="diffModalOpen" class="diff-modal-backdrop" @click.self="diffModalOpen = false">
      <section class="diff-modal">
        <header class="diff-modal-head">
          <div>
            <GitCompare :size="18" />
            <div>
              <h3>脚本版本对比</h3>
              <p>{{ data.label }} · Python</p>
            </div>
          </div>
          <button class="icon-button" title="关闭" @click="diffModalOpen = false"><X :size="18" /></button>
        </header>

        <div class="diff-columns-head">
          <span>旧版代码</span>
          <span>新版代码</span>
        </div>

        <div class="diff-columns">
          <div class="diff-column">
            <div
              v-for="(row, index) in sideBySideDiff"
              :key="`old-${index}`"
              class="diff-code-row"
              :class="row.oldKind"
            >
              <span class="diff-gutter">{{ row.oldLine ?? '' }}</span>
              <span class="diff-symbol">{{ row.oldKind === 'remove' ? '-' : ' ' }}</span>
              <code>{{ row.oldText || ' ' }}</code>
            </div>
          </div>
          <div class="diff-column">
            <div
              v-for="(row, index) in sideBySideDiff"
              :key="`new-${index}`"
              class="diff-code-row"
              :class="row.newKind"
            >
              <span class="diff-gutter">{{ row.newLine ?? '' }}</span>
              <span class="diff-symbol">{{ row.newKind === 'add' ? '+' : ' ' }}</span>
              <code>{{ row.newText || ' ' }}</code>
            </div>
          </div>
        </div>
      </section>
    </div>
  </Teleport>
</template>
