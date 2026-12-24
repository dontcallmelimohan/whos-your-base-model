<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorText } from '@/shared/api'
import { formatNumber } from '@/shared/format'
import { relationLabels } from '@/shared/relationLabels'
import { fetchSnapshots, useActiveSnapshotId } from '@/shared/snapshots'
import type { DatasetUsage, Snapshot, SnapshotStats } from '@/shared/types'

import { fetchDatasets, fetchStats, postImport, syncHubStats } from './api'

const emit = defineEmits<{ 'data-updated': [] }>()
const route = useRoute()
const router = useRouter()
const current = ref<Snapshot>()
const snapshots = ref<Snapshot[]>([])
const snapshotId = useActiveSnapshotId()
const stats = ref<SnapshotStats | null>(null)
const datasets = ref<DatasetUsage[]>([])

const loading = ref(false)
const detailLoading = ref(false)
const importing = ref(false)
const error = ref('')
const notice = ref('')

const source = ref('hubstats-online')
const hubStatsScopes = [
  { label: 'Compact', limit: 5000 },
  { label: 'Standard', limit: 20000 },
  { label: 'Extended', limit: 50000 },
  { label: 'Large · 500,000', limit: 500000 },
  { label: 'Top 1,000,000', limit: 1000000 },
  { label: 'Full dataset', limit: 0 },
]
const modelTreeScopes = [
  { label: 'Compact', limit: 500 },
  { label: 'Extended', limit: 1500 },
  { label: 'Full sample', limit: 3000 },
]
const hubStatsLimit = ref(20000)
const modelTreeLimit = ref(3000)
const modelTree = computed(() => source.value === 'modeltree')
const scopes = computed(() => modelTree.value ? modelTreeScopes : hubStatsScopes)
const modelLimit = computed({
  get: () => (modelTree.value ? modelTreeLimit : hubStatsLimit).value,
  set: (value: number) => { (modelTree.value ? modelTreeLimit : hubStatsLimit).value = value },
})
let detailRequest = 0

const revision = computed(() => current.value?.source.match(/^hubstats:([0-9a-f]{40})$/)?.[1])
const weekly = computed(() => current.value?.input_hash === '0cda1d6f5ca95361cd79caf6fd539d37eb838a22fe1ee076b74dfd349284de77')
const otherSources: Record<string, string> = {
  hubstats: 'Local Parquet', modeltree: 'Model Family Tree', fixtures: 'Demo dataset',
}
const sourceLabel = computed(() => {
  const value = current.value?.source ?? ''
  if (weekly.value) return 'Hugging Face · weekly archive · 2026-11-11'
  if (value.startsWith('modelbiome:')) return 'Model Biome · model cards'
  if (revision.value) return 'Hugging Face · hub-stats'
  if (value.startsWith('hubstats:')) return 'hub-stats · Local file'
  if (value.startsWith('modeltree')) return otherSources.modeltree
  if (value.startsWith('fixtures')) return otherSources.fixtures
  return value
})
const kpis = computed(() => stats.value ? [
  { label: 'Model nodes', value: stats.value.model_count },
  { label: 'Declared edges', value: stats.value.relation_count },
  { label: 'ID-only nodes', value: stats.value.ghost_count },
  { label: 'Dataset links', value: stats.value.dataset_link_count },
] : [])
const typeRows = computed(() => {
  if (!stats.value) return []
  const total = stats.value.type_distribution.reduce((sum, item) => sum + item.count, 0) || 1
  return stats.value.type_distribution.map((item) => ({
    ...item,
    percent: (item.count / total) * 100,
  }))
})

function datasetUrl(id: string): string | undefined {
  if (!/^[\w.-]+(?:\/[\w.-]+)?$/.test(id)) return undefined
  return 'https://huggingface.co/datasets/' + id.split('/').map(encodeURIComponent).join('/')
}

function selectSnapshot(snapshot: string) {
  return router.replace({ name: 'data', query: { snapshot } })
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    const list = await fetchSnapshots()
    snapshots.value = list.items
    current.value = list.items.find(item => item.id === snapshotId.value) ?? list.items[0]
    const active = current.value?.id
    if (route.name === 'data' && active && active !== snapshotId.value) await selectSnapshot(active)
    await loadSnapshotDetail(active)
  } catch (err) {
    error.value = errorText(err)
  } finally {
    loading.value = false
  }
}

