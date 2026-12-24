<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { errorText } from '@/shared/api'
import { fetchRelation, fetchRelationVerification, verifyRelation } from '@/shared/evidence'
import { SOURCE_TYPE_LABEL, VERDICT_LABEL, type EvidenceSourceType, type VerificationResult } from '@/shared/evidenceFields'
import type { EvidenceItem } from '@/shared/types'

const props = defineProps<{ relationId: string; snapshotId: string }>()
const loading = ref(true)
const verifying = ref(false)
const online = ref(false)
const loadError = ref('')
const verifyError = ref('')
const saved = ref<EvidenceItem[]>([])
const report = ref<VerificationResult | null>(null)
const decision = computed(() => report.value?.relations.find((row) => row.relation_id === props.relationId))
const excerpts = computed(() => {
  const items = new Map(saved.value.map((item) => [item.id, item]))
  const relevant = new Set(decision.value?.evidence_ids)
  for (const item of report.value?.evidence ?? []) {
    if (item.relation_id === props.relationId || relevant.has(item.id)) items.set(item.id, item)
  }
  return [...items.values()]
})
let request: AbortController | undefined
let mounted = true

async function load() {
  request?.abort()
  const controller = new AbortController()
  request = controller
  loading.value = true
  loadError.value = ''
  try {
    const [detail, latest] = await Promise.all([
      fetchRelation(props.relationId, props.snapshotId, controller.signal),
      fetchRelationVerification(props.relationId, props.snapshotId, controller.signal),
    ])
    if (controller.signal.aborted) return
    saved.value = detail.evidence
    report.value = latest
  } catch (err) {
    if (!controller.signal.aborted) loadError.value = errorText(err)
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

async function verify() {
  verifying.value = true
  verifyError.value = ''
  try {
    const result = await verifyRelation(props.relationId, props.snapshotId, online.value)
    if (mounted) report.value = result
  } catch (err) {
    if (mounted) verifyError.value = errorText(err)
  } finally {
    if (mounted) verifying.value = false
  }
}

function sourceUrl(path: string | null) {
  return path && /^https?:\/\//i.test(path) ? path : undefined
}

onMounted(load)
onBeforeUnmount(() => {
  mounted = false
  request?.abort()
})
</script>

<template>
  <section class="panel-section edge-evidence" aria-label="Relation evidence">
    <h3>Evidence</h3>
    <p v-if="loading" class="small muted" role="status">Loading evidence…</p>
    <template v-else-if="loadError">
      <p class="small" role="alert">{{ loadError }}</p>
      <button type="button" class="ghost" @click="load">Retry</button>
    </template>
    <template v-else>
      <div v-if="decision" class="evidence-verdict">
        <strong>{{ VERDICT_LABEL[decision.verdict] }}</strong>
        <span class="small muted">{{ decision.version_aligned ? 'Version aligned' : 'Version alignment unconfirmed' }}</span>
        <p>{{ decision.reason }}</p>
      </div>
      <p v-else class="small muted">No verification run recorded for this relation.</p>

      <div v-for="item in excerpts" :key="item.id" class="evidence-excerpt">
        <strong class="small">{{ SOURCE_TYPE_LABEL[item.source_type as EvidenceSourceType] ?? item.source_type }}</strong>
        <blockquote v-if="item.quote">{{ item.quote }}</blockquote>
        <a v-if="sourceUrl(item.source_path)" :href="sourceUrl(item.source_path)" target="_blank" rel="noopener noreferrer">
          Open source ↗
        </a>
        <span v-else-if="item.source_path" class="small muted">{{ item.source_path }}</span>
        <div v-if="item.locator || item.revision" class="small muted">{{ [item.locator, item.revision].filter(Boolean).join(' · ') }}</div>
      </div>
      <p v-if="!excerpts.length" class="small muted">No source excerpts saved for this relation.</p>

      <div class="verification-actions">
        <label class="small muted"><input v-model="online" type="checkbox" :disabled="verifying" /> Check Hugging Face</label>
        <button type="button" class="ghost" :disabled="verifying" @click="verify">
          {{ verifying ? 'Checking sources…' : 'Verify relation' }}
        </button>
      </div>
      <p v-if="verifyError" class="small" role="alert">{{ verifyError }}</p>
      <RouterLink v-if="report" class="small" :to="{ name: 'evidence', query: { snapshot: snapshotId, run: report.run_id } }">
        View verification run #{{ report.run_id }}
      </RouterLink>
    </template>
  </section>
</template>

<style scoped>
.edge-evidence { overflow-wrap: anywhere; }
.verification-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem .8rem; margin: .75rem 0 .35rem; }
.verification-actions label { display: inline-flex; align-items: center; gap: .3rem; }
.evidence-verdict { display: grid; gap: .25rem; }
.evidence-verdict strong { color: var(--fg); }
.evidence-verdict p { margin: 0 0 .5rem; font-size: .85rem; }
.evidence-excerpt { padding: .65rem; margin: .6rem 0; border: 1px solid var(--line); border-radius: var(--radius); background: var(--card); }
.evidence-excerpt blockquote { color: var(--fg); white-space: pre-wrap; margin: .35rem 0; font-size: .85rem; }
</style>
