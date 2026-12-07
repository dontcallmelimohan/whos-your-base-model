<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorText } from '@/shared/api'
import { verifyModel, localBatch, readVerification, latestVerification } from './api'
import { VERDICT_LABEL, INSUFFICIENT_REASON_LABEL, SOURCE_STATUS_LABEL, type VerificationResult } from './fields'

const props = defineProps<{ snapshot: string }>()
const emit = defineEmits<{ refresh: [] }>()
const route = useRoute()
const model = ref('')
const parent = ref('')
const online = ref(true)
const busy = ref(false)
const message = ref('')
const error = ref('')
const result = ref<VerificationResult | null>(null)
const batchLimit = ref(50)
const labels = { declared: '已声明', undeclared: '未声明', unreadable: '未能读取', conflict: '来源不一致' }
const graphLabels: Record<string, string> = { declared: '基线声明', confirmed: '已进入补全图',
  rejected: '已驳回', absent: '未入图', unknown: '未入图' }
const url = (s: string | undefined | null) => s && /^https?:\/\//i.test(s) ? s : undefined
let generation = 0
watch(
  [() => props.snapshot, () => route.query.model, () => route.query.parent, () => route.query.run,
    () => route.query.snapshot ?? route.query.snapshot_id],
  async ([sid, modelId, parentId, runId, requestedSnapshot]) => {
    if (route.name !== 'evidence') return
    const ticket = ++generation
    result.value = null
    error.value = message.value = ''
    busy.value = false
    if (typeof modelId === 'string' || typeof runId === 'string') {
      if (typeof modelId === 'string') model.value = modelId
      parent.value = typeof parentId === 'string' ? parentId : ''
    }
    if (sid.startsWith('modelbiome-') && !model.value) model.value = 'stabilityai/stable-video-diffusion-img2vid-xt'
    if (!sid || (requestedSnapshot && requestedSnapshot !== sid)) return
    try {
      const saved = typeof runId === 'string' ? await readVerification(runId)
        : typeof modelId === 'string' && modelId ? await latestVerification(sid, modelId, parent.value) : null
      if (ticket === generation && saved?.snapshot_id === sid) {
        result.value = saved
        model.value = saved.model_id
        if (typeof runId === 'string') parent.value = saved.parent_id || ''
      }
    } catch (e) { if (ticket === generation) error.value = errorText(e) }
  },
  { immediate: true },
)

async function execute(batch = false) {
  const ticket = ++generation
  busy.value = true
  result.value = null
  message.value = error.value = ''
  try {
    if (batch) {
      const summary = await localBatch(props.snapshot, batchLimit.value)
      if (ticket === generation) message.value = `已检查 ${summary.scanned_models} 个模型，新增 ${summary.created_candidates} 条候选关系。`
    } else {
      const report = await verifyModel(model.value.trim(), parent.value.trim(), props.snapshot, online.value)
      if (ticket === generation) result.value = report
    }
    if (ticket === generation) emit('refresh')
  } catch (e) { if (ticket === generation) error.value = errorText(e) }
  finally { if (ticket === generation) busy.value = false }
}
function focusEvidence(id: string) { document.getElementById(id)?.scrollIntoView({ block: 'center' }) }
</script>

