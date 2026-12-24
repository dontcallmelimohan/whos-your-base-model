<script setup lang="ts">
/**
 * 任务 2：谱系图。
 *
 * 交互参考 EQTY Lab 的 Lineage Explorer（Apache-2.0）：左侧画布 + 右侧详情面板，
 * 但数据源不是它的 .eqtylab manifest，而是本项目 SQLite 里的 base_model 边。
 */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { errorText } from '@/shared/api'
import ModelCombobox from '@/shared/ModelCombobox.vue'
import ThemeToggle from '@/shared/ThemeToggle.vue'
import { fetchModels } from '@/shared/models'
import { formatNumber } from '@/shared/format'
import { relationLabel } from '@/shared/relationLabels'
import { fetchMeta } from '@/shared/meta'

import DetailPanel from './DetailPanel.vue'
import GraphCanvas from './GraphCanvas.vue'
import {
  fetchDownstream, fetchGraph,
  type Direction, type DownstreamPage, type GraphEdge, type GraphElements, type GraphNode,
} from './api'
import { layoutGraph } from './layout'

interface OpenGraph extends GraphElements {
  snapshot_id: string
  truncatedAt?: number
}

const route = useRoute()
const router = useRouter()
const root = ref('')
const modelQuery = ref('')
const modelSearch = ref<InstanceType<typeof ModelCombobox>>()
const graph = ref<OpenGraph | null>(null)
const snapshot = ref<string>()
const downstream = ref<{ total: number; loaded: number; nextCursor: string | null } | null>(null)
const pageAnchor = ref<string | null>(null)
const loading = ref(false)
const loadingMore = ref(false)
const error = ref('')
let graphRequest = 0

const direction = ref<Direction>('both')
const depth = ref(1)
const maxDepth = ref(1)
const relationType = ref('')
const view = ref<'declared' | 'completed'>('declared')

const selectedNodeId = ref<string | null>(null)
const selectedEdgeId = ref<string | null>(null)
const inspecting = ref(false)
const detailsOpen = ref(false)
const displayMode = ref<'graph' | 'table'>('graph')
const detailsWidth = ref(330)
const resizing = ref(false)
const MIN_DETAILS_WIDTH = 265
const MAX_DETAILS_WIDTH = 480
const DOWNSTREAM_PAGE_SIZE = 16
let resizeStart: { pointerId: number; x: number; width: number } | null = null

const relationTypes = ref<string[]>([])
const showAll = ref(false)
const filtersOpen = ref(false)
const filters = ref<HTMLElement>()
const filterToggle = ref<HTMLButtonElement>()

const layout = computed(() =>
  graph.value ? layoutGraph(graph.value, downstream.value || showAll.value ? Infinity : 8) : null,
)
const graphSize = computed(() => {
  const nodes = layout.value?.nodes.length ?? 0
  const edges = layout.value?.edges.length ?? 0
  return `${formatNumber(nodes)} ${nodes === 1 ? 'node' : 'nodes'} · ${formatNumber(edges)} ${edges === 1 ? 'edge' : 'edges'}`
})
const selectedNode = computed<GraphNode | null>(
  () => graph.value?.nodes.find((node) => node.id === selectedNodeId.value) ?? null,
)
const selectedEdge = computed<GraphEdge | null>(
  () => graph.value?.edges.find((edge) => edge.id === selectedEdgeId.value) ?? null,
)

function graphFilters(modelId: string) {
  return {
    model_id: modelId,
    snapshot_id: snapshot.value,
    relation_type: relationType.value || undefined,
    view: view.value,
  }
}

function appendDownstream(base: OpenGraph, page: DownstreamPage) {
  const nodes = new Map(base.nodes.map((node) => [node.id, node]))
  const edges = new Map(base.edges.map((edge) => [edge.id, edge]))
  for (const node of page.nodes) nodes.set(node.id, node)
  for (const edge of page.edges) edges.set(edge.id, edge)
  graph.value = { ...base, nodes: [...nodes.values()], edges: [...edges.values()] }
  downstream.value = {
    total: page.total,
    loaded: (downstream.value?.loaded ?? 0) + page.nodes.length,
    nextCursor: page.next_cursor,
  }
}

