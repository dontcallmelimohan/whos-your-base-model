<script setup lang="ts">
/**
 * 任务 4：自动核验与谱系补全（候选、证据、结论展示）。
 *
 * 流程：跑抽取 → 候选列表 → 点开一条看原文 → 确认 / 驳回 / Mark unresolved → 记录追加。
 * 规则输出只是「候选」，不是结论；只有 confirmed 才会进入补全图。
 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorText } from '@/shared/api'
import { fetchRelation } from '@/shared/evidence'
import { relationLabel } from '@/shared/relationLabels'
import { fetchSnapshots, useActiveSnapshotId } from '@/shared/snapshots'
import type { CandidateItem, RelationDetail, ReviewDecision, Snapshot } from '@/shared/types'

import VerifyModel from './VerifyModel.vue'
import { fetchCandidates, fetchSummary, postReview, runExtraction } from './api'

const router = useRouter()
const route = useRoute()
const snapshots = ref<Snapshot[]>([])
const linkedRelationId = computed(() => typeof route.query.relation_id === 'string' ? route.query.relation_id : undefined)
const snapshotId = useActiveSnapshotId()
const status = ref<string>('pending')
const items = ref<CandidateItem[]>([])
const summary = ref<Record<string, number> | null>(null)
const detail = ref<RelationDetail | null>(null)
const note = ref('')

const loading = ref(false)
const running = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')

const statusTabs = [
  { key: 'pending', label: 'Pending' },
  { key: 'confirmed', label: 'Confirmed' },
  { key: 'rejected', label: 'Rejected' },
  { key: 'unknown', label: 'Unresolved' },
  { key: '', label: 'All' },
]

function statusLabel(value: string): string {
  return statusTabs.find(({ key }) => key === value)?.label ?? value
}

const activeCandidate = computed(() => detail.value?.relation ?? null)
let listRequest = 0
let detailRequest = 0

async function load(relationId?: string) {
  const request = ++listRequest
  loading.value = true
  error.value = ''
  try {
    const [list, counts] = await Promise.all([
      fetchCandidates({ status: status.value || undefined, page_size: 50, snapshot_id: snapshotId.value }),
      fetchSummary(snapshotId.value),
    ])
    if (request !== listRequest) return
    items.value = list.items
    summary.value = counts as unknown as Record<string, number>
    if (relationId) await select(relationId)
    else if (!items.value.length) detail.value = null
    else if (!detail.value || !items.value.some((i) => i.relation_id === detail.value!.relation.relation_id)) {
      await select(items.value[0].relation_id)
    }
  } catch (err) {
    if (request === listRequest) error.value = errorText(err)
  } finally {
    if (request === listRequest) loading.value = false
  }
}

async function select(relationId: string) {
  const request = ++detailRequest
  try {
    const result = await fetchRelation(relationId, snapshotId.value)
    if (request !== detailRequest) return
    detail.value = result
    note.value = ''
  } catch (err) {
    if (request === detailRequest) error.value = errorText(err)
  }
}

async function extract() {
  running.value = true
  error.value = ''
  notice.value = ''
  try {
    const result = await runExtraction(snapshotId.value)
    notice.value = `Scanned ${result.scanned_models} model cards. Added ${result.created_candidates} candidates and ${result.created_evidence} evidence records.`
    status.value = 'pending'
    await load()
  } catch (err) {
    error.value = errorText(err)
  } finally {
    running.value = false
  }
}

async function decide(decision: ReviewDecision) {
  if (!activeCandidate.value) return
  saving.value = true
  error.value = ''
  try {
    detail.value = await postReview(activeCandidate.value.relation_id, decision, note.value)
    notice.value = `Review recorded: ${statusLabel(decision)}`
    summary.value = (await fetchSummary(snapshotId.value)) as unknown as Record<string, number>
    if (status.value === 'pending') {
      items.value = items.value.filter((i) => i.relation_id !== activeCandidate.value!.relation_id)
      if (items.value.length) await select(items.value[0].relation_id)
      else detail.value = null
    }
  } catch (err) {
    error.value = errorText(err)
  } finally {
    saving.value = false
  }
}

function openInLineage(modelId: string) {
  router.push({ name: 'lineage', query: { model: modelId, view: 'completed', snapshot: snapshotId.value } })
}

function statusBadge(value: string): string {
  return { pending: 'badge-warn', confirmed: 'badge-ok', rejected: 'badge-danger' }[value] ?? ''
}

watch(
  [linkedRelationId, snapshotId],
  async ([relationId, snapshot], _, onCleanup) => {
    if (route.name !== 'evidence') return
    let active = true
    onCleanup(() => { active = false })
    listRequest++
    detailRequest++
    detail.value = null
    items.value = []
    summary.value = null
    snapshots.value = []
    if (!snapshot) return
    try {
      const list = await fetchSnapshots()
      if (!active) return
      snapshots.value = list.items
    } catch {
      if (!active) return
    }
    status.value = relationId ? '' : 'pending'
    await load(relationId)
  },
  { immediate: true },
)
</script>

<template>
  <section>
    <div class="page-head">
      <div>
        <h1>Evidence Tools</h1>
        <p class="lede">
          Verify direct parent claims against versioned evidence.
        </p>
      </div>
      <div class="row">
        <button v-if="snapshots.find(s => s.id === snapshotId)?.source === 'fixtures/seed.json'" :disabled="running" @click="extract">
          {{ running ? 'Extracting…' : 'Extract candidates' }}
        </button>
      </div>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="notice" class="alert alert-info">{{ notice }}</div>

    <VerifyModel :snapshot="snapshotId" @refresh="load" />
    <details :open="!!linkedRelationId"><summary>Candidate relations and manual review</summary>

    <div class="tabs" role="group" aria-label="Filter candidate relations">
      <button
        v-for="tab in statusTabs"
        :key="tab.key"
        :class="{ active: status === tab.key }"
        :aria-pressed="status === tab.key"
        @click="((status = tab.key), load())"
      >
        {{ tab.label }}<template v-if="summary"> ({{ summary[tab.key || 'total'] ?? 0 }})</template>
      </button>
    </div>

    <div v-if="!loading && !items.length && !detail" class="panel muted small">
      No candidates with this status.
    </div>

    <div class="evidence-body">
      <!-- 候选列表 -->
      <div class="panel" style="padding: 0; min-width: 0; overflow-x: auto">
        <table class="data-table">
          <thead>
            <tr>
              <th>Candidate relation</th>
              <th style="width: 92px">Type</th>
              <th style="width: 78px">Status</th>
              <th class="num" style="width: 60px">Evidence</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in items"
              :key="row.relation_id"
              class="row-click"
              :class="{ selected: row.relation_id === activeCandidate?.relation_id }"
              @click="select(row.relation_id)"
            >
              <td>
                <div class="rel-pair">
                  <code>{{ row.parent_id }}</code>
                  <span class="faint">→</span>
                  <code>{{ row.child_id }}</code>
                </div>
              </td>
              <td class="muted">{{ relationLabel(row.relation_type) }}</td>
              <td><span class="badge" :class="statusBadge(row.status)">{{ statusLabel(row.status) }}</span></td>
              <td class="num muted">{{ row.evidence_count }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 证据与核验 -->
      <div class="panel">
        <template v-if="detail">
          <div class="evidence-head">
            <code>{{ detail.relation.parent_id }}</code>
            <span class="faint">→</span>
            <code>{{ detail.relation.child_id }}</code>
            <span class="badge badge-accent">{{ relationLabel(detail.relation.relation_type) }}</span>
          </div>

          <p class="faint small" style="margin: 6px 0 14px">
            Source field: <code>{{ detail.relation.source_field ?? '—' }}</code>
            · Status: <span class="badge" :class="statusBadge(detail.relation.status)">{{ statusLabel(detail.relation.status) }}</span>
          </p>

          <h3 class="section-label">Evidence</h3>
          <p v-if="!detail.evidence.length" class="muted small">No source excerpts for this relation.</p>
          <div v-for="item in detail.evidence" :key="item.id" class="quote">
            <blockquote>{{ item.quote }}</blockquote>
            <div class="quote-meta">
              <code>{{ item.source_path }} · {{ item.locator }}</code>
              <span class="badge">{{ item.source_type }}</span>
              <span class="faint small">{{ item.revision ?? 'Snapshot only' }}</span>
            </div>
          </div>

          <template v-if="detail.relation.origin === 'candidate'">
            <h3 class="section-label" style="margin-top: 22px">Manual review</h3>
            <textarea v-model="note" rows="3" placeholder="Review note"></textarea>
          </template>
          <div class="row" style="margin-top: 10px">
            <template v-if="detail.relation.origin === 'candidate'">
              <button :disabled="saving" @click="decide('confirmed')">Confirm</button>
              <button class="ghost" :disabled="saving" @click="decide('unknown')">Mark unresolved</button>
              <button class="ghost danger" :disabled="saving" @click="decide('rejected')">Reject</button>
            </template>
            <button class="ghost" @click="openInLineage(detail.relation.child_id)">View augmented graph</button>
          </div>

          <h3 class="section-label" style="margin-top: 22px">
            Review history · {{ detail.reviews.length }}
          </h3>
          <p v-if="!detail.reviews.length" class="muted small" style="margin: 0">No reviews recorded.</p>
          <ul v-else class="review-list">
            <li v-for="review in detail.reviews" :key="review.id">
              <span class="badge" :class="statusBadge(review.decision)">{{ statusLabel(review.decision) }}</span>
              <span class="muted small">{{ review.created_at }}</span>
              <span v-if="review.note" class="small">{{ review.note }}</span>
            </li>
          </ul>
        </template>
        <p v-else class="muted small" style="margin: 0">Select a candidate to inspect its evidence.</p>
      </div>
    </div>
    </details>
  </section>
</template>