<template>
  <form class="panel verify-form" @submit.prevent="execute()">
    <label>当前模型<input v-model="model" required placeholder="组织名/模型名" /></label>
    <label>指定上游（选填）<input v-model="parent" placeholder="留空检查所有直接上游" /></label>
    <label class="online"><input v-model="online" type="checkbox" /> 缺少材料时补查 Hugging Face</label>
    <button :disabled="busy || !snapshot">{{ busy ? '正在检索…' : '运行核验' }}</button>
  </form>
  <details class="batch"><summary>本地批处理</summary>
    <form @submit.prevent="execute(true)" class="row">
      <label>最多检查 <input type="number" v-model.number="batchLimit" min="1" max="1000" required /> 个模型</label>
      <button class="ghost" :disabled="busy || !snapshot">运行批处理</button>
    </form>
  </details>
  <p role="status" v-if="message">{{ message }}</p><p role="alert" v-if="error">{{ error }}</p>
  <article v-if="result" class="panel report">
    <header><h2>{{ result.model_id }}</h2>
      <RouterLink :to="{ path: '/analysis', query: { snapshot } }">查看同快照差分 →</RouterLink>
    </header>
    <small>核验记录 #{{ result.run_id }} · {{ result.snapshot_id }}</small>
    <details v-if="result.parent_fields.length"><summary>快照中的原始上游字段</summary>
      <div v-for="group in result.parent_fields" :key="group.revision">
        <code>{{ group.revision }}</code><pre>{{ JSON.stringify(group.fields, null, 2) }}</pre>
      </div>
    </details>
    <p v-if="result.insufficient_reason">证据不足 · {{ INSUFFICIENT_REASON_LABEL[result.insufficient_reason] }}</p>
    <div v-for="d in result.relations" :key="d.relation_id" class="finding">
      <b>{{ VERDICT_LABEL[d.verdict] }}</b> · {{ d.relation_type }} · <code>{{ d.parent_id }}</code>
      <div>{{ d.reason }} · {{ d.version_aligned ? '版本已对齐' : '版本未对齐' }} · {{ graphLabels[d.graph_status] }}</div>
      <span v-if="d.insufficient_reason">{{ INSUFFICIENT_REASON_LABEL[d.insufficient_reason] }} · </span>
      <button class="ghost" v-for="id in d.evidence_ids" :key="id" @click="focusEvidence(id)">{{ id }}</button>
    </div>
    <RouterLink :to="{ path: '/lineage', query: { model: result.model_id, snapshot, view: 'completed' } }">查看补全谱系 →</RouterLink>
    <h3>证据原文</h3>
    <div v-for="item in result.evidence" :key="item.id" :id="item.id" class="quote">
      <blockquote>{{ item.quote }}</blockquote><small>{{ item.id }} · {{ item.locator }} · {{ item.revision || '版本未知' }} · {{ item.version_aligned ? '同快照证据' : '未对齐版本' }}</small>
      <a v-if="url(item.source_path)" :href="url(item.source_path)" target="_blank" rel="noopener">查看来源文件 ↗</a>
      <code v-else>{{ item.source_path }}</code>
    </div>
    <h3>许可证声明</h3>
    <div v-for="repo in result.licenses" :key="repo.model_id" class="finding">
      <strong>{{ repo.model_id }}</strong> · {{ labels[repo.status] }}
      <div v-for="(row, i) in repo.declarations" :key="i">
        {{ [row.license, row.license_name, row.license_link].filter(Boolean).join(' · ') }}
        <small>{{ row.revision || '版本未知' }} ·
          <a v-if="url(row.source_path)" :href="url(row.source_path)" target="_blank" rel="noopener">来源文件 ↗</a>
          <code v-else>{{ row.source_path }}</code>
        </small>
      </div>
    </div>
    <details :open="!!result.failures.length"><summary>检索范围 · {{ result.failures.length }} 项未能读取</summary>
      <ul><li v-for="path in result.checked" :key="path">{{ path }}</li></ul>
      <p v-for="f in result.failures" :key="f.model_id + f.path">{{ f.model_id }} · {{ f.path }} · {{ SOURCE_STATUS_LABEL[f.reason] }} {{ f.detail }}</p>
    </details>
  </article>
</template>
<style scoped>
.verify-form,.report header { display:flex; flex-wrap:wrap; align-items:end; gap:1rem; }
.verify-form label:not(.online) { flex:1 1 240px; display:grid; gap:.3rem; }
.online { display:flex; align-items:center; gap:.4rem; }
.online input { width:auto; }
.batch,.report { margin:1rem 0; }
.batch input { width:6em; }
summary { cursor:pointer; }
.report { overflow-wrap:anywhere; }
.report header { justify-content:space-between; align-items:center; }
.report h2 { margin:0; }
.report small,.quote a { display:block; color:var(--muted); }
.finding { padding:.7rem 0; border-bottom:1px solid var(--line); }
.report details { margin:.8rem 0; }
</style>