async function load(modelId = root.value) {
  if (!modelId) return
  const request = ++graphRequest
  const filters = graphFilters(modelId)
  const way = direction.value
  const layers = depth.value
  loading.value = true
  loadingMore.value = false
  error.value = ''
  root.value = modelId
  try {
    if (layers === 1 && way !== 'upstream') {
      const page = await fetchDownstream({ ...filters, page_size: DOWNSTREAM_PAGE_SIZE })
      if (request !== graphRequest) return
      const upstream = way === 'both'
        ? await fetchGraph({ ...filters, snapshot_id: page.snapshot_id, direction: 'upstream' })
        : null
      if (request !== graphRequest) return

      downstream.value = null
      appendDownstream({
        root: page.root,
        snapshot_id: page.snapshot_id,
        nodes: upstream?.nodes ?? [page.root_node],
        edges: upstream?.edges ?? [],
        truncatedAt: upstream?.truncated ? upstream.node_limit : undefined,
      }, page)
    } else {
      const result = await fetchGraph({ ...filters, direction: way, depth: layers })
      if (request !== graphRequest) return
      graph.value = { ...result, truncatedAt: result.truncated ? result.node_limit : undefined }
      downstream.value = null
    }
    snapshot.value = graph.value?.snapshot_id
    pageAnchor.value = null
    showAll.value = false
    clearSelection()
  } catch (err) {
    if (request !== graphRequest) return
    error.value = errorText(err)
    graph.value = null
    downstream.value = null
  } finally {
    if (request === graphRequest) loading.value = false
  }
}

async function loadMore() {
  const base = graph.value
  const after = downstream.value?.nextCursor
  if (!base || !after || loading.value || loadingMore.value) return

  const request = graphRequest
  loadingMore.value = true
  error.value = ''
  try {
    const page = await fetchDownstream({
      ...graphFilters(base.root), snapshot_id: base.snapshot_id, after, page_size: DOWNSTREAM_PAGE_SIZE,
    })
    if (request !== graphRequest) return
    pageAnchor.value = page.nodes[0]?.id ?? null
    appendDownstream(base, page)
  } catch (err) {
    if (request === graphRequest) error.value = errorText(err)
  } finally {
    if (request === graphRequest) loadingMore.value = false
  }
}

function explore(model: string) {
  const snapshotId = graph.value?.snapshot_id ?? snapshot.value
  modelQuery.value = ''
  if (model === root.value) return
  router.push({
    name: 'lineage',
    query: { model, snapshot: snapshotId, view: view.value === 'completed' ? 'completed' : undefined },
  })
}

function closeFilters() {
  if (!filtersOpen.value) return
  filtersOpen.value = false
  filterToggle.value?.focus()
}

function onOutsideFilters(event: PointerEvent) {
  if (filtersOpen.value && !filters.value?.contains(event.target as Node)) filtersOpen.value = false
}

function onSelectNode(id: string) {
  selectedNodeId.value = id
  selectedEdgeId.value = null
  inspecting.value = true
  detailsOpen.value = true
}

function onSelectEdge(id: string) {
  selectedEdgeId.value = id
  selectedNodeId.value = null
  inspecting.value = true
  detailsOpen.value = true
}

function clearSelection() {
  inspecting.value = false
  selectedNodeId.value = graph.value?.root ?? null
  selectedEdgeId.value = null
}

function setDetailsWidth(width: number) {
  detailsWidth.value = Math.max(MIN_DETAILS_WIDTH, Math.min(MAX_DETAILS_WIDTH, width))
}

function startResize(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  resizeStart = { pointerId: event.pointerId, x: event.clientX, width: detailsWidth.value }
  resizing.value = true
  const separator = event.currentTarget as HTMLElement
  separator.setPointerCapture(event.pointerId)
}

function resizeDetails(event: PointerEvent) {
  if (!resizeStart || resizeStart.pointerId !== event.pointerId) return
  setDetailsWidth(resizeStart.width + resizeStart.x - event.clientX)
}

function finishResize() {
  resizeStart = null
  resizing.value = false
}

onMounted(async () => {
  document.addEventListener('pointerdown', onOutsideFilters, { capture: true })
  try {
    const meta = await fetchMeta()
    maxDepth.value = meta.max_depth
    relationTypes.value = meta.relation_types
  } catch {
    relationTypes.value = ['finetune', 'adapter', 'quantized', 'merge', 'unknown']
  }
})
onBeforeUnmount(() => document.removeEventListener('pointerdown', onOutsideFilters, { capture: true }))

