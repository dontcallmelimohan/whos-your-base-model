<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { fetchAnalysis } from '@/shared/analysis'
import { errorText } from '@/shared/api'
import { formatNumber } from '@/shared/format'
import { fetchBoard, fetchModels, type BoardMetric, type BoardRow, type ModelSort } from '@/shared/models'
import { relationLabel } from '@/shared/relationLabels'
import { useActiveSnapshotId } from '@/shared/snapshots'
import type { ModelSummary } from '@/shared/types'

import { fetchModel, type CatalogDetail } from './api'

// Ranking presets, sortable columns and relative score bars adapted from
// model-family-tree/site/app.js, Copyright (c) 2026 Hesham Haroon, MIT.
type View = 'board' | 'catalog'
const props = withDefaults(defineProps<{ mode?: View }>(), { mode: 'catalog' })
const view = computed(() => props.mode)
const columns: { key: Exclude<BoardMetric, 'model_id'>; label: string }[] = [
  { key: 'total', label: 'Reachable descendants' }, { key: 'direct', label: 'Direct descendants' },
  { key: 'recent', label: 'Last 90 days' }, { key: 'finetune', label: 'Fine-tuning' },
  { key: 'adapter', label: 'Adapters' }, { key: 'quantized', label: 'Quantization' },
  { key: 'merge', label: 'Merges' },
]
const presets = [{ key: 'total', label: 'Reachable' }, { key: 'direct', label: 'Direct' },
  { key: 'recent', label: 'Last 90 days' },
  { key: 'finetune', label: 'By fine-tuning' }] as const
const boardSortOptions: { key: BoardMetric; label: string }[] = [
  { key: 'model_id', label: 'Model ID' },
  ...columns,
]
const catalogSortOptions: { key: ModelSort; label: string }[] = [
  { key: 'downloads', label: 'Downloads' }, { key: 'downloads_all', label: 'Lifetime downloads' },
  { key: 'likes', label: 'Likes' }, { key: 'created', label: 'Created' },
  { key: 'model_id', label: 'Model ID' },
]
const route = useRoute()
const pageRoute = props.mode === 'board' ? 'rankings' : 'catalog'
const catalogMetric = ref<ModelSort>('downloads')
const catalogAscending = ref(false)
const requestedSort = boardSortOptions.find(({ key }) => key === route.query.sort)?.key
const metric = ref<BoardMetric>(requestedSort ?? 'total')
const ascending = ref(false)
const showGhost = ref(true)
const board = ref<BoardRow[]>([])
const families = ref<string[]>([])
const modeLabel = computed(() => view.value === 'board' ? 'models with descendants' : 'models')
const activeColumn = computed(() => columns.find((column) => column.key === metric.value)?.key)
const maxScore = computed(() => {
  const key = activeColumn.value
  return key ? Math.max(1, ...board.value.map((row) => row[key])) : 1
})

const query = ref('')
const family = ref('')
const page = ref(1)
const pageSize = ref(25)

const items = ref<ModelSummary[]>([])
const total = ref(0)
const snapshotId = useActiveSnapshotId()
const pairCount = ref<number>()
const detail = ref<CatalogDetail | null>(null)
let searchRequest = 0
let detailRequest = 0

const loading = ref(false)
const error = ref('')

const totalPages = computed(() => Math.max(1, Math.ceil(total.value / pageSize.value)))

const rangeText = computed(() => {
  if (!total.value) return '0'
  const from = (page.value - 1) * pageSize.value + 1
  const to = Math.min(page.value * pageSize.value, total.value)
  return `${formatNumber(from)}–${formatNumber(to)} / ${formatNumber(total.value)}`
})

let timer: number | undefined
watch(query, () => {
  window.clearTimeout(timer)
  timer = window.setTimeout(() => {
    page.value = 1
    load()
  }, 250)
})

onBeforeUnmount(() => window.clearTimeout(timer))

watch([family, showGhost, metric, ascending, catalogMetric, catalogAscending, pageSize], () => {
  page.value = 1
  load()
})

function selectSort(key: BoardMetric, toggle = false) {
  if (toggle && metric.value === key) ascending.value = !ascending.value
  else {
    metric.value = key
    ascending.value = key === 'model_id'
  }
}

function sortState(key: BoardMetric) {
  return metric.value !== key ? 'none' : ascending.value ? 'ascending' : 'descending'
}

