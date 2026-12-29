<script setup>
import { computed, ref, watch } from 'vue'
import BaseModal from '@/components/ui/BaseModal.vue'
import { useAiConfigStore } from '@/stores/aiConfig'
import { useToastStore } from '@/stores/toast'

const ai = useAiConfigStore()
const toast = useToastStore()

const tab = ref('profiles')
const mode = ref('auto')
const profiles = ref([])
const activeId = ref('')
const selectedId = ref('')
const testResult = ref(null)
const formError = ref('')
let draftSeed = 0

const catalog = computed(() => ai.config?.catalog || [])
const effective = computed(() => ai.config?.effective || null)
const current = computed(
  () => profiles.value.find((p) => p.id === selectedId.value) || profiles.value[0] || null
)
const envNames = computed(() => {
  const env = ai.config?.env || {}
  return catalog.value.filter((item) => env[item.preset]).map((item) => item.label)
})
const enabledCount = computed(() => profiles.value.filter((p) => p.enabled).length)

watch(
  () => ai.isOpen,
  async (open) => {
    if (!open) return
    tab.value = 'profiles'
    testResult.value = null
    formError.value = ''
    try {
      if (!ai.config) await ai.load()
      hydrate()
    } catch (err) {
      formError.value = `配置加载失败：${err.message}`
    }
  },
  { immediate: true }
)

watch(selectedId, () => {
  testResult.value = null
  formError.value = ''
})

watch(
  profiles,
  () => {
    testResult.value = null
  },
  { deep: true }
)

function catalogMeta(preset) {
  return catalog.value.find((item) => item.preset === preset) || catalog.value[0] || null
}

function newDraft(meta) {
  draftSeed += 1
  return {
    id: `p_${Date.now().toString(36)}${draftSeed}`,
    name: meta?.label || '新 AI 配置',
    preset: meta?.preset || 'deepseek',
    enabled: true,
    base_url: meta?.base_url || '',
    model: meta?.model || '',
    resource_id: meta?.resource_id || '',
    api_key: '',
    clear_api_key: false,
    api_key_set: false,
    api_key_masked: '',
    api_key_source: 'none',
    status: 'draft',
    api_key_required: meta?.api_key_required ?? true,
    resource_id_required: meta?.resource_id_required ?? false,
    key_hint: meta?.key_hint || ''
  }
}

function fromSaved(p) {
  return { ...p, api_key: '', clear_api_key: false }
}

function applyEnvState(profile) {
  const env = ai.config?.env || {}
  if (!profile.api_key && !profile.clear_api_key && env[profile.preset]) {
    profile.api_key_set = true
    profile.api_key_source = 'env'
    profile.api_key_masked = ''
  }
}

function hydrate() {
  const cfg = ai.config
  if (!cfg) return
  mode.value = cfg.mode || 'auto'
  profiles.value = (cfg.profiles || []).map(fromSaved)
  activeId.value = cfg.active_id || profiles.value[0]?.id || ''
  if (!profiles.value.length) {
    const meta = catalogMeta(cfg.effective?.provider) || catalogMeta('deepseek')
    if (meta) {
      const draft = newDraft(meta)
      draft.name = cfg.effective?.profile_name || `${meta.label} 主配置`
      applyEnvState(draft)
      profiles.value = [draft]
      activeId.value = draft.id
    }
  }
  selectedId.value = activeId.value || profiles.value[0]?.id || ''
  testResult.value = null
  formError.value = ''
}

function presetLabel(preset) {
  return catalogMeta(preset)?.label || preset
}

function supportLabel(preset) {
  return catalogMeta(preset)?.support_label || ''
}

function statusLabel(profile) {
  if (!profile.enabled) return '已停用'
  if (profile.api_key_required && !profile.api_key && !profile.api_key_set) return '缺少密钥'
  if (profile.status === 'draft') return '未保存'
  return '就绪'
}

function statusTone(profile) {
  const label = statusLabel(profile)
  if (label === '缺少密钥') return 'attention'
  if (label === '就绪') return 'normal'
  return 'unknown'
}