watch(
  [() => route.query.model, () => route.query.snapshot, () => route.query.view],
  async ([modelId, requestedSnapshot, requestedView]) => {
    if (route.name !== 'lineage') return
    view.value = requestedView === 'completed' ? 'completed' : 'declared'
    snapshot.value = typeof requestedSnapshot === 'string' ? requestedSnapshot : undefined
    if (typeof modelId === 'string' && modelId) {
      await load(modelId)
      return
    }

    const request = ++graphRequest
    graph.value = null
    downstream.value = null
    error.value = ''
    loading.value = false
    loadingMore.value = false
    root.value = ''
    try {
      const first = await fetchModels({ q: 'qwen2.5', snapshot_id: snapshot.value, page_size: 8 })
      if (request === graphRequest && first.items.length) {
        await load(first.items[0].model_id)
      }
    } catch (err) {
      if (request === graphRequest) error.value = errorText(err)
    }
  },
  { immediate: true },
)

defineExpose({ load })
</script>

<template>
  <section class="lineage-workspace">
    <header class="lineage-bar">
      <RouterLink class="back-to-search" aria-label="Back to search"
        :to="{ name: 'home', query: { snapshot } }">
        <span aria-hidden="true">←</span> Search
      </RouterLink>
      <h1 class="model-title" :title="root">{{ root || 'Lineage' }}</h1>
      <form class="lineage-search" role="search" @submit.prevent="modelSearch?.submitLookup()">
        <ModelCombobox ref="modelSearch" v-model="modelQuery" :snapshot-id="snapshot"
          label="Search models" placeholder="Search models" search popup @select="explore($event.model_id)" />
      </form>
      <div ref="filters" class="lineage-filters" @keydown.esc.stop="closeFilters">
        <button ref="filterToggle" type="button" class="filter-toggle"
          :aria-expanded="filtersOpen" aria-controls="lineage-filters" @click="filtersOpen = !filtersOpen">
          Filters
        </button>
        <div id="lineage-filters" class="filter-fields" :class="{ expanded: filtersOpen }" role="group" aria-label="Lineage filters">
          <select v-model="direction" aria-label="Lineage direction" @change="load()">
            <option value="both">Both directions</option>
            <option value="upstream">Ancestors</option>
            <option value="downstream">Descendants</option>
          </select>
          <select v-model.number="depth" aria-label="Graph depth" @change="load()">
            <option v-for="hop in maxDepth" :key="hop" :value="hop">
              {{ hop }} {{ hop === 1 ? 'hop' : 'hops' }}
            </option>
          </select>
          <select v-model="view" aria-label="Graph view" @change="load()">
            <option value="declared">Declared</option>
            <option value="completed">Augmented</option>
          </select>
          <select v-model="relationType" aria-label="Relation type" @change="load()">
            <option value="">All relations</option>
            <option v-for="type in relationTypes" :key="type" :value="type">{{ relationLabel(type) }}</option>
          </select>
        </div>
      </div>
      <ThemeToggle class="lineage-theme-toggle" />
    </header>

    <div class="graph-workspace" :class="{ 'with-details': layout && detailsOpen, resizing }"
      :style="{ '--inspector-width': detailsWidth + 'px' }">
      <div v-if="!layout" class="graph-empty">
        <template v-if="error">
          <p role="alert">{{ error }}</p>
          <button v-if="root" type="button" @click="load()">Retry</button>
        </template>
        <p v-else role="status">{{ loading ? 'Loading lineage…' : 'Search for a model to view its lineage.' }}</p>
      </div>
      <div v-else class="graph-main">
        <div class="workspace-controls">
          <div class="display-mode" role="group" aria-label="Lineage display">
            <button type="button" :aria-pressed="displayMode === 'graph'" @click="displayMode = 'graph'">Graph</button>
            <button type="button" :aria-pressed="displayMode === 'table'" @click="displayMode = 'table'">Table</button>
          </div>
          <button type="button" class="details-toggle" :aria-expanded="detailsOpen" aria-controls="lineage-details"
            :aria-label="detailsOpen ? 'Hide details' : 'Show details'" @click="detailsOpen = !detailsOpen">
            Details
          </button>
        </div>
        <GraphCanvas
          v-show="displayMode === 'graph'"
          :layout="layout"
          :root="graph?.root ?? root"
          :page-anchor="pageAnchor"
          :busy="loading"
          :selected-id="selectedEdgeId ?? selectedNodeId"
          :inspecting="inspecting"
          @select-node="onSelectNode"
          @select-edge="onSelectEdge"
          @clear-selection="clearSelection"
          @reroot="explore"
        />
        <div v-if="displayMode === 'table'" class="lineage-table">
          <p v-if="!graph?.edges.length" class="table-empty">No relations in this view.</p>
          <table v-else>
            <caption class="visually-hidden">Lineage relations</caption>
            <thead><tr><th scope="col">Parent</th><th scope="col">Child</th><th scope="col">Relation</th></tr></thead>
            <tbody>
              <tr v-for="edge in graph.edges" :key="edge.id" :class="{ chosen: selectedEdgeId === edge.id }">
                <td><code>{{ edge.source }}</code></td>
                <td><code>{{ edge.target }}</code></td>
                <td>
                  <button type="button" @click="onSelectEdge(edge.id)"
                    :aria-label="'Inspect ' + edge.source + ' to ' + edge.target + ' · ' + relationLabel(edge.type)">
                    {{ relationLabel(edge.type) }}
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="graph" class="graph-status">
          <p v-if="error" class="graph-error" role="alert">{{ error }}</p>
          <div class="graph-status-bar">
            <span v-if="downstream?.nextCursor" aria-live="polite">
              {{ formatNumber(downstream.loaded) }} / {{ formatNumber(downstream.total) }} descendants
            </span>
            <span v-else title="Edges point from parent to child">{{ graphSize }}</span>
            <span v-if="graph.truncatedAt" :title="`Graph capped at ${graph.truncatedAt} nodes`">Capped</span>
            <button v-if="downstream?.nextCursor" type="button" :disabled="loading || loadingMore"
              :aria-label="loadingMore ? 'Loading descendants' : 'Load more descendants'" @click="loadMore">
              {{ loadingMore ? 'Loading…' : 'More' }}
            </button>
            <button v-else-if="layout.hidden || showAll" type="button" @click="showAll = !showAll"
              :aria-label="showAll ? 'Show fewer nodes' : `Show ${layout.hidden} more nodes`">
              {{ showAll ? 'Show fewer' : 'Show all' }}
            </button>
            <button v-if="error" type="button" @click="load()">Refresh</button>
          </div>
        </div>
      </div>

      <div v-if="layout && detailsOpen" class="inspector-resizer" role="separator" tabindex="0"
        aria-label="Resize graph details" aria-controls="lineage-details" aria-orientation="vertical"
        :aria-valuemin="MIN_DETAILS_WIDTH" :aria-valuemax="MAX_DETAILS_WIDTH" :aria-valuenow="detailsWidth"
        @pointerdown="startResize" @pointermove="resizeDetails" @lostpointercapture="finishResize"
        @keydown.left.prevent="setDetailsWidth(detailsWidth + 24)" @keydown.right.prevent="setDetailsWidth(detailsWidth - 24)"
        @keydown.home.prevent="setDetailsWidth(MAX_DETAILS_WIDTH)" @keydown.end.prevent="setDetailsWidth(MIN_DETAILS_WIDTH)">
        <span aria-hidden="true">⋮</span>
      </div>
      <Transition name="inspector">
        <DetailPanel
          v-if="layout && detailsOpen"
          :node="selectedNode"
          :edge="selectedEdge"
          :edges="graph?.edges ?? []"
          :root="graph?.root ?? root"
          :snapshot-id="graph?.snapshot_id"
          @select-edge="onSelectEdge"
          @close="detailsOpen = false"
          @focus="explore"
        />
      </Transition>
    </div>

  </section>