function changeSnapshot() {
  page.value = 1
  closeDetail()
  board.value = []
  items.value = []
  if (family.value) family.value = ''
  else load()
}

watch(() => route.query.snapshot, () => {
  if (route.name === pageRoute) changeSnapshot()
})

watch([snapshotId, metric], async ([snapshot, sort], _, onCleanup) => {
  pairCount.value = undefined
  if (view.value !== 'board' || sort !== 'direct' || !snapshot) return
  let active = true
  onCleanup(() => { active = false })
  try {
    const analysis = await fetchAnalysis(snapshot)
    if (active) pairCount.value = analysis.metrics.unique_pair_count
  } catch {
    // Rankings remain available when the analysis endpoint cannot supply the denominator.
  }
}, { immediate: true })

async function load() {
  const request = ++searchRequest
  loading.value = true
  error.value = ''
  try {
    const params = {
      snapshot_id: snapshotId.value || undefined,
      q: query.value.trim() || undefined,
      family: family.value || undefined,
      page: page.value,
      page_size: pageSize.value,
      include_ghost: showGhost.value,
    }
    if (view.value === 'board') {
      const result = await fetchBoard({ ...params, sort: metric.value, ascending: ascending.value })
      if (request !== searchRequest) return
      board.value = result.items
      families.value = result.families
      total.value = result.total
    } else {
      const result = await fetchModels({ ...params, sort: catalogMetric.value, ascending: catalogAscending.value })
      if (request !== searchRequest) return
      items.value = result.items
      total.value = result.total
    }
  } catch (err) {
    if (request === searchRequest) error.value = errorText(err)
  } finally {
    if (request === searchRequest) loading.value = false
  }
}

async function openDetail(modelId: string) {
  const request = ++detailRequest
  try {
    const result = await fetchModel(modelId, snapshotId.value || undefined)
    if (request === detailRequest) detail.value = result
  } catch (err) {
    if (request === detailRequest) error.value = errorText(err)
  }
}

function closeDetail() {
  ++detailRequest
  detail.value = null
}

function hubModelUrl(modelId: string) {
  return 'https://huggingface.co/' + modelId.split('/').map(encodeURIComponent).join('/')
}

function gotoPage(next: number) {
  page.value = Math.min(Math.max(1, next), totalPages.value)
  load()
}

onMounted(load)
</script>

