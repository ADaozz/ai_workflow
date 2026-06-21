<script setup lang="ts">
import { computed, ref } from 'vue'
import { Loader2, Plus, Trash2 } from 'lucide-vue-next'
import type { FlowNodeData } from '../../lib/flowTransform'
import { testHttpNode } from '../../lib/workflowApi'

const props = defineProps<{ data: FlowNodeData }>()
const emit = defineEmits<{ updateConfig: [key: string, value: unknown] }>()

const testing = ref(false)
const testResult = ref<Record<string, unknown> | null>(null)
const httpAuth = computed(() => configRecord('auth'))
const httpRetry = computed(() => configRecord('retry'))
const httpExtract = computed(() => configRecord('extract'))

type HttpKeyValue = {
  enabled?: boolean
  key: string
  value: string
  description?: string
}

const httpMethods = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS']
const authTypes = [
  { value: 'none', label: '无认证' },
  { value: 'bearer', label: 'Bearer Token' },
  { value: 'basic', label: 'Basic Auth' },
  { value: 'apiKey', label: 'API Key' }
]
const bodyTypes = [
  { value: 'none', label: '无 Body' },
  { value: 'json', label: 'JSON' },
  { value: 'form', label: 'Form Data' },
  { value: 'x-www-form-urlencoded', label: 'x-www-form-urlencoded' },
  { value: 'raw', label: 'Raw' }
]
const responseTypes = [
  { value: 'json', label: 'JSON' },
  { value: 'text', label: 'Text' },
  { value: 'blob', label: 'Blob' },
  { value: 'auto', label: '自动识别' }
]

function configRecord(key: string): Record<string, unknown> {
  const value = props.data.config?.[key]
  return value && typeof value === 'object' && !Array.isArray(value) ? { ...(value as Record<string, unknown>) } : {}
}

function httpKeyValueList(key: 'queryParams' | 'headers'): HttpKeyValue[] {
  const value = props.data.config?.[key]
  if (!Array.isArray(value)) return []
  return value.map((item) => ({
    enabled: item?.enabled !== false,
    key: String(item?.key ?? ''),
    value: String(item?.value ?? ''),
    description: String(item?.description ?? '')
  }))
}

function updateHttpList(key: 'queryParams' | 'headers', index: number, field: keyof HttpKeyValue, value: unknown) {
  const next = httpKeyValueList(key)
  next[index] = { ...next[index], [field]: value }
  emit('updateConfig', key, next)
}

function addHttpListItem(key: 'queryParams' | 'headers') {
  emit('updateConfig', key, [...httpKeyValueList(key), { enabled: true, key: '', value: '', description: '' }])
}

function removeHttpListItem(key: 'queryParams' | 'headers', index: number) {
  emit('updateConfig', key, httpKeyValueList(key).filter((_, itemIndex) => itemIndex !== index))
}

function updateHttpAuth(field: string, value: unknown) {
  emit('updateConfig', 'auth', { ...configRecord('auth'), [field]: value })
}

function updateHttpRetry(field: string, value: unknown) {
  emit('updateConfig', 'retry', { ...configRecord('retry'), [field]: value })
}

function updateHttpExtract(field: string, value: unknown) {
  emit('updateConfig', 'extract', { ...configRecord('extract'), [field]: value })
}

async function sendTest() {
  if (testing.value) return
  testing.value = true
  testResult.value = null
  try {
    testResult.value = await testHttpNode(props.data.config)
  } catch (error) {
    testResult.value = {
      ok: false,
      error: error instanceof Error ? error.message : String(error)
    }
  } finally {
    testing.value = false
  }
}
</script>