</template>

<style scoped>
.lineage-workspace {
  --graph-bg: #f5f8fc;
  --graph-surface: #fff;
  --graph-header: #eff4f8;
  --graph-card: #edf2f7;
  --graph-text: #17283b;
  --graph-muted: #4c6075;
  --graph-line: #cdd9e5;
  --graph-line-soft: #dce5ee;
  --graph-accent: #086652;
  --graph-active-bg: #e1f2ed;
  --graph-hover: #e5edf6;
  --graph-grid: #aabbd0;
  --graph-edge: #6b8198;
  --graph-edge-active: #245975;
  --graph-port: #5c748d;
  --graph-node: #fff;
  --graph-node-tone: #48627d;
  --graph-focal: #087562;
  --graph-ancestor: #935017;
  --graph-descendant: #654bb0;
  --graph-id-only: #526277;
  --dock-height: 0px;
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  height: 100%;
  min-width: 0;
  min-height: 0;
  color: var(--graph-text);
  background: var(--graph-bg);
  color-scheme: light;
}
:global(:root[data-theme='dark'] .lineage-workspace) {
  --graph-bg: #0b1119;
  --graph-surface: #111a27;
  --graph-header: #162331;
  --graph-card: #192536;
  --graph-text: #eaf1f8;
  --graph-muted: #a1b0c3;
  --graph-line: #303e50;
  --graph-line-soft: #253443;
  --graph-accent: #92e7d3;
  --graph-active-bg: #1d393d;
  --graph-hover: #27374a;
  --graph-grid: #566575;
  --graph-edge: #617185;
  --graph-edge-active: #d6e4ee;
  --graph-port: #a4b4c5;
  --graph-node: #111c29;
  --graph-node-tone: #9cb4cc;
  --graph-focal: #79e3ce;
  --graph-ancestor: #f0ba75;
  --graph-descendant: #b7a5fc;
  --graph-id-only: #a6aeb9;
  color-scheme: dark;
}
.lineage-bar {
  position: relative; z-index: 5;
  display: flex; align-items: center; gap: 12px;
  min-height: 53px; padding: 8px 12px;
  background: var(--graph-surface); border-bottom: 1px solid var(--graph-line);
}
.back-to-search, .filter-toggle, .filter-fields select, .graph-empty button {
  display: inline-flex; align-items: center; gap: .45rem;
  height: 34px; padding: 0 .7rem; border-radius: 6px;
  border: 1px solid var(--graph-line); background: var(--graph-bg); color: var(--graph-text);
  font-size: .84rem; white-space: nowrap;
}
.back-to-search { flex: none; }
.lineage-theme-toggle {
  --bg: var(--graph-bg);
  --fg: var(--graph-text);
  --muted: var(--graph-muted);
  --line: var(--graph-line);
  flex: none; width: 34px; height: 34px;
}
.back-to-search:hover, .filter-toggle:hover, .filter-fields select:hover { border-color: var(--graph-muted); text-decoration: none; }
.back-to-search span { font-size: 1.1rem; }
.model-title {
  flex: 1; min-width: 0; margin: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
  font: 500 clamp(.8rem, 1.45vw, .98rem)/1.4 var(--mono); letter-spacing: 0;
}
.lineage-search {
  --bg: var(--graph-bg);
  --card: var(--graph-surface);
  --fg: var(--graph-text);
  --muted: var(--graph-muted);
  --line: var(--graph-line);
  --accent: var(--graph-accent);
  flex: 0 1 300px; min-width: 150px;
}
.lineage-search :deep(input) { height: 34px; font-size: .84rem; }
.lineage-filters { flex: none; }
.filter-fields { display: flex; gap: 6px; }
.filter-fields select { display: block; padding: 0 .45rem; }
.filter-toggle { display: none; }
.graph-workspace {
  position: relative; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr);
  min-height: 0; min-width: 0; overflow: hidden;
}
.graph-main { position: relative; min-width: 0; min-height: 0; container-type: inline-size; }
.graph-empty {
  display: grid; place-content: center; justify-items: center; gap: .65rem;
  min-height: 0; padding: 1rem; color: var(--graph-muted); text-align: center;
}
.graph-empty p { max-width: 46ch; margin: 0; }
.workspace-controls {
  position: absolute; z-index: 1; top: 12px; right: 12px; display: flex; gap: 6px;
}
.display-mode {
  display: flex; gap: 3px; padding: 3px; border: 1px solid var(--graph-line);
  border-radius: 8px; background: var(--graph-surface);
}
.display-mode button, .details-toggle, .graph-status-bar button {
  height: 29px; padding-inline: .6rem; color: var(--graph-muted); background: none; border: 0;
}
.display-mode button[aria-pressed='true'], .details-toggle[aria-expanded='true'] {
  color: var(--graph-accent); background: var(--graph-active-bg);
}
.details-toggle {
  height: 37px; border: 1px solid var(--graph-line); border-radius: 8px; background: var(--graph-surface);
}
.graph-status {
  position: absolute; right: 12px; bottom: 12px;
  display: grid; justify-items: end; gap: 6px; max-width: calc(100% - 24px);
}
.graph-status-bar {
  display: flex; flex-wrap: wrap; gap: .4rem; align-items: center;
  min-height: 33px; padding: 3px 7px; border: 1px solid var(--graph-line); border-radius: 7px;
  color: var(--graph-muted); background: var(--graph-surface); font-size: .75rem;
}
.graph-status-bar button { height: 25px; color: var(--graph-accent); background: var(--graph-active-bg); font-size: .78rem; }
.graph-error {
  max-width: 35ch; margin: 0; padding: .35rem .6rem;
  border: 1px solid var(--danger-line); border-radius: 6px; background: var(--danger-bg); color: var(--danger); font-size: .8rem;
}
@container (max-width: 620px) {
  .graph-status { bottom: 60px; }
}

