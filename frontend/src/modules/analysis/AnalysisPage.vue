<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { fetchAnalysis } from '@/shared/analysis'
import { errorText } from '@/shared/api'
import { formatNumber } from '@/shared/format'
import { relationLabels } from '@/shared/relationLabels'
import { useActiveSnapshotId } from '@/shared/snapshots'
import type { AnalysisResponse, DiffResponse } from '@/shared/types'

import EvidenceChanges from './EvidenceChanges.vue'
import { exportCsvUrl, fetchDiff } from './api'

const metricLabels: Record<string, string> = {
  edge_count: 'Typed edges',
  unique_pair_count: 'Unique pairs',
  parent_count: 'Parent models',
  hhi_scaled: 'HHI',
  top10_share: 'Top-10 share',
}

const route = useRoute()
const data = ref<AnalysisResponse | null>(null)
const diff = ref<DiffResponse | null>(null)
const snapshotId = useActiveSnapshotId()
const loading = ref(false)
const error = ref('')
let loadRequest = 0

const typeRows = computed(() => {
  if (!data.value) return []
  const total = data.value.metrics.edge_count || 1
  return data.value.type_distribution.map((item) => ({
    ...item,
    percent: Math.round((item.count / total) * 100),
  }))
})

const familyRows = computed(() => {
  if (!data.value) return []
  const total = data.value.metrics.model_count || 1
  return data.value.family_distribution.map((item) => ({ ...item, share: item.models / total }))
})

const maxFamily = computed(() => Math.max(...familyRows.value.map((row) => row.models), 1))

function pct(value: number): string {
  return `${(value * 100).toFixed(1)}%`
}

function formatMetric(name: string, value: number): string {
  return name === 'top10_share' ? pct(value) : formatNumber(value)
}

async function load() {
  const request = ++loadRequest
  const snapshot = snapshotId.value || undefined
  loading.value = true
  error.value = ''
  data.value = diff.value = null
  try {
    const [analysis, comparison] = await Promise.all([fetchAnalysis(snapshot), fetchDiff(snapshot)])
    if (request !== loadRequest) return
    data.value = analysis
    diff.value = comparison
  } catch (err) {
    if (request === loadRequest) error.value = errorText(err)
  } finally {
    if (request === loadRequest) loading.value = false
  }
}

watch(() => route.query.snapshot, () => {
  if (route.name === 'analysis') void load()
})

onMounted(load)
</script>