<template>
  <section class="http-debugger">
    <div class="section-title">HTTP 请求调试</div>

    <div class="http-request-line">
      <select
        :value="String(data.config.method ?? 'POST')"
        @change="emit('updateConfig', 'method', ($event.target as HTMLSelectElement).value)"
      >
        <option v-for="method in httpMethods" :key="method" :value="method">{{ method }}</option>
      </select>
      <input
        :value="String(data.config.url ?? '')"
        placeholder="https://api.example.com/action"
        @input="emit('updateConfig', 'url', ($event.target as HTMLInputElement).value)"
      />
      <button type="button" class="primary-button compact" :disabled="testing" @click="sendTest">
        <Loader2 v-if="testing" :size="13" class="spin" />
        <span>{{ testing ? '测试中' : '发送测试' }}</span>
      </button>
    </div>

    <label class="field">
      <span>接口说明</span>
      <input
        :value="String(data.config.description ?? '')"
        placeholder="描述这个接口在流程中的用途"
        @input="emit('updateConfig', 'description', ($event.target as HTMLInputElement).value)"
      />
    </label>

    <section v-if="testResult" class="http-test-result" :class="{ error: testResult.ok === false }">
      <strong>{{ testResult.ok === false ? '测试失败' : '测试完成' }}</strong>
      <code>status: {{ testResult.status ?? '-' }} · duration: {{ testResult.duration ?? '-' }}ms</code>
      <pre>{{ JSON.stringify(testResult.body ?? testResult.error ?? testResult, null, 2) }}</pre>
    </section>

    <section class="http-section">
      <div class="section-title">认证</div>
      <div class="http-grid two">
        <label class="field compact">
          <span>认证方式</span>
          <select
            :value="String(httpAuth.type ?? 'none')"
            @change="updateHttpAuth('type', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="auth in authTypes" :key="auth.value" :value="auth.value">{{ auth.label }}</option>
          </select>
        </label>
        <label v-if="httpAuth.type === 'apiKey'" class="field compact">
          <span>Header 名称</span>
          <input
            :value="String(httpAuth.keyName ?? 'Authorization')"
            @input="updateHttpAuth('keyName', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label v-if="httpAuth.type === 'bearer' || httpAuth.type === 'apiKey'" class="field compact">
          <span>Token / Key</span>
          <input
            :value="String(httpAuth.token ?? '')"
            placeholder="{{context.apiKey}}"
            @input="updateHttpAuth('token', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label v-if="httpAuth.type === 'basic'" class="field compact">
          <span>用户名</span>
          <input
            :value="String(httpAuth.username ?? '')"
            @input="updateHttpAuth('username', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label v-if="httpAuth.type === 'basic'" class="field compact">
          <span>密码</span>
          <input
            type="password"
            :value="String(httpAuth.password ?? '')"
            @input="updateHttpAuth('password', ($event.target as HTMLInputElement).value)"
          />
        </label>
      </div>
    </section>

    <section class="http-section">
      <div class="section-title split-label">
        Query 参数
        <button type="button" @click="addHttpListItem('queryParams')"><Plus :size="13" /> 添加</button>
      </div>
      <div class="http-kv-table">
        <div class="http-kv-row head">
          <span>启用</span>
          <span>参数名</span>
          <span>参数值</span>
          <span>说明</span>
          <span></span>
        </div>
        <div v-for="(item, index) in httpKeyValueList('queryParams')" :key="`query-${index}`" class="http-kv-row">
          <input
            type="checkbox"
            :checked="item.enabled !== false"
            @change="updateHttpList('queryParams', index, 'enabled', ($event.target as HTMLInputElement).checked)"
          />
          <input :value="item.key" placeholder="page" @input="updateHttpList('queryParams', index, 'key', ($event.target as HTMLInputElement).value)" />
          <input :value="item.value" placeholder="{{payload.page}}" @input="updateHttpList('queryParams', index, 'value', ($event.target as HTMLInputElement).value)" />
          <input :value="item.description" placeholder="可选" @input="updateHttpList('queryParams', index, 'description', ($event.target as HTMLInputElement).value)" />
          <button type="button" class="icon-button" title="删除参数" @click="removeHttpListItem('queryParams', index)">
            <Trash2 :size="13" />
          </button>
        </div>
        <p v-if="!httpKeyValueList('queryParams').length" class="empty-tip">暂无 Query 参数。</p>
      </div>
    </section>

    <section class="http-section">
      <div class="section-title split-label">
        Headers
        <button type="button" @click="addHttpListItem('headers')"><Plus :size="13" /> 添加</button>
      </div>
      <div class="http-kv-table">
        <div class="http-kv-row head">
          <span>启用</span>
          <span>Header</span>
          <span>值</span>
          <span>说明</span>
          <span></span>
        </div>
        <div v-for="(item, index) in httpKeyValueList('headers')" :key="`header-${index}`" class="http-kv-row">
          <input
            type="checkbox"
            :checked="item.enabled !== false"
            @change="updateHttpList('headers', index, 'enabled', ($event.target as HTMLInputElement).checked)"
          />
          <input :value="item.key" placeholder="Content-Type" @input="updateHttpList('headers', index, 'key', ($event.target as HTMLInputElement).value)" />
          <input :value="item.value" placeholder="application/json" @input="updateHttpList('headers', index, 'value', ($event.target as HTMLInputElement).value)" />
          <input :value="item.description" placeholder="可选" @input="updateHttpList('headers', index, 'description', ($event.target as HTMLInputElement).value)" />
          <button type="button" class="icon-button" title="删除 Header" @click="removeHttpListItem('headers', index)">
            <Trash2 :size="13" />
          </button>
        </div>
        <p v-if="!httpKeyValueList('headers').length" class="empty-tip">暂无 Header。</p>
      </div>
    </section>

    <section class="http-section">
      <div class="section-title">Body</div>
      <div class="http-grid two">
        <label class="field compact">
          <span>Body 类型</span>
          <select
            :value="String(data.config.bodyType ?? 'json')"
            @change="emit('updateConfig', 'bodyType', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="type in bodyTypes" :key="type.value" :value="type.value">{{ type.label }}</option>
          </select>
        </label>
        <label class="field compact">
          <span>响应类型</span>
          <select
            :value="String(data.config.responseType ?? 'json')"
            @change="emit('updateConfig', 'responseType', ($event.target as HTMLSelectElement).value)"
          >
            <option v-for="type in responseTypes" :key="type.value" :value="type.value">{{ type.label }}</option>
          </select>
        </label>
      </div>
      <label class="field">
        <span>请求 Body</span>
        <textarea
          class="code-editor http-body-editor"
          rows="10"
          spellcheck="false"
          :value="String(data.config.body ?? '')"
          @input="emit('updateConfig', 'body', ($event.target as HTMLTextAreaElement).value)"
        />
      </label>
    </section>

    <section class="http-section">
      <div class="section-title">超时 / 重试</div>
      <div class="http-grid two">
        <label class="field compact">
          <span>超时时间（秒）</span>
          <input
            type="number"
            min="1"
            :value="Number(data.config.timeout ?? 30)"
            @input="emit('updateConfig', 'timeout', Number(($event.target as HTMLInputElement).value))"
          />
        </label>
        <label class="setting-toggle inline-toggle">
          <span>
            <strong>跟随重定向</strong>
            <small>允许 301/302 自动跳转</small>
          </span>
          <input
            type="checkbox"
            :checked="data.config.followRedirects !== false"
            @change="emit('updateConfig', 'followRedirects', ($event.target as HTMLInputElement).checked)"
          />
        </label>
        <label class="setting-toggle inline-toggle">
          <span>
            <strong>失败重试</strong>
            <small>网络错误或 5xx 时重试</small>
          </span>
          <input
            type="checkbox"
            :checked="Boolean(httpRetry.enabled)"
            @change="updateHttpRetry('enabled', ($event.target as HTMLInputElement).checked)"
          />
        </label>
        <label class="field compact">
          <span>重试次数</span>
          <input
            type="number"
            min="0"
            :value="Number(httpRetry.count ?? 0)"
            @input="updateHttpRetry('count', Number(($event.target as HTMLInputElement).value))"
          />
        </label>
        <label class="field compact">
          <span>重试间隔（毫秒）</span>
          <input
            type="number"
            min="0"
            step="100"
            :value="Number(httpRetry.intervalMs ?? 1000)"
            @input="updateHttpRetry('intervalMs', Number(($event.target as HTMLInputElement).value))"
          />
        </label>
      </div>
    </section>

    <section class="http-section">
      <div class="section-title">响应校验与输出映射</div>
      <div class="http-grid two">
        <label class="field compact">
          <span>成功状态码</span>
          <input
            :value="String(data.config.successStatusCodes ?? '200-299')"
            placeholder="200-299, 304"
            @input="emit('updateConfig', 'successStatusCodes', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="field compact">
          <span>状态码输出路径</span>
          <input
            :value="String(httpExtract.statusPath ?? 'status')"
            @input="updateHttpExtract('statusPath', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="field compact">
          <span>响应头输出路径</span>
          <input
            :value="String(httpExtract.headersPath ?? 'headers')"
            @input="updateHttpExtract('headersPath', ($event.target as HTMLInputElement).value)"
          />
        </label>
        <label class="field compact">
          <span>响应体输出路径</span>
          <input
            :value="String(httpExtract.bodyPath ?? 'body')"
            @input="updateHttpExtract('bodyPath', ($event.target as HTMLInputElement).value)"
          />
        </label>
      </div>
    </section>
  </section>
</template>