<template>
  <section class="catalog-workspace" @keydown.esc="closeDetail">
    <header class="page-head registry-header">
      <div>
        <h1>{{ view === 'board' ? 'Lineage Rankings' : 'Model Catalog' }}</h1>
      </div>
    </header>

    <div class="registry-search-row">
      <div class="catalog-search registry-search">
        <span class="search-icon" aria-hidden="true">⌕</span>
        <input v-model="query" type="search" aria-label="Search models"
          placeholder="Model ID or organization" spellcheck="false" />
      </div>
      <RouterLink v-if="view === 'catalog' && snapshotId === 'demo-2026-11'" class="chip example-link"
        :to="{ name: 'lineage', query: { snapshot: 'demo-2026-11', model: 'unsloth/Llama-3.2-1B-Instruct' } }">
        Open example
      </RouterLink>
    </div>

    <div class="registry-toolbar">
      <div v-if="view === 'board'" class="board-presets" aria-label="Ranking presets">
        <button v-for="preset in presets" :key="preset.key" type="button"
          :aria-pressed="metric === preset.key && !ascending" @click="selectSort(preset.key)">
          {{ preset.label }}
        </button>
      </div>
      <label v-if="view === 'board'" class="family-control">
        <span>Family</span>
        <select v-model="family" aria-label="Filter by family">
          <option value="">All families</option>
          <option v-for="item in families" :key="item" :value="item">{{ item }}</option>
        </select>
      </label>
      <button v-else-if="family" type="button" class="ghost" @click="family = ''">Clear family {{ family }}</button>
      <label class="family-control">
        <span>Sort</span>
        <select v-if="view === 'board'" :value="metric" aria-label="Sort by"
          @change="selectSort(($event.target as HTMLSelectElement).value as BoardMetric)">
          <option v-for="option in boardSortOptions" :key="option.key" :value="option.key">{{ option.label }}</option>
        </select>
        <select v-else v-model="catalogMetric" aria-label="Sort by">
          <option v-for="option in catalogSortOptions" :key="option.key" :value="option.key">{{ option.label }}</option>
        </select>
      </label>
      <button v-if="view === 'board'" type="button" class="ghost" aria-label="Reverse sort order"
        @click="ascending = !ascending">{{ ascending ? '↑ Ascending' : '↓ Descending' }}</button>
      <button v-else type="button" class="ghost" aria-label="Reverse sort order"
        @click="catalogAscending = !catalogAscending">{{ catalogAscending ? '↑ Ascending' : '↓ Descending' }}</button>
      <label v-if="view === 'board'" class="family-control">
        Rows per page
        <select v-model.number="pageSize">
          <option v-for="size in [10, 20, 25]" :key="size" :value="size">{{ size }}</option>
        </select>
      </label>
      <label class="ghost-control"><input v-model="showGhost" type="checkbox" /> Include ID-only models</label>
      <span class="result-count" role="status">{{ loading ? 'Searching…' : formatNumber(total) + ' ' + modeLabel }}</span>
    </div>

    <div v-if="error" class="alert alert-error" role="alert">{{ error }}</div>
    <div class="registry-table" tabindex="0" role="region" aria-label="Model results">
      <table v-if="view === 'board'" class="board-table">
        <thead>
          <tr>
            <th scope="col" class="index-cell">#</th>
            <th scope="col" :aria-sort="sortState('model_id')">
              <button type="button" @click="selectSort('model_id', true)">Model <span v-if="metric === 'model_id'">{{ ascending ? '↑' : '↓' }}</span></button>
            </th>
            <th scope="col">Family</th>
            <th v-for="column in columns" :key="column.key" scope="col" class="num"
              :aria-sort="sortState(column.key)">
              <button type="button" @click="selectSort(column.key, true)">
                {{ column.label }} <span v-if="metric === column.key">{{ ascending ? '↑' : '↓' }}</span>
              </button>
            </th>
            <th v-if="metric === 'direct'" scope="col" class="num" title="Share of all unique parent–child pairs in the snapshot">Share</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading || !board.length"><td :colspan="metric === 'direct' ? 11 : 10" class="table-empty">
            {{ loading ? 'Loading models…' : 'No matching models.' }}
          </td></tr>
          <tr v-for="(row, index) in loading ? [] : board" :key="row.model_id">
            <td class="index-cell">{{ (page - 1) * pageSize + index + 1 }}</td>
            <td>
              <button type="button" class="registry-link" @click="openDetail(row.model_id)">{{ row.model_id }}</button>
              <span v-if="row.ghost" class="ghost-mark" title="Model metadata absent from this snapshot">†</span>
              <RouterLink class="out-link" :to="{ name: 'lineage', query: { model: row.model_id, snapshot: snapshotId } }"
                :aria-label="'View lineage for ' + row.model_id" title="View lineage">Lineage</RouterLink>
              <a class="out-link" :href="hubModelUrl(row.model_id)" target="_blank" rel="noopener noreferrer"
                :aria-label="'Open on Hugging Face: ' + row.model_id">↗</a>
            </td>
            <td><button v-if="row.family" type="button" class="family-link" @click="family = row.family">{{ row.family }}</button><span v-else>—</span></td>
            <td v-for="column in columns" :key="column.key" class="num" :class="{ 'score-cell': activeColumn === column.key }">
              <span v-if="activeColumn === column.key" class="score-bar" aria-hidden="true"
                :style="{ width: row[column.key] / maxScore * 100 + '%' }"></span>
              <span>{{ formatNumber(row[column.key]) }}</span>
            </td>
            <td v-if="metric === 'direct'" class="num">{{ pairCount ? (100 * row.direct / pairCount).toFixed(1) + '%' : '—' }}</td>
          </tr>
        </tbody>
      </table>

      <table v-else class="catalog-table">
        <thead><tr>
          <th scope="col" class="index-cell">#</th><th scope="col">Model</th><th scope="col">Family</th>
          <th scope="col">Task</th><th scope="col" class="num">Downloads</th><th scope="col" class="num">Lifetime downloads</th>
          <th scope="col" class="num">Likes</th><th scope="col">Created</th>
        </tr></thead>
        <tbody>
          <tr v-if="loading || !items.length"><td colspan="8" class="table-empty">
            {{ loading ? 'Loading models…' : 'No matching models.' }}
          </td></tr>
          <tr v-for="(row, index) in loading ? [] : items" :key="row.model_id">
            <td class="index-cell">{{ (page - 1) * pageSize + index + 1 }}</td>
            <td><button type="button" class="registry-link" @click="openDetail(row.model_id)">{{ row.model_id }}</button>
              <span v-if="row.ghost" class="ghost-mark" title="Model metadata absent from this snapshot">†</span></td>
            <td><button v-if="row.family" type="button" class="family-link" @click="family = row.family">{{ row.family }}</button><span v-else>—</span></td>
            <td>{{ row.pipeline ?? '—' }}</td>
            <td class="num">{{ formatNumber(row.downloads) }}</td>
            <td class="num">{{ formatNumber(row.downloads_all) }}</td>
            <td class="num">{{ formatNumber(row.likes) }}</td>
            <td>{{ row.created?.slice(0, 10) ?? '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="registry-footer">
      <div>
        <span>{{ rangeText }}</span>
        <p v-if="view === 'board'">Descendants are deduplicated by model ID. The 90-day window ends on the snapshot date. Relation types count direct edges.</p>
      </div>
      <div class="registry-pagination">
        <button type="button" class="ghost" :disabled="page <= 1 || loading" @click="gotoPage(page - 1)">Previous</button>
        <span>{{ page }} / {{ formatNumber(totalPages) }}</span>
        <button type="button" class="ghost" :disabled="page >= totalPages || loading" @click="gotoPage(page + 1)">Next</button>
      </div>
    </footer>

    <!-- 详情 -->
    <div v-if="detail" class="drawer">
      <header class="drawer-head">
        <strong>Model details</strong>
        <button class="panel-close" aria-label="Close model details" @click="closeDetail">✕</button>
      </header>

      <section class="drawer-section">
        <dl class="kv">
          <dt>Model ID</dt>
          <dd><a :href="hubModelUrl(detail.model_id)" target="_blank" rel="noopener noreferrer">
            <code class="break">{{ detail.model_id }}</code>
          </a></dd>
          <dt>Author</dt>
          <dd>{{ detail.author ?? '—' }}</dd>
          <dt>Family</dt>
          <dd>{{ detail.family ?? '—' }}</dd>
          <dt>Task</dt>
          <dd>{{ detail.pipeline ?? '—' }}</dd>
          <dt>Library</dt>
          <dd>{{ detail.library ?? '—' }}</dd>
          <dt>Downloads</dt>
          <dd class="num-inline">{{ formatNumber(detail.downloads) }}</dd>
          <dt>Created</dt>
          <dd>{{ (detail.created ?? '—').slice(0, 10) }}</dd>
        </dl>
        <div class="model-actions row">
          <RouterLink class="chip" :to="{ name: 'lineage', query: { model: detail.model_id, snapshot: detail.snapshot_id } }">
            View lineage
          </RouterLink>
          <RouterLink class="chip" :to="{ name: 'galaxy', query: { model: detail.model_id, snapshot: detail.snapshot_id } }">
            Locate on Map
          </RouterLink>
        </div>
      </section>

      <section class="drawer-section">
        <h3>Declared parents · {{ detail.declared_parents.length }}</h3>
        <p v-if="!detail.declared_parents.length" class="faint small">No parent declarations in this snapshot.</p>
        <ul v-else class="rel-list">
          <li v-for="parent in detail.declared_parents" :key="parent.model_id + ':' + parent.relation_type">
            <button class="ghost" @click="openDetail(parent.model_id)">{{ parent.model_id }}</button>
            <span class="badge">{{ relationLabel(parent.relation_type) }}</span>
            <small>{{ parent.source_field }}</small>
          </li>
        </ul>
      </section>

      <section class="drawer-section">
        <h3>License declaration</h3>
        <p v-if="!detail.license_declaration" class="faint small">No license declaration in this snapshot.</p>
        <dl v-else class="kv">
          <dt>License</dt>
          <dd>{{ detail.license_declaration.license ?? '—' }}</dd>
          <dt v-if="detail.license_declaration.license_name">Name</dt>
          <dd v-if="detail.license_declaration.license_name">{{ detail.license_declaration.license_name }}</dd>
          <dt v-if="detail.license_declaration.license_link">License URL</dt>
          <dd v-if="detail.license_declaration.license_link" class="break">{{ detail.license_declaration.license_link }}</dd>
          <dt>Source</dt>
          <dd>{{ detail.license_declaration.source_field }}</dd>
        </dl>
      </section>

      <section class="drawer-section">
        <h3>Linked datasets · {{ detail.datasets.length }}</h3>
        <p v-if="!detail.datasets.length" class="faint small" style="margin: 0">
          No dataset declarations in this snapshot.
        </p>
        <ul v-else class="rel-list">
          <li v-for="link in detail.datasets" :key="link.dataset_id">
            <code>{{ link.dataset_id }}</code>
            <span class="badge">{{ link.source_field ?? 'datasets' }}</span>
          </li>
        </ul>
      </section>

    </div>
  </section>
</template>

<style scoped>
.catalog-workspace {
  --registry-accent: var(--accent-ink);
  --registry-tint: color-mix(in srgb, var(--accent) 9%, var(--card));
}
.registry-header { align-items: end; }
.model-actions { margin-top: 1rem; }
.registry-search-row { display: flex; align-items: center; gap: .9rem; margin-bottom: 1.2rem; }
.registry-search { flex: 1; min-width: 0; }
.example-link { flex: none; white-space: nowrap; }
.registry-search input {
  min-height: 50px;
  border-radius: 8px;
  box-shadow: inset 0 1px 1px #00000008;
}
.registry-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: .65rem 1rem; margin-bottom: .8rem; }
.board-presets {
  display: flex; flex-wrap: wrap; background: var(--card); border: 1px solid var(--line);
  border-radius: 8px; padding: 3px; gap: 2px;
}
.board-presets button {
  padding: .35rem .65rem; background: transparent; color: var(--muted); border: 1px solid transparent;
  font-size: .82rem;
}
.board-presets button[aria-pressed='true'] {
  background: var(--registry-tint); border-color: color-mix(in srgb, var(--accent) 25%, var(--line));
  color: var(--registry-accent);
}
.family-control, .ghost-control { display: flex; align-items: center; gap: .4rem; font-size: .82rem; color: var(--muted); }
.family-control select { max-width: 165px; font-size: inherit; }
.ghost-control input { accent-color: var(--accent-ink); }
.result-count { margin-left: auto; font-size: .8rem; color: var(--muted); }
.registry-table { overflow: auto; border: 1px solid var(--line); border-radius: var(--radius); background: var(--bg); }
.registry-table table { margin: 0; font-size: .84rem; }
.board-table { min-width: 920px; }
.catalog-table { min-width: 810px; }
.registry-table th, .registry-table td { padding: .72rem .65rem; white-space: nowrap; }
.registry-table th { background: var(--card); color: var(--muted); font-size: .77rem; }
.registry-table tbody tr:nth-child(even) { background: color-mix(in srgb, var(--card) 55%, var(--bg)); }
.registry-table tbody tr:hover { background: var(--registry-tint); }
.registry-table th button, .registry-link, .family-link {
  border: 0; padding: 0; border-radius: 2px; background: transparent; color: inherit;
  font-size: inherit; text-align: inherit; line-height: inherit;
}
.registry-table th button:hover, .registry-link:hover, .family-link:hover { text-decoration: underline; }
.registry-table th[aria-sort='ascending'], .registry-table th[aria-sort='descending'] { color: var(--registry-accent); }
.registry-link { font-family: var(--mono); color: var(--registry-accent); font-weight: 550; }
.family-link { color: var(--muted); }
.out-link, .ghost-mark { margin-inline-start: .35rem; color: var(--muted); }
.index-cell { text-align: right; color: var(--muted); width: 38px; font-variant-numeric: tabular-nums; }
.score-cell { position: relative; isolation: isolate; }
.score-bar {
  position: absolute; z-index: -1; inset: auto 0 4px auto; height: 3px;
  background: var(--accent); opacity: .55; border-radius: 2px;
}
.registry-table .table-empty { padding: 2rem 1rem; text-align: center; color: var(--muted); }
.registry-footer { display: flex; align-items: start; justify-content: space-between; gap: 1rem; padding-top: .8rem; color: var(--muted); font-size: .8rem; }
.registry-footer p { margin: .35rem 0 0; }
.registry-pagination { display: flex; align-items: center; gap: .6rem; flex-shrink: 0; }
@media (max-width: 660px) {
  .registry-header, .registry-footer { flex-direction: column; align-items: stretch; }
  .registry-search-row { align-items: stretch; flex-direction: column; }
  .example-link { align-self: flex-start; }
  .registry-pagination { align-self: center; }
  .result-count { margin-left: 0; }
}
</style>