function keyPlaceholder(profile) {
  if (profile.api_key_set && profile.api_key_source === 'saved') {
    return `已保存：${profile.api_key_masked}（留空保持）`
  }
  if (profile.api_key_set && profile.api_key_source === 'env') {
    return '使用环境变量密钥（留空即可）'
  }
  return profile.key_hint || '输入 API Key'
}

function keyHint(profile) {
  if (profile.api_key_source === 'saved' && profile.api_key_set) return `已保存密钥 ${profile.api_key_masked}`
  if (profile.api_key_source === 'env' && profile.api_key_set) return '当前使用环境变量中的密钥，保存界面配置可覆盖'
  if (profile.api_key_required) return '仅保存在本机 backend/data/ai_config.json，接口只返回掩码'
  return '该提供商可留空（如 Ollama / 自建服务）'
}

function onPresetChange() {
  const profile = current.value
  if (!profile) return
  const meta = catalogMeta(profile.preset)
  if (!meta) return
  const wasSavedKey = profile.api_key_set && profile.api_key_source === 'saved'
  profile.base_url = meta.base_url
  profile.model = meta.model
  profile.resource_id = meta.resource_id
  profile.api_key_required = meta.api_key_required
  profile.resource_id_required = meta.resource_id_required
  profile.key_hint = meta.key_hint
  if (wasSavedKey) {
    profile.clear_api_key = true
    profile.api_key = ''
  }
  profile.api_key_set = false
  profile.api_key_masked = ''
  profile.api_key_source = 'none'
  if (!profile.name || catalog.value.some((item) => item.label === profile.name)) {
    profile.name = meta.label
  }
  applyEnvState(profile)
  testResult.value = null
}

function addProfile(preset) {
  const meta = catalogMeta(preset)
  if (!meta) return
  if (profiles.value.length >= 12) {
    toast.error('最多保存 12 份 AI 配置')
    return
  }
  const count = profiles.value.filter((p) => p.preset === meta.preset).length
  const draft = newDraft(meta)
  draft.name = count ? `${meta.label} ${count + 1}` : meta.label
  applyEnvState(draft)
  profiles.value.push(draft)
  selectedId.value = draft.id
  if (!activeId.value) activeId.value = draft.id
  tab.value = 'profiles'
  testResult.value = null
}

function removeProfile(id) {
  const index = profiles.value.findIndex((p) => p.id === id)
  if (index < 0) return
  profiles.value.splice(index, 1)
  if (selectedId.value === id) selectedId.value = profiles.value[0]?.id || ''
  if (activeId.value === id) activeId.value = profiles.value.find((p) => p.enabled)?.id || ''
}

function setActive(id) {
  activeId.value = id
  const profile = profiles.value.find((p) => p.id === id)
  if (profile) profile.enabled = true
}

function onEnabledChange(profile) {
  if (profile.enabled) {
    if (!activeId.value) activeId.value = profile.id
    return
  }
  if (activeId.value === profile.id) {
    activeId.value = profiles.value.find((p) => p.enabled && p.id !== profile.id)?.id || ''
  }
}

function clearKey(profile) {
  profile.api_key = ''
  profile.clear_api_key = true
  profile.api_key_set = false
  profile.api_key_masked = ''
  profile.api_key_source = 'none'
  testResult.value = null
}

function profilePayload(profile) {
  const payload = {
    id: profile.id,
    name: (profile.name || '').trim(),
    preset: profile.preset,
    enabled: Boolean(profile.enabled),
    base_url: (profile.base_url || '').trim(),
    model: (profile.model || '').trim(),
    resource_id: (profile.resource_id || '').trim()
  }
  if ((profile.api_key || '').trim()) payload.api_key = profile.api_key.trim()
  if (profile.clear_api_key) payload.clear_api_key = true
  return payload
}