.lineage-table {
  position: absolute; inset: 58px 0 0;
  overflow: auto; padding: 0 16px 105px; scrollbar-color: var(--graph-line) var(--graph-bg);
}
.lineage-table table { width: 100%; border-collapse: collapse; }
.lineage-table th, .lineage-table td { padding: .65rem .6rem; text-align: left; border-bottom: 1px solid var(--graph-line); }
.lineage-table th { color: var(--graph-muted); font-size: .75rem; }
.lineage-table td code { padding: 0; background: none; border: 0; overflow-wrap: anywhere; }
.lineage-table td button { color: var(--graph-accent); background: var(--graph-surface); border-color: var(--graph-line); white-space: nowrap; }
.lineage-table tbody tr:not(.chosen):hover { background: var(--graph-card); }
.lineage-table .chosen { background: var(--graph-active-bg); }
.lineage-table .table-empty { color: var(--graph-muted); }
.visually-hidden {
  position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap;
}
.inspector-resizer { display: none; }
.inspector-enter-active, .inspector-leave-active { transition: opacity 200ms ease, transform 240ms ease; }
.inspector-enter-from, .inspector-leave-to { opacity: 0; transform: translateX(16px); }

@media (max-width: 1050px) {
  .lineage-bar { gap: 9px; padding-inline: 8px; }
  .back-to-search, .filter-toggle { padding-inline: .55rem; }
  .filter-toggle { display: inline-flex; }
  .filter-fields {
    position: absolute; top: calc(100% + 6px); right: 8px;
    display: none; grid-template-columns: 1fr 1fr;
    max-width: calc(100% - 16px); padding: 8px;
    background: var(--graph-surface); border: 1px solid var(--graph-line); border-radius: 8px;
    box-shadow: 0 8px 24px rgb(0 0 0 / 32%);
  }
  .filter-fields.expanded { display: grid; }
  .filter-fields select { min-width: 0; width: 100%; }
}
@media (max-width: 560px) {
  .lineage-bar { flex-wrap: wrap; }
  .lineage-search { order: 1; flex: 1 0 100%; }
}
@media (min-width: 1000px) {
  .graph-workspace { grid-template-columns: minmax(0, 1fr) 0px; }
  .graph-workspace:not(.resizing) { transition: grid-template-columns 240ms ease; }
  .graph-workspace.with-details { grid-template-columns: minmax(0, 1fr) var(--inspector-width); }
  .graph-workspace :deep(.panel-side) { grid-column: 2; grid-row: 1; }
  .inspector-resizer {
    position: absolute; display: grid; place-items: center; z-index: 3; top: 0; bottom: 0;
    right: calc(var(--inspector-width) - 7px); width: 15px; cursor: col-resize; touch-action: none;
  }
  .inspector-resizer span {
    color: var(--graph-muted); background: var(--graph-surface); border: 1px solid var(--graph-line);
    border-radius: 4px; line-height: 1; padding: .3rem .05rem; pointer-events: none;
  }
  .inspector-resizer:focus-visible { outline: none; }
  .inspector-resizer:focus-visible span, .inspector-resizer:hover span {
    color: var(--graph-accent); border-color: var(--graph-accent);
  }
}
@media (max-width: 999px) {
  .graph-workspace.with-details { --dock-height: 44%; }
  .graph-main { height: calc(100% - var(--dock-height)); }
  .graph-workspace :deep(.panel-side) {
    position: absolute; inset: auto 0 0; z-index: 2; height: 44%;
    box-shadow: 0 -8px 24px rgb(0 0 0 / 32%);
  }
  .inspector-enter-from, .inspector-leave-to { transform: translateY(12px); }
}
@media (prefers-reduced-motion: reduce) {
  .graph-workspace, .inspector-enter-active, .inspector-leave-active {
    transition: none !important;
  }
}
</style>