async function loadSnapshotDetail(active?: string) {
  const request = ++detailRequest
  stats.value = null
  datasets.value = []
  detailLoading.value = Boolean(active)
  if (!active) return
  try {
    const [nextStats, nextDatasets] = await Promise.all([
      fetchStats(active), fetchDatasets(active, 10),
    ])
    if (request === detailRequest) {
      stats.value = nextStats
      datasets.value = nextDatasets.items
    }
  } catch (err) {
    if (request === detailRequest) throw err
  } finally {
    if (request === detailRequest) detailLoading.value = false
  }
}

async function runImport() {
  importing.value = true
  error.value = ''
  notice.value = ''
  try {
    const online = source.value === 'hubstats-online'
    const result = online
      ? await syncHubStats(modelLimit.value)
      : await postImport(source.value, source.value === 'fixtures' ? null : modelLimit.value)
    notice.value = 'updated' in result && result.updated === false
      ? 'The latest snapshot is already available locally.'
      : `Imported ${formatNumber(result.model_count)} models and ${formatNumber(result.relation_count)} declared edges.`
    if (route.name === 'data') await selectSnapshot(result.snapshot_id)
    emit('data-updated')
    await loadAll()
  } catch (err) {
    error.value = errorText(err)
  } finally {
    importing.value = false
  }
}

watch(() => route.query.snapshot, () => {
  if (route.name === 'data' && !importing.value && !loading.value) void loadAll()
})

onMounted(loadAll)
</script>