function validate() {
  if (mode.value === 'auto' && !profiles.value.length) {
    return '至少添加一份 AI 配置，或将启用策略设为「关闭 · 仅规则引擎」。'
  }
  for (const profile of profiles.value) {
    if (!(profile.name || '').trim()) return '每个配置都需要填写名称。'
    if (!(profile.base_url || '').trim()) return `「${profile.name || '未命名'}」缺少 Base URL。`
    if (!/^https?:\/\//i.test(profile.base_url.trim())) {
      return `「${profile.name || '未命名'}」的 Base URL 需以 http:// 或 https:// 开头。`
    }
    if (!(profile.model || '').trim()) return `「${profile.name || '未命名'}」缺少模型名称。`
    if (profile.resource_id_required && !(profile.resource_id || '').trim()) {
      return `「${profile.name || '未命名'}」需要填写 Resource ID。`
    }
  }
  if (mode.value === 'auto' && !enabledCount.value) return '启用策略为自动时，至少需要启用一份配置。'
  return ''
}

async function save() {
  formError.value = validate()
  if (formError.value) return
  try {
    await ai.save({
      mode: mode.value,
      active_id: activeId.value,
      profiles: profiles.value.map(profilePayload)
    })
    ai.closeDialog()
    toast.push('AI 配置已保存，分析接口即时生效')
  } catch (err) {
    formError.value = `保存失败：${err.message}`
    toast.error(`AI 配置保存失败：${err.message}`)
  }
}

async function testConnection() {
  const profile = current.value
  if (!profile) return
  formError.value = ''
  if (!(profile.base_url || '').trim() || !(profile.model || '').trim()) {
    formError.value = '请先填写 Base URL 与模型名称，再进行连通性测试。'
    return
  }
  testResult.value = null
  const result = await ai.test(profilePayload(profile))
  testResult.value = result
}

function onModalToggle(value) {
  if (!value) ai.closeDialog()
}

async function retryLoad() {
  formError.value = ''
  try {
    await ai.reload()
    hydrate()
  } catch (err) {
    formError.value = `配置加载失败：${err.message}`
  }
}
</script>