<template>
  <section>
    <header class="page-head">
      <div>
        <h1>Ecosystem Analysis</h1>
        <p class="lede">Concentration, model families, and evidence-supported graph changes.</p>
      </div>
      <RouterLink class="chip" :to="{ name: 'study', query: { snapshot: snapshotId } }">
        Compare China and US publisher panels →
      </RouterLink>
    </header>

    <div v-if="error" class="alert alert-error">{{ error }}</div>
    <div v-if="!data && loading" class="panel muted small">Computing metrics…</div>

    <template v-if="data">
      <div class="analysis-body">
        <aside class="analysis-summary">
          <h2 class="summary-heading">Snapshot statistics</h2>
          <dl class="mini-kv">
            <dt>Typed edges</dt>
            <dd>{{ formatNumber(data.metrics.edge_count) }}</dd>
            <dt>Parent models</dt>
            <dd>{{ formatNumber(data.metrics.parent_count) }}</dd>
            <dt>Unique parent–child pairs</dt>
            <dd>{{ formatNumber(data.metrics.unique_pair_count) }}</dd>
            <dt>Model nodes</dt>
            <dd>{{ formatNumber(data.metrics.model_count) }}</dd>
          </dl>
          <RouterLink class="rankings-link" :to="{ name: 'rankings', query: { snapshot: data.snapshot_id, sort: 'direct' } }">
            View parent rankings
          </RouterLink>
        </aside>

        <div>
          <h2>Declared graph</h2>
          <div class="grid grid-4" style="margin-bottom: 1rem">
            <div class="stat">
              <div class="stat-label">
                HHI (0–10,000)
                <span class="tip" title="Sum of squared parent shares, multiplied by 10,000.">ⓘ</span>
              </div>
              <div class="stat-value">{{ data.concentration.hhi_scaled.toFixed(1) }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">
                Top-10 share
                <span class="tip" title="Combined share of the 10 parents with the most direct descendants.">ⓘ</span>
              </div>
              <div class="stat-value">{{ pct(data.concentration.top10_share) }}</div>
            </div>
            <div class="stat">
              <div class="stat-label">
                Parents without metadata
                <span class="tip" title="Share of parent models represented only by an identifier.">ⓘ</span>
              </div>
              <div class="stat-value">{{ pct(data.data_quality.ghost_ratio) }}</div>
              <div class="faint small">
                {{ formatNumber(data.data_quality.ghost_parent_count) }} ID-only parents
              </div>
            </div>
            <div class="stat">
              <div class="stat-label">Families</div>
              <div class="stat-value">{{ formatNumber(data.metrics.family_count) }}</div>
            </div>
          </div>

          <!-- 榜单 -->
          <div class="panel analysis-table-panel">
            <h2>Model families</h2>
            <table class="rank-table">
              <thead>
                <tr>
                  <th style="width: 40px">#</th>
                  <th>Family</th>
                  <th class="num" style="width: 96px">Models</th>
                  <th class="num" style="width: 72px">Share</th>
                  <th style="width: 150px"></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, index) in familyRows" :key="row.family">
                  <td class="faint">{{ index + 1 }}</td>
                  <td :title="row.family">{{ row.family }}</td>
                  <td class="num">{{ formatNumber(row.models) }}</td>
                  <td class="num muted">{{ pct(row.share) }}</td>
                  <td>
                    <span class="bar">
                      <span :style="{ width: (row.models / maxFamily) * 100 + '%' }"></span>
                    </span>
                  </td>
                </tr>
              </tbody>
            </table>

            <p class="faint small">Share of all {{ formatNumber(data.metrics.model_count) }} model nodes.</p>
          </div>

          <!-- 关系构成 -->
          <div class="panel">
            <h2>Edge-type distribution</h2>
            <div v-for="row in typeRows" :key="row.type" class="bar-row">
              <span class="label">{{ relationLabels[row.type] }}</span>
              <span class="bar"><span :style="{ width: row.percent + '%' }"></span></span>
              <span class="num">{{ formatNumber(row.count) }}</span>
            </div>
            <p class="faint small" style="margin: 14px 0 0">
              Counts distinct typed edges. A parent–child pair can have multiple types.
            </p>
          </div>

          <!-- Declared and augmented graphs -->
          <div v-if="diff" class="panel analysis-table-panel">
            <div class="row" style="justify-content: space-between; margin-bottom: 14px">
              <h2 style="margin: 0">Declared and augmented graphs</h2>
              <div class="row">
                <a class="chip" :href="exportCsvUrl('declared', data.snapshot_id)" download>Declared CSV</a>
                <a class="chip" :href="exportCsvUrl('completed', data.snapshot_id)" download>Augmented CSV</a>
              </div>
            </div>

            <div class="diff-grid">
              <div v-for="(metric, name) in diff.metrics" :key="name" class="diff-cell">
                <div class="label">{{ metricLabels[name] ?? name }}</div>
                <div class="values">
                  {{ formatMetric(name, metric.declared) }} → {{ formatMetric(name, metric.completed) }}
                  <span :class="metric.delta ? 'delta-up' : 'delta-flat'">
                    ({{ metric.delta > 0 ? '+' : '' }}{{ formatMetric(name, metric.delta) }})
                  </span>
                </div>
              </div>
            </div>

            <p v-if="!diff.added_edges.length" class="muted small" style="margin: 0">
              No verified additions in this snapshot.
            </p>
            <table v-else class="rank-table">
              <thead>
                <tr>
                  <th>Added edge</th>
                  <th style="width: 96px">Type</th>
                  <th style="width: 80px">Status</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="edge in diff.added_edges"
                  :key="edge.relation_id"
                >
                  <td>
                    <RouterLink :to="{ name: 'lineage', query: { model: edge.child_id, snapshot: data.snapshot_id, view: 'completed' } }">
                      <code class="model-id">{{ edge.parent_id }} → {{ edge.child_id }}</code>
                    </RouterLink>
                  </td>
                  <td class="muted">{{ relationLabels[edge.relation_type] }}</td>
                  <td><span class="badge badge-ok">{{ edge.status }}</span></td>
                </tr>
              </tbody>
            </table>

            <p class="faint small" style="margin: 14px 0 0">
              The augmented graph includes declared edges and verified additions.
              {{ diff.pending_count }} candidates pending.
            </p>
          </div>

          <details class="panel">
            <summary>Methods and definitions</summary>
            <p class="muted small"><code>{{ data.snapshot_id }}</code> · Rules <code>{{ data.rule_version }}</code></p>
            <p v-if="data.scope_note" class="muted small">{{ data.scope_note }}</p>
            <table class="def-table">
              <tbody>
                <tr>
                  <td><code>HHI</code></td>
                  <td>Sum of squared parent shares × 10,000. A parent share divides its unique direct descendant count by the number of typed edges.</td>
                </tr>
                <tr>
                  <td><code>top10_share</code></td>
                  <td>Combined share of the 10 parents with the most direct descendants.</td>
                </tr>
                <tr>
                  <td><code>direct</code></td>
                  <td>Unique models one edge downstream.</td>
                </tr>
                <tr>
                  <td><code>total</code></td>
                  <td>Unique descendants reachable by directed paths.</td>
                </tr>
                <tr>
                  <td><code>ghost_ratio</code></td>
                  <td>Parent models with missing metadata divided by all parent models.</td>
                </tr>
              </tbody>
            </table>
            <p class="faint small" style="margin: 14px 0 0">
              Method references: HuggingGraph, model-family-tree, and Open Model Evolution.
            </p>
          </details>
        </div>
      </div>
      <EvidenceChanges :snapshot="data.snapshot_id" />
    </template>
  </section>
</template>

<style scoped>
.analysis-body {
  display: grid;
  grid-template-columns: 215px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

@media (max-width: 1000px) {
  .analysis-body {
    grid-template-columns: minmax(0, 1fr);
    gap: 24px;
  }
}

.analysis-summary {
  position: sticky;
  top: 78px;
  border-right: 1px solid var(--line);
  padding-right: 24px;
}

@media (max-width: 1000px) {
  .analysis-summary {
    position: static;
    border-right: none;
    border-bottom: 1px solid var(--line);
    padding: 0 0 20px;
  }
}

.tip {
  cursor: help;
  font-size: 11px;
  color: var(--faint);
  letter-spacing: 0;
  text-transform: none;
}

.mini-kv {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 6px 12px;
  margin: 0;
  font-size: 12.5px;
}

.mini-kv dt {
  color: var(--muted);
}

.mini-kv dd {
  margin: 0;
  font-variant-numeric: tabular-nums;
}

.summary-heading { margin: 0 0 .75rem; font-size: 1rem; }
.rankings-link { display: inline-block; margin-top: .85rem; }
.analysis-table-panel { min-width: 0; overflow: auto; }
.analysis-table-panel .rank-table { min-width: 560px; }
</style>