<template>
  <section class="data-workspace">
    <header class="workspace-heading">
      <div>
        <h1>Data and Provenance</h1>
        <p>Inspect source revisions, import scope, and snapshot coverage.</p>
      </div>
      <div class="row">
        <RouterLink class="chip" :to="{ name: 'evidence', query: { snapshot: snapshotId } }">Evidence tools</RouterLink>
        <button class="ghost refresh-button" :disabled="loading || importing" @click="loadAll">
          {{ loading ? 'Refreshing…' : 'Refresh' }}
        </button>
      </div>
    </header>

    <p v-if="error" class="alert alert-error" role="alert">{{ error }}</p>
    <p v-if="notice" class="alert alert-info" role="status">{{ notice }}</p>

    <div class="overview-grid">
      <section class="surface snapshot" aria-labelledby="snapshot-heading">
        <header class="section-heading">
          <h2 id="snapshot-heading">Current snapshot</h2>
        </header>

        <template v-if="current">
          <select aria-label="Browse snapshot" style="width:100%; margin-bottom:12px"
            :value="current.id" :disabled="loading || importing || snapshots.length < 2"
            @change="selectSnapshot(($event.target as HTMLSelectElement).value)">
            <option v-for="item in snapshots" :key="item.id" :value="item.id">{{ item.id }}</option>
          </select>
          <div class="snapshot-summary">
            <div>
              <time :datetime="current.snapshot_date">{{ current.snapshot_date }}</time>
              <p class="snapshot-source">{{ sourceLabel }}</p>
            </div>
          </div>

          <dl v-if="kpis.length" class="snapshot-kpis" aria-label="Snapshot coverage">
            <div v-for="kpi in kpis" :key="kpi.label"><dt>{{ kpi.label }}</dt><dd>{{ formatNumber(kpi.value) }}</dd></div>
          </dl>
          <p v-else-if="detailLoading" class="kpi-placeholder" role="status">Loading snapshot statistics…</p>
          <details class="provenance">
            <summary>Provenance and integrity</summary>
            <p v-if="current.scope_note" class="note">{{ current.scope_note }}</p>
            <dl class="snapshot-meta">
              <div><dt>Snapshot ID</dt><dd><code>{{ current.id }}</code></dd></div>
              <div><dt>Import rules</dt><dd><code>{{ current.rule_version }}</code></dd></div>
              <div v-if="revision">
                <dt>Source commit</dt><dd>
                  <a :href="'https://huggingface.co/datasets/cfahlgren1/hub-stats/blob/' + revision + '/models.parquet'"
                    target="_blank" rel="noopener noreferrer" :title="revision">{{ revision.slice(0, 12) }} ↗</a>
                </dd>
              </div>
              <div v-if="current.input_hash"><dt>File SHA-256</dt><dd><code>{{ current.input_hash }}</code></dd></div>
            </dl>
          </details>
        </template>
        <p v-else class="note">{{ loading ? 'Loading snapshots…' : 'No snapshots available. Import the demo or sync a source.' }}</p>
      </section>

      <section class="surface sync" aria-labelledby="sync-heading">
        <header class="section-heading"><h2 id="sync-heading">Data import</h2></header>
        <form class="sync-form" @submit.prevent="runImport">
          <label class="field">
            <span>Data source</span>
            <select v-model="source" :disabled="importing">
              <option value="hubstats-online">Hugging Face · hub-stats</option>
              <option value="hubstats">Local · models.parquet</option>
              <option value="fixtures">Local · Demo dataset</option>
              <option value="modeltree">Local · Model Family Tree</option>
            </select>
          </label>
          <label v-if="source !== 'fixtures'" class="field">
            <span>Import scope</span>
            <select v-model="modelLimit" :disabled="importing" aria-describedby="import-scope-note">
              <option v-for="scope in scopes" :key="scope.limit" :value="scope.limit">{{ scope.label }}</option>
            </select>
          </label>
          <p v-if="source !== 'fixtures'" id="import-scope-note" class="note sync-note">
            <template v-if="modelTree">Up to {{ formatNumber(modelLimit) }} parent models and their sampled descendants.</template>
            <template v-else-if="modelLimit">The {{ formatNumber(modelLimit) }} most downloaded models and their known direct parents.</template>
            <template v-else>All models in the source.</template>
            <span v-if="source === 'hubstats-online'" class="download-note">A new download is approximately 1.8 GB.</span>
          </p>
          <button class="sync-button" type="submit" :disabled="importing || loading">
            {{ importing ? 'Importing…' : source === 'hubstats-online' ? 'Sync latest snapshot' : 'Import' }}
          </button>
        </form>
        <p v-if="importing" class="note sync-progress" role="status">Import in progress.</p>
      </section>
    </div>

    <div class="coverage-grid" :aria-busy="detailLoading">
      <section class="surface" aria-labelledby="relation-heading">
        <header class="section-heading">
          <h2 id="relation-heading">Declared edge types</h2>
          <span v-if="stats" class="section-total">{{ formatNumber(stats.relation_count) }} edges</span>
        </header>
        <template v-if="typeRows.length">
          <div class="relation-stack" aria-hidden="true">
            <span v-for="row in typeRows" :key="row.type" :class="'relation-' + row.type" :style="{ width: row.percent + '%' }"></span>
          </div>
          <ul class="relation-legend">
            <li v-for="row in typeRows" :key="row.type">
              <span class="swatch" :class="'relation-' + row.type"></span>
              <span>{{ relationLabels[row.type] }}</span>
              <span class="figure">{{ formatNumber(row.count) }}</span>
              <span class="figure share">{{ row.percent.toFixed(1) }}%</span>
            </li>
          </ul>
        </template>
        <p v-else class="note">{{ detailLoading ? 'Loading…' : 'No declared edges.' }}</p>
      </section>

      <section class="surface" aria-labelledby="dataset-heading">
        <header class="section-heading">
          <h2 id="dataset-heading">Most linked datasets</h2>
          <span v-if="datasets.length" class="section-total">Top {{ datasets.length }}</span>
        </header>
        <p v-if="!datasets.length" class="note">{{ detailLoading ? 'Loading…' : 'No dataset declarations in this snapshot.' }}</p>
        <table v-else class="dataset-table">
          <thead><tr><th scope="col">Dataset</th><th scope="col" class="num">Linked models</th></tr></thead>
          <tbody>
            <tr v-for="item in datasets" :key="item.dataset_id">
              <td>
                <a v-if="datasetUrl(item.dataset_id)" :href="datasetUrl(item.dataset_id)" target="_blank" rel="noopener noreferrer">{{ item.dataset_id }} <span aria-hidden="true">↗</span></a>
                <span v-else>{{ item.dataset_id }}</span>
              </td>
              <td class="num">{{ formatNumber(item.model_count) }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>

    <details class="surface source-credits">
      <summary>Data source and project credits</summary>
      <ul>
        <li><a href="https://huggingface.co/datasets/cfahlgren1/hub-stats" target="_blank" rel="noreferrer">hub-stats</a> (Apache-2.0)</li>
        <li><a href="https://github.com/h9-tec/model-family-tree" target="_blank" rel="noreferrer">model-family-tree</a> (MIT)</li>
        <li><a href="https://huggingface.co/spaces/EQTYLab/lineage-explorer" target="_blank" rel="noreferrer">EQTY Lab Lineage Explorer</a> (Apache-2.0)</li>
      </ul>
    </details>
  </section>
</template>

<style scoped>
.data-workspace { --surface-padding: clamp(14px, 2vw, 24px); display: grid; gap: 16px; }
.workspace-heading, .section-heading { display: flex; align-items: center; justify-content: space-between; gap: .65rem; }
.workspace-heading { align-items: end; padding: .35rem 0 .5rem; }
.workspace-heading h1 { margin: 0; }
.workspace-heading p { color: var(--muted); margin: .4rem 0 0; }
.refresh-button { flex: none; }
.overview-grid, .coverage-grid { display: grid; gap: 16px; align-items: start; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.overview-grid { align-items: stretch; grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr); }
.surface {
  min-width: 0; border: 1px solid var(--line); border-radius: var(--radius); background: var(--bg);
  padding: var(--surface-padding);
}
.section-heading { margin: 0 0 .85rem; }
.section-heading h2 { color: var(--fg); font-size: 1rem; letter-spacing: -.015em; margin: 0; }
.snapshot { background: var(--card); }
.source-credits { font-size: .86rem; }
.source-credits ul { margin-bottom: 0; }


.snapshot-summary { display: flex; align-items: flex-end; gap: 1rem; justify-content: space-between; flex-wrap: wrap; }
.snapshot-summary time { font: 650 clamp(1.55rem, 3.2vw, 2.35rem)/1.15 var(--mono); letter-spacing: -.055em; }
.snapshot-source { color: var(--muted); font-size: .82rem; margin: .38rem 0 0; }
.field { display: grid; gap: .28rem; min-width: 0; }
.field > span, .snapshot-meta dt { color: var(--muted); font-size: .78rem; }
.field input, .field select { width: 100%; min-width: 0; }

.snapshot-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); margin: 1rem 0 .8rem; border-block: 1px solid var(--line); }
.snapshot-kpis > div { padding: .68rem .62rem; }
.snapshot-kpis > div:first-child { padding-inline-start: 0; }
.snapshot-kpis > div + div { border-inline-start: 1px solid var(--line); }
.snapshot-kpis dt, .section-total { color: var(--muted); font-size: .79rem; }
.snapshot-kpis dd { font-size: clamp(1rem, 2vw, 1.5rem); font-weight: 680; margin: .12rem 0 0; font-variant-numeric: tabular-nums; }
.kpi-placeholder { color: var(--muted); min-height: 40px; margin: .8rem 0; }
.note { color: var(--muted); line-height: 1.55; font-size: .81rem; margin: .52rem 0 0; }
.provenance summary { color: var(--accent-ink); cursor: pointer; font-size: .82rem; }
.snapshot-meta { display: flex; flex-wrap: wrap; gap: .5rem 1rem; margin: .7rem 0 0; }
.snapshot-meta dd { margin: .1rem 0 0; font-size: .8rem; overflow-wrap: anywhere; }
.sync { border-top: 2px solid var(--accent); }
.sync-form { display: grid; grid-template-columns: minmax(0, 1fr) minmax(8rem, .65fr); gap: .7rem; align-items: end; }
.sync-form .field:only-of-type { grid-column: 1 / -1; }
.sync-note { grid-column: 1 / -1; margin: 0; }
.download-note { display: block; }
.sync-button {
  grid-column: 1 / -1; border-color: var(--accent-ink); background: var(--accent-ink); color: var(--bg);
  min-height: 38px; font-weight: 650;
}
.sync-progress { margin-top: .7rem; }
.relation-stack { display: flex; height: .65rem; overflow: hidden; background: var(--card); border-radius: 4px; margin: 1.05rem 0 .5rem; }
.relation-stack span + span { border-left: 1px solid var(--bg); }
.relation-legend { list-style: none; margin: 0; padding: 0; }
.relation-legend li { display: grid; grid-template-columns: 9px minmax(0, 1fr) auto 4rem; align-items: center; gap: .65rem; padding: .54rem 0; font-size: .83rem; }
.relation-legend li + li { border-top: 1px solid var(--line-soft); }
.swatch { width: 9px; height: 9px; border-radius: 2px; }
.figure { text-align: right; font-variant-numeric: tabular-nums; }
.share { color: var(--muted); }
.relation-finetune { background: #4c78a8; }
.relation-adapter { background: #f58518; }
.relation-quantized { background: #54a24b; }
.relation-merge { background: #e45756; }
.relation-unknown { background: #9a9aa2; }
.dataset-table { table-layout: fixed; }
.dataset-table th:last-child { width: 6.5rem; }
.dataset-table td:first-child { font-family: var(--mono); font-size: .79rem; overflow-wrap: anywhere; }
.dataset-table td { padding-block: .49rem; }
.dataset-table tbody tr:last-child td { border-bottom: 0; }






@media (max-width: 870px) {
  .overview-grid, .coverage-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (max-width: 470px) {
  .workspace-heading { align-items: start; }
  .workspace-heading p { font-size: .84rem; }

  .snapshot-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .snapshot-kpis > div:nth-child(3) { border-inline-start: 0; padding-inline-start: 0; }
  .snapshot-kpis > div:nth-child(n+3) { border-top: 1px solid var(--line); }
}
</style>