<template>
  <BaseModal
    :model-value="ai.isOpen"
    title="AI 模型配置"
    meta="支持多份 AI 配置与自动回退；已内置 DeepSeek、讯飞星辰、OpenAI、通义千问、智谱、Kimi、豆包、硅基流动、Ollama 等接入方式。"
    @update:model-value="onModalToggle"
  >
    <div v-if="ai.loading && !ai.config" class="empty">正在读取 AI 配置…</div>

    <template v-else>
      <div class="ai-toolbar">
        <label class="ai-mode">
          <span class="ai-toolbar-label">启用策略</span>
          <select v-model="mode" :disabled="ai.saving">
            <option value="auto">自动 · 按优先级调用，失败自动回退</option>
            <option value="off">关闭 · 仅使用规则引擎</option>
          </select>
        </label>
        <div class="ai-effective">
          <span class="badge" :class="effective?.available && mode === 'auto' ? 'normal' : 'unknown'">
            {{ mode === 'off' ? '已关闭' : effective?.available ? '已就绪' : '规则引擎' }}
          </span>
          <span v-if="mode === 'auto' && effective?.available" class="ai-effective-text">
            {{ effective.provider_label }} · {{ effective.model }}
            <span class="faint">
              （{{ effective.source === 'env' ? '环境变量' : effective.source === 'saved' ? '界面配置' : '未配置' }}）
            </span>
          </span>
          <span v-else class="ai-effective-text faint">
            {{ mode === 'off' ? '保存后大模型接口只返回规则摘要' : '完成下方配置后生效' }}
          </span>
        </div>
      </div>
      <p v-if="envNames.length" class="ai-env-note">
        检测到环境变量密钥：{{ envNames.join('、') }}；界面 API Key 留空时自动使用。
      </p>

      <div class="ai-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'profiles'"
          :class="{ active: tab === 'profiles' }"
          @click="tab = 'profiles'"
        >
          配置档案 <span class="count">{{ profiles.length }}</span>
        </button>
        <button
          type="button"
          role="tab"
          :aria-selected="tab === 'catalog'"
          :class="{ active: tab === 'catalog' }"
          @click="tab = 'catalog'"
        >
          支持的 AI <span class="count">{{ catalog.length }}</span>
        </button>
      </div>

      <div v-if="formError" class="ai-form-error">
        {{ formError }}
        <button v-if="!ai.config" type="button" class="secondary small" @click="retryLoad">重试</button>
      </div>

      <div v-if="tab === 'profiles'" class="ai-layout">
        <aside class="ai-profiles">
          <div class="ai-profiles-head">
            <span>配置档案</span>
            <button type="button" class="ghost small" @click="addProfile('deepseek')">+ 新增</button>
          </div>
          <div
            v-for="profile in profiles"
            :key="profile.id"
            class="ai-profile"
            :class="{ active: profile.id === selectedId, disabled: !profile.enabled }"
          >
            <button type="button" class="ai-profile-main" @click="selectedId = profile.id">
              <span class="ai-profile-name">
                <span class="ai-profile-title" :title="profile.name">{{ profile.name || '未命名配置' }}</span>
              </span>
              <span class="ai-profile-sub">
                <span v-if="profile.id === activeId" class="ai-priority">优先</span>
                <span class="ai-profile-sub-text">{{ presetLabel(profile.preset) }} · {{ profile.model || '未填模型' }}</span>
              </span>
            </button>
            <span class="ai-profile-side">
              <span class="badge" :class="statusTone(profile)">{{ statusLabel(profile) }}</span>
              <button type="button" class="ai-del" title="删除此配置" @click="removeProfile(profile.id)">×</button>
            </span>
          </div>
          <div v-if="!profiles.length" class="empty">尚无配置，点击「+ 新增」开始</div>
          <p class="ai-aside-hint">
            优先档案失败后，按列表顺序自动尝试其它启用配置（最多 3 份）；全部失败时分析接口返回错误。
          </p>
        </aside>

        <section v-if="current" class="ai-editor">
          <div class="ai-editor-head">
            <div class="ai-editor-title-row">
              <span class="ai-editor-title">{{ current.name || '未命名配置' }}</span>
              <span class="badge" :class="current.id === activeId ? 'normal' : 'unknown'">
                {{ current.id === activeId ? '优先使用' : '回退顺序' }}
              </span>
              <span class="badge support" :class="`support-${catalogMeta(current.preset)?.support || 'custom'}`">
                {{ supportLabel(current.preset) }}
              </span>
            </div>
            <div class="ai-editor-actions">
              <button
                type="button"
                class="secondary small"
                :disabled="current.id === activeId || !current.enabled"
                @click="setActive(current.id)"
              >
                设为优先
              </button>
              <label class="ai-check">
                <input v-model="current.enabled" type="checkbox" @change="onEnabledChange(current)" />
                启用
              </label>
            </div>
          </div>

          <div class="form-grid">
            <div class="full">
              <label for="ai-config-name">配置名称</label>
              <input id="ai-config-name" v-model="current.name" type="text" maxlength="48" placeholder="例如：DeepSeek 主力" />
            </div>
            <div>
              <label for="ai-config-preset">AI 提供商</label>
              <select id="ai-config-preset" v-model="current.preset" @change="onPresetChange">
                <option v-for="item in catalog" :key="item.preset" :value="item.preset">
                  {{ item.label }}（{{ item.support_label }}）
                </option>
              </select>
            </div>
            <div>
              <label for="ai-config-model">模型</label>
              <input id="ai-config-model" v-model="current.model" type="text" maxlength="120" placeholder="例如：deepseek-chat" />
            </div>
            <div class="full">
              <label for="ai-config-base">Base URL</label>
              <input id="ai-config-base" v-model="current.base_url" type="url" maxlength="500" placeholder="https://api.example.com/v1" />
              <p class="ai-field-hint">{{ catalogMeta(current.preset)?.protocol_label }} · 自动拼接 /chat/completions</p>
            </div>
            <div v-if="current.resource_id_required" class="full">
              <label for="ai-config-resource">Resource ID（lora_id）</label>
              <input id="ai-config-resource" v-model="current.resource_id" type="text" maxlength="80" placeholder="0" />
              <p class="ai-field-hint">讯飞星辰控制台的 resourceId，缺省填 0。</p>
            </div>
            <div class="full">
              <label for="ai-config-key">API Key</label>
              <div class="ai-key-row">
                <input
                  id="ai-config-key"
                  v-model="current.api_key"
                  type="password"
                  autocomplete="new-password"
                  :placeholder="keyPlaceholder(current)"
                  @input="current.clear_api_key = false"
                />
                <button
                  v-if="current.api_key_set && current.api_key_source === 'saved'"
                  type="button"
                  class="secondary small"
                  @click="clearKey(current)"
                >
                  清除
                </button>
              </div>
              <p class="ai-field-hint">{{ keyHint(current) }}</p>
              <label v-if="current.clear_api_key" class="ai-check">
                <input v-model="current.clear_api_key" type="checkbox" />
                保存时清除已存密钥
                <span class="faint">（仅当不填写新 Key 时生效）</span>
              </label>
            </div>
          </div>

          <div v-if="testResult" class="ai-test-result" :class="testResult.ok ? 'ok' : 'bad'">
            <template v-if="testResult.ok">
              <strong>连接成功</strong>
              <span>{{ testResult.preset_label || testResult.profile }} · {{ testResult.model }} · {{ testResult.latency_ms }} ms</span>
              <span class="mono">回复：{{ testResult.reply }}</span>
            </template>
            <template v-else>
              <strong>连接失败</strong>
              <span>{{ testResult.error }}</span>
              <span v-if="testResult.latency_ms" class="faint">{{ testResult.latency_ms }} ms</span>
            </template>
          </div>

          <div class="ai-editor-footer">
            <button type="button" class="secondary" :disabled="ai.testing" @click="testConnection">
              {{ ai.testing ? '正在测试连接…' : '测试连接' }}
            </button>
            <span class="faint">使用当前编辑内容测试，不写入配置。</span>
          </div>
        </section>
      </div>

      <div v-else class="ai-catalog-wrap">
        <p class="hint">
          共 {{ catalog.length }} 种接入方式，均可保存多份配置并设置优先级；标注为「原生支持」的提供商会使用专用协议适配，
          其余通过标准 OpenAI 兼容接口调用。
        </p>
        <div class="ai-catalog">
          <article v-for="item in catalog" :key="item.preset" class="ai-catalog-card">
            <div class="ai-catalog-head">
              <span class="ai-catalog-name">{{ item.label }}</span>
              <span class="badge support" :class="`support-${item.support}`">{{ item.support_label }}</span>
            </div>
            <div class="ai-catalog-vendor">{{ item.vendor }} · {{ item.protocol_label }}</div>
            <p class="ai-catalog-note">{{ item.note }}</p>
            <div class="ai-catalog-meta">
              <span class="mono">{{ item.base_url || '自定义 Base URL' }}</span>
              <span class="mono">{{ item.model || '自定义模型' }}</span>
            </div>
            <div class="ai-catalog-foot">
              <a v-if="item.docs_url" :href="item.docs_url" target="_blank" rel="noreferrer">官方文档 ↗</a>
              <span v-else class="faint">按服务文档填写</span>
              <button type="button" class="secondary small" @click="addProfile(item.preset)">添加配置</button>
            </div>
          </article>
        </div>
      </div>
    </template>

    <template #actions>
      <button type="button" class="primary" :disabled="ai.saving || ai.loading || !ai.config" @click="save">
        {{ ai.saving ? '保存中…' : '保存配置' }}
      </button>
      <button type="button" class="secondary" @click="ai.closeDialog()">取消</button>
      <span class="faint ai-actions-hint">密钥仅保存在本机 backend/data/ai_config.json，不会回显。</span>
    </template>
  </BaseModal>
</template>
