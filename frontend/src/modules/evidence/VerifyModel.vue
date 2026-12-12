<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorText } from '@/shared/api'
import ModelCombobox from '@/shared/ModelCombobox.vue'
import { modelSearchTerm } from '@/shared/models'
import { relationLabel } from '@/shared/relationLabels'
import { verifyModel, localBatch, readVerification, latestVerification } from './api'
import { VERDICT_LABEL, INSUFFICIENT_REASON_LABEL, SOURCE_STATUS_LABEL, type VerificationResult } from '@/shared/evidenceFields'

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
const labels = { declared: 'Declared', undeclared: 'No declaration', unreadable: 'Unavailable', conflict: 'Conflicting sources' }
const graphLabels: Record<string, string> = { declared: 'Declared edge', confirmed: 'Added to augmented graph',
  rejected: 'Rejected', absent: 'Excluded', unknown: 'Excluded' }
const url = (s: string | undefined | null) => s && /^https?:\/\//i.test(s) ? s : undefined
let generation = 0
watch(
  [() => props.snapshot, () => route.query.model, () => route.query.parent, () => route.query.run,
    () => route.query.snapshot],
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
      if (ticket === generation) message.value = `Checked ${summary.scanned_models} models and found ${summary.created_candidates} new candidates.`
    } else {
      const report = await verifyModel(modelSearchTerm(model.value), modelSearchTerm(parent.value), props.snapshot, online.value)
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
    <ModelCombobox v-model="model" class="verify-model-field" label="Model ID"
      :snapshot-id="snapshot" placeholder="organization/model" required popup />
    <ModelCombobox v-model="parent" class="verify-model-field" label="Parent model ID (optional)"
      :snapshot-id="snapshot" placeholder="All declared parents" popup />
    <label class="online"><input v-model="online" type="checkbox" /> Query Hugging Face if local sources are incomplete</label>
    <button :disabled="busy || !snapshot">{{ busy ? 'Checking sources…' : 'Verify' }}</button>
  </form>
  <details class="batch"><summary>Local batch verification</summary>
    <form @submit.prevent="execute(true)" class="row">
      <label>Model limit <input type="number" v-model.number="batchLimit" min="1" max="1000" required /></label>
      <button class="ghost" :disabled="busy || !snapshot">Run batch</button>
    </form>
  </details>
  <p role="status" v-if="message">{{ message }}</p><p role="alert" v-if="error">{{ error }}</p>
  <article v-if="result" class="panel report">
    <header><h2>{{ result.model_id }}</h2>
      <RouterLink :to="{ name: 'analysis', query: { snapshot } }">View graph changes</RouterLink>
    </header>
    <small>Verification run #{{ result.run_id }} · {{ result.snapshot_id }}</small>
    <details v-if="result.parent_fields.length"><summary>Snapshot parent fields</summary>
      <div v-for="group in result.parent_fields" :key="group.revision">
        <code>{{ group.revision }}</code><pre>{{ JSON.stringify(group.fields, null, 2) }}</pre>
      </div>
    </details>
    <p v-if="result.insufficient_reason">Insufficient evidence · {{ INSUFFICIENT_REASON_LABEL[result.insufficient_reason] }}</p>
    <div v-for="d in result.relations" :key="d.relation_id" class="finding">
      <b>{{ VERDICT_LABEL[d.verdict] }}</b> · {{ relationLabel(d.relation_type) }} · <code>{{ d.parent_id }}</code>
      <div>{{ d.reason }} · {{ d.version_aligned ? 'Version aligned' : 'Version mismatch' }} · {{ graphLabels[d.graph_status] }}</div>
      <span v-if="d.insufficient_reason">{{ INSUFFICIENT_REASON_LABEL[d.insufficient_reason] }} · </span>
      <button class="ghost" v-for="id in d.evidence_ids" :key="id" @click="focusEvidence(id)">{{ id }}</button>
    </div>
    <RouterLink :to="{ name: 'lineage', query: { model: result.model_id, snapshot, view: 'completed' } }">View augmented graph</RouterLink>
    <h3>Source excerpts</h3>
    <div v-for="item in result.evidence" :key="item.id" :id="item.id" class="quote">
      <blockquote>{{ item.quote }}</blockquote><small>{{ item.id }} · {{ item.locator }} · {{ item.revision || 'Revision unknown' }} · {{ item.version_aligned ? 'Snapshot-aligned' : 'Revision mismatch' }}</small>
      <a v-if="url(item.source_path)" :href="url(item.source_path)" target="_blank" rel="noopener">Open source ↗</a>
      <code v-else>{{ item.source_path }}</code>
    </div>
    <h3>License declarations</h3>
    <div v-for="repo in result.licenses" :key="repo.model_id" class="finding">
      <strong>{{ repo.model_id }}</strong> · {{ labels[repo.status] }}
      <div v-for="(row, i) in repo.declarations" :key="i">
        {{ [row.license, row.license_name, row.license_link].filter(Boolean).join(' · ') }}
        <small>{{ row.revision || 'Revision unknown' }} ·
          <a v-if="url(row.source_path)" :href="url(row.source_path)" target="_blank" rel="noopener">Source ↗</a>
          <code v-else>{{ row.source_path }}</code>
        </small>
      </div>
    </div>
    <details :open="!!result.failures.length"><summary>Source coverage · {{ result.failures.length }} unavailable</summary>
      <ul><li v-for="path in result.checked" :key="path">{{ path }}</li></ul>
      <p v-for="f in result.failures" :key="f.model_id + f.path">{{ f.model_id }} · {{ f.path }} · {{ SOURCE_STATUS_LABEL[f.reason] }} {{ f.detail }}</p>
    </details>
  </article>
</template>
<style scoped>
.verify-form,.report header { display:flex; flex-wrap:wrap; align-items:end; gap:1rem; }
.verify-model-field { flex:1 1 240px; }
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
