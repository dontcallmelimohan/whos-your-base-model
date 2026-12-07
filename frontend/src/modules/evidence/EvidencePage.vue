<script setup lang="ts">
/**
 * 任务 4：自动核验与谱系补全（候选、证据、结论展示）。
 *
 * 流程：跑抽取 → 候选列表 → 点开一条看原文 → 确认 / 驳回 / 保留未知 → 记录追加。
 * 规则输出只是「候选」，不是结论；只有 confirmed 才会进入补全图。
 */
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorText } from '@/shared/api'
import type { CandidateItem, RelationDetail, ReviewDecision, Snapshot } from '@/shared/types'

import VerifyModel from './VerifyModel.vue'
import { fetchCandidates, fetchRelation, fetchSnapshots, fetchSummary, postReview, runExtraction } from './api'

const router = useRouter()
const route = useRoute()
const snapshots = ref<Snapshot[]>([])
const linkedRelationId = computed(() => typeof route.query.relation_id === 'string' ? route.query.relation_id : undefined)
const linkedSnapshot = computed(() => route.query.snapshot ?? route.query.snapshot_id)

const snapshotId = ref('')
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
  { key: 'pending', label: '待核验' },
  { key: 'confirmed', label: '已确认' },
  { key: 'rejected', label: '已驳回' },
  { key: 'unknown', label: '未知' },
  { key: '', label: '全部' },
]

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
    const result = await fetchRelation(relationId)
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
    notice.value = `抽取完成：扫描 ${result.scanned_models} 个模型卡，新增候选 ${result.created_candidates} 条、证据 ${result.created_evidence} 条`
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
    notice.value = `已保存：${decision}`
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

async function pickSnapshot(requested?: string): Promise<string> {
  try {
    if (!snapshots.value.length) snapshots.value = (await fetchSnapshots()).items
    if (requested) return requested
    const demo = snapshots.value.find(s => s.id.startsWith('modelbiome-') && s.id.endsWith('-cases'))
    if (demo) return demo.id
    for (const item of snapshots.value) {
      const summary = await fetchSummary(item.id)
      if (summary.total > 0) return item.id
    }
  } catch {
    return requested || snapshots.value[0]?.id || ''
  }
  return snapshots.value[0]?.id ?? ''
}

function changeSnapshot(event: Event) {
  const snapshot = (event.target as HTMLSelectElement).value
  router.replace({ name: 'evidence', query: { snapshot } })
}

watch(
  [linkedRelationId, linkedSnapshot],
  async ([relationId, requestedSnapshot], _, onCleanup) => {
    if (route.name !== 'evidence') return
    let active = true
    onCleanup(() => { active = false })
    listRequest++
    detailRequest++
    detail.value = null
    const resolvedSnapshot = await pickSnapshot(typeof requestedSnapshot === 'string' ? requestedSnapshot : undefined)
    if (!active) return
    snapshotId.value = resolvedSnapshot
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
        <h1>依赖核验</h1>
        <p class="lede">
          核查直接上游，查看原文、来源版本与各仓库的许可证声明。
        </p>
      </div>
      <div class="row">
        <label>数据快照 <select :value="snapshotId" @change="changeSnapshot"><option v-for="s in snapshots" :key="s.id" :value="s.id">{{ s.id }}</option></select></label>
        <button v-if="snapshots.find(s => s.id === snapshotId)?.source === 'fixtures/seed.json'" :disabled="running" @click="extract">
          {{ running ? '抽取中…' : '运行抽取' }}
        </button>
      </div>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="notice" class="alert alert-info">{{ notice }}</div>

    <VerifyModel :snapshot="snapshotId" @refresh="load" />
    <details :open="!!linkedRelationId"><summary>候选记录与人工复核</summary>
    <!-- 状态统计 -->
    <div v-if="summary" class="chips">
      <span class="badge badge-warn">待核验 {{ summary.pending ?? 0 }}</span>
      <span class="badge badge-ok">已确认 {{ summary.confirmed ?? 0 }}</span>
      <span class="badge badge-danger">已驳回 {{ summary.rejected ?? 0 }}</span>
      <span class="badge">未知 {{ summary.unknown ?? 0 }}</span>
      <span class="chips-hint muted small">共 {{ summary.total ?? 0 }} 条候选</span>
    </div>

    <div class="tabs">
      <button
        v-for="tab in statusTabs"
        :key="tab.key"
        :class="{ active: status === tab.key }"
        @click="((status = tab.key), load())"
      >
        {{ tab.label }}
      </button>
    </div>

    <div v-if="!loading && !items.length && !detail" class="panel muted small">
      当前状态下没有候选关系。
    </div>

    <div class="evidence-body">
      <!-- 候选列表 -->
      <div class="panel" style="padding: 0">
        <table class="data-table">
          <thead>
            <tr>
              <th>候选关系</th>
              <th style="width: 92px">类型</th>
              <th style="width: 78px">状态</th>
              <th class="num" style="width: 60px">证据</th>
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
              <td class="muted">{{ row.relation_type }}</td>
              <td><span class="badge" :class="statusBadge(row.status)">{{ row.status }}</span></td>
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
            <span class="badge badge-accent">{{ detail.relation.relation_type }}</span>
          </div>

          <p class="faint small" style="margin: 6px 0 14px">
            来源字段：<code>{{ detail.relation.source_field ?? '—' }}</code>
            · 当前状态：<span class="badge" :class="statusBadge(detail.relation.status)">{{ detail.relation.status }}</span>
          </p>

          <h3 class="section-label">证据</h3>
          <p v-if="!detail.evidence.length" class="muted small">这条关系暂未收录原文证据。</p>
          <div v-for="item in detail.evidence" :key="item.id" class="quote">
            <blockquote>{{ item.quote }}</blockquote>
            <div class="quote-meta">
              <code>{{ item.source_path }} · {{ item.locator }}</code>
              <span class="badge">{{ item.source_type }}</span>
              <span class="faint small">{{ item.revision ?? '仅有数据快照' }}</span>
            </div>
          </div>

          <template v-if="detail.relation.origin === 'candidate'">
            <h3 class="section-label" style="margin-top: 22px">核验</h3>
            <textarea v-model="note" rows="3" placeholder="备注（会写进核验记录）"></textarea>
          </template>
          <div class="row" style="margin-top: 10px">
            <template v-if="detail.relation.origin === 'candidate'">
              <button :disabled="saving" @click="decide('confirmed')">确认</button>
              <button class="ghost" :disabled="saving" @click="decide('unknown')">保留未知</button>
              <button class="ghost danger" :disabled="saving" @click="decide('rejected')">驳回</button>
            </template>
            <button class="ghost" @click="openInLineage(detail.relation.child_id)">在补全图中查看</button>
          </div>

          <h3 class="section-label" style="margin-top: 22px">
            核验记录 · {{ detail.reviews.length }}
          </h3>
          <p v-if="!detail.reviews.length" class="muted small" style="margin: 0">还没有核验记录。</p>
          <ul v-else class="review-list">
            <li v-for="review in detail.reviews" :key="review.id">
              <span class="badge" :class="statusBadge(review.decision)">{{ review.decision }}</span>
              <span class="muted small">{{ review.created_at }}</span>
              <span v-if="review.note" class="small">{{ review.note }}</span>
            </li>
          </ul>
        </template>
        <p v-else class="muted small" style="margin: 0">在左边选一条候选查看证据。</p>
      </div>
    </div>
    </details>
  </section>
</template>
