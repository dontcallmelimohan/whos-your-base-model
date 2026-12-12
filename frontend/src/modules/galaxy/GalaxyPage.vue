<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { ApiError, errorText } from '@/shared/api'
import { formatNumber } from '@/shared/format'
import { useActiveSnapshotId } from '@/shared/snapshots'
import { theme } from '@/shared/theme'

import {
  clusterLabel, fetchClusters, fetchGalaxy, fetchPoint, fetchPositions, POINT_STYLES, searchGalaxy,
  type GalaxyCluster, type GalaxyMeta, type GalaxyPoint, type PointKind,
} from './api'
import { createRenderer } from './renderer'
import { mapPalette } from './palette'

const route = useRoute()
const snapshotId = useActiveSnapshotId()
const linkedModel = computed(() => route.name === 'galaxy' && typeof route.query.model === 'string' ? route.query.model : '')
const canvas = ref<HTMLCanvasElement>()
const overlay = ref<HTMLCanvasElement>()
const meta = ref<GalaxyMeta>()
const mapReady = ref<GalaxyMeta>()
const clusters = ref<GalaxyCluster[]>([])
const clusterName = ref('')
const pointKind = ref<PointKind | ''>('')
const visibleCount = ref(0)
const hasFilter = computed(() => !!(clusterName.value || pointKind.value))
const selected = ref<GalaxyPoint>()
const query = ref('')
const results = ref<GalaxyPoint[] | null>(null)
const loading = ref(false)
const searching = ref(false)
const loadError = ref('')
const actionError = ref('')
const reload = ref(0)
const dragging = ref(false)
const tooltip = ref<{ modelId: string; x: number; y: number }>()
const label = (kind: GalaxyPoint['kind']) => POINT_STYLES.find(style => style.kind === kind)?.label
let renderer: ReturnType<typeof createRenderer> | undefined
let action = 0
let hoverRequest = 0
let hoverTimer: number | undefined
const pointCache = new Map<number, GalaxyPoint>()
let pointer: { id: number; x: number; y: number } | null = null

watch([snapshotId, reload], async ([id], _, cleanup) => {
  if (!id) return
  const request = new AbortController()
  cleanup(() => request.abort())
  renderer?.destroy()
  renderer = undefined
  mapReady.value = undefined
  clearHover()
  pointCache.clear()
  pointer = null
  dragging.value = false
  action++
  loading.value = true
  searching.value = false
  meta.value = selected.value = undefined
  clusters.value = []
  clusterName.value = pointKind.value = ''
  visibleCount.value = 0
  results.value = null
  loadError.value = actionError.value = ''
  try {
    const info = await fetchGalaxy(id, request.signal)
    if (request.signal.aborted) return
    meta.value = info
    if (!info.n) return
    const [data, clusterResult] = await Promise.all([
      fetchPositions(info, request.signal), fetchClusters(info, request.signal),
    ])
    if (request.signal.aborted) return
    clusters.value = clusterResult.items
    visibleCount.value = info.n
    await nextTick()
    if (!request.signal.aborted && canvas.value && overlay.value) {
      renderer = createRenderer(canvas.value, overlay.value, info, data, theme.value)
      mapReady.value = info
    }
  } catch (error) {
    if (request.signal.aborted) return
    loadError.value = errorText(error)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}, { immediate: true })

onBeforeUnmount(() => {
  action++
  clearHover()
  renderer?.destroy()
})

watch(theme, next => renderer?.setTheme(next))

watch([clusterName, pointKind], ([group, kind]) => {
  action++
  clearHover()
  searching.value = false
  results.value = null
  actionError.value = ''
  if (selected.value && ((group && selected.value.cluster !== group) || (kind && selected.value.kind !== kind))) {
    select()
  }
  const cluster = clusters.value.find(item => item.name === group)
  visibleCount.value = renderer?.filter(cluster, kind) ?? cluster?.count ?? meta.value?.n ?? 0
})

function resetFilters() {
  clusterName.value = pointKind.value = ''
}

function select(point?: GalaxyPoint, focus = false) {
  selected.value = point
  renderer?.select(point?.point_index ?? null)
  if (point && focus) renderer?.focus(point.point_index)
}

watch([linkedModel, mapReady], async ([modelId, info], [previousModel], onCleanup) => {
  if (!modelId) {
    if (previousModel && route.name === 'galaxy') {
      action++
      searching.value = false
      actionError.value = ''
      query.value = ''
      select()
    }
    return
  }
  query.value = modelId
  if (!info) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  resetFilters()
  await nextTick()
  if (controller.signal.aborted) return
  const request = ++action
  searching.value = true
  actionError.value = ''
  results.value = null
  select()
  try {
    const point = await fetchPoint(info, modelId, controller.signal)
    if (request !== action || controller.signal.aborted) return
    pointCache.set(point.point_index, point)
    select(point, true)
  } catch (err) {
    if (request !== action || controller.signal.aborted) return
    actionError.value = err instanceof ApiError && err.code === 'not_found'
      ? `${modelId} is outside this snapshot’s map layout.` : errorText(err)
  } finally {
    if (request === action && !controller.signal.aborted) searching.value = false
  }
}, { immediate: true })

function choose(point: GalaxyPoint) {
  action++
  searching.value = false
  actionError.value = ''
  select(point, true)
}

async function search() {
  const info = meta.value, term = query.value.trim()
  if (!info || !term) return
  const request = ++action
  searching.value = true
  actionError.value = ''
  try {
    const { items } = await searchGalaxy(info, term, clusterName.value, pointKind.value)
    if (request !== action) return
    for (const point of items) pointCache.set(point.point_index, point)
    results.value = items
    if (items.length === 1 || items[0]?.model_id.toLowerCase() === term.toLowerCase()) {
      select(items[0], true)
    }
  } catch (error) {
    if (request === action) actionError.value = errorText(error)
  } finally {
    if (request === action) searching.value = false
  }
}

async function lookupPoint(info: GalaxyMeta, index: number) {
  const cached = pointCache.get(index)
  if (cached) return cached
  const point = await fetchPoint(info, index)
  if (meta.value?.generation === info.generation) pointCache.set(index, point)
  return point
}

async function pick(x: number, y: number) {
  const info = meta.value, index = renderer?.pick(x, y)
  if (!info || index === undefined) return
  const request = ++action
  searching.value = false
  actionError.value = ''
  if (index === null) {
    select()
    return
  }
  try {
    const point = await lookupPoint(info, index)
    if (request === action) select(point)
  } catch (error) {
    if (request === action) actionError.value = errorText(error)
  }
}

function clearHover() {
  hoverRequest++
  window.clearTimeout(hoverTimer)
  tooltip.value = undefined
}

function hover(event: PointerEvent) {
  const info = meta.value, bounds = canvas.value?.getBoundingClientRect()
  if (!renderer || !info || !bounds || event.pointerType !== 'mouse') return
  clearHover()
  const request = hoverRequest
  const x = event.clientX - bounds.left, y = event.clientY - bounds.top
  hoverTimer = window.setTimeout(async () => {
    const index = renderer?.pick(x, y)
    if (index == null) return
    try {
      const point = await lookupPoint(info, index)
      if (request !== hoverRequest) return
      tooltip.value = {
        modelId: point.model_id,
        x: Math.max(8, Math.min(x + 12, bounds.width - 248)),
        y: y > bounds.height - 54 ? y - 40 : y + 12,
      }
    } catch {
      // Hover is optional; clicking the point surfaces lookup errors.
    }
  }, 140)
}

function startDrag(event: PointerEvent) {
  if (!renderer || event.button !== 0 || pointer) return
  clearHover()
  pointer = { id: event.pointerId, x: event.clientX, y: event.clientY }
  canvas.value?.setPointerCapture(event.pointerId)
}

function move(event: PointerEvent) {
  if (!pointer) {
    hover(event)
    return
  }
  if (pointer.id !== event.pointerId) return
  const dx = event.clientX - pointer.x, dy = event.clientY - pointer.y
  if (!dragging.value && Math.hypot(dx, dy) < 4) return
  dragging.value = true
  renderer?.pan(dx, dy)
  pointer.x = event.clientX
  pointer.y = event.clientY
}

function endDrag(event: PointerEvent) {
  if (!pointer || pointer.id !== event.pointerId) return
  const bounds = canvas.value?.getBoundingClientRect()
  if (!dragging.value && bounds && event.type === 'pointerup') {
    void pick(event.clientX - bounds.left, event.clientY - bounds.top)
  }
  pointer = null
  dragging.value = false
}

function wheel(event: WheelEvent) {
  if (!renderer || !canvas.value) return
  clearHover()
  event.preventDefault()
  const bounds = canvas.value.getBoundingClientRect()
  const delta = event.deltaY * (event.deltaMode === 1 ? 16 : 1)
  renderer.zoom(Math.exp(-delta * 0.0015), event.clientX - bounds.left, event.clientY - bounds.top)
}

function scaleBy(factor: number) { clearHover(); renderer?.zoom(factor) }
function fitAll() { clearHover(); renderer?.fit() }
</script>

<template>
  <section class="galaxy-page">
    <div class="page-head galaxy-head">
      <div>
        <h1>Ecosystem Map</h1>
        <p class="lede">Explore the declared lineage graph by model family.</p>
      </div>
    </div>

    <div class="galaxy-layout">
      <div class="map" :style="{ backgroundColor: mapPalette[theme].background }">
        <div v-show="meta?.n" class="stage">
          <canvas ref="canvas" aria-label="Declared model lineage map" role="img" :class="{ dragging }"
            @pointerdown="startDrag" @pointermove="move" @pointerup="endDrag"
            @pointercancel="endDrag" @lostpointercapture="endDrag" @pointerleave="clearHover" @wheel="wheel" />
          <canvas ref="overlay" class="map-labels" aria-hidden="true" />
          <div v-if="tooltip" class="point-tooltip" role="tooltip" :style="{ left: `${tooltip.x}px`, top: `${tooltip.y}px` }">
            {{ tooltip.modelId }}
          </div>
        </div>
        <div v-if="loading || loadError || !meta?.n" class="map-state">
          <p v-if="loading" role="status">Loading layout…</p>
          <template v-else-if="loadError">
            <p role="alert">{{ loadError }}</p>
            <div class="row">
              <button v-if="snapshotId" class="ghost" @click="reload++">Reload</button>
            </div>
          </template>
          <p v-else>{{ snapshotId ? "No declared edges to display." : "No active snapshot. Import a dataset to continue." }}</p>
        </div>
        <div v-if="meta?.n && !loadError" class="row map-zoom">
          <button type="button" aria-label="Zoom in" @click="scaleBy(1.35)">+</button>
          <button type="button" aria-label="Zoom out" @click="scaleBy(1 / 1.35)">−</button>
          <button type="button" @click="fitAll">Fit map</button>
        </div>
        <p v-if="hasFilter && !visibleCount && !loadError" class="map-empty" role="status">No models match these filters.</p>
      </div>

      <aside class="galaxy-sidebar">
        <div class="galaxy-stats" v-if="meta">
          <strong>{{ formatNumber(meta.n) }} models</strong>
          <div class="small muted">{{ formatNumber(meta.family_count) }} clusters · Declared · {{ meta.snapshot_date }}</div>
          <div v-if="hasFilter" class="small" role="status">Showing {{ formatNumber(visibleCount) }} of {{ formatNumber(meta.n) }} models</div>
          <p v-if="meta.n < meta.connected_total" class="small muted">Showing {{ formatNumber(meta.n) }} of {{ formatNumber(meta.connected_total) }} connected models, prioritized by downloads.</p>
        </div>
        <div v-if="meta?.n && !loading" class="galaxy-filters">
          <label for="galaxy-cluster">Model family</label>
          <select id="galaxy-cluster" v-model="clusterName">
            <option value="">All families</option>
            <option v-for="cluster in clusters" :key="cluster.name" :value="cluster.name">{{ clusterLabel(cluster.name) }} ({{ formatNumber(cluster.count) }})</option>
          </select>
          <div class="point-legend" role="group" aria-label="Filter by relation type">
            <button type="button" :aria-pressed="!pointKind" @click="pointKind = ''">All types</button>
            <button v-for="style in POINT_STYLES" :key="style.kind" type="button"
              :aria-pressed="pointKind === style.kind" @click="pointKind = style.kind">
              <span :style="{ backgroundColor: style.color[theme] }" aria-hidden="true" />{{ style.label }}
            </button>
          </div>
          <button v-if="hasFilter" class="clear-filter ghost" type="button" @click="resetFilters">Clear filters</button>
        </div>
        <form class="galaxy-search" @submit.prevent="search">
          <label for="galaxy-search">Search models</label>
          <div class="row search-row">
            <input id="galaxy-search" type="search" v-model="query" maxlength="200" placeholder="Model ID or keyword" :disabled="!meta?.n" />
            <button :disabled="!meta?.n || !query.trim() || searching">Search</button>
          </div>
        </form>
        <p v-if="actionError" class="small" role="alert">{{ actionError }}</p>
        <template v-if="results">
          <p v-if="!results.length" class="small muted" role="status">No matching models.</p>
          <ul v-else class="search-results" aria-label="Model search results">
            <li v-for="point in results" :key="point.point_index">
              <button class="ghost" @click="choose(point)">{{ point.model_id }}</button>
            </li>
          </ul>
        </template>
        <article v-if="selected && meta" class="point-card" aria-live="polite">
          <h2>Selected model</h2>
          <strong>{{ selected.model_id }}</strong>
          <p class="small muted">{{ label(selected.kind) }} · {{ clusterLabel(selected.cluster) }}</p>
          <dl>
            <dt>Downloads</dt><dd>{{ formatNumber(selected.downloads) }}</dd>
            <dt>Direct descendants in layout</dt><dd>{{ formatNumber(selected.direct_downstream) }}</dd>
          </dl>
          <RouterLink :to="{ name: 'lineage', query: { model: selected.model_id, snapshot: meta.snapshot_id, view: 'declared' } }">View lineage</RouterLink>
        </article>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.galaxy-head { margin-bottom: 20px; align-items: end; }
.galaxy-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(230px, 290px); gap: 16px; }
.map { position: relative; min-height: clamp(380px, 64vh, 840px); border-radius: var(--radius); overflow: hidden; }
.stage, canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
canvas { cursor: grab; touch-action: none; }
canvas.dragging { cursor: grabbing; }
.map-labels { pointer-events: none; }
.point-tooltip, .map-empty { position: absolute; padding: 5px 9px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--bg); color: var(--fg); font-size: 12px; }
.point-tooltip { pointer-events: none; max-width: min(15rem, calc(100% - 16px)); overflow-wrap: anywhere; }
.map-empty { top: 12px; left: 12px; margin: 0; }
.map-state { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; padding: 18px; text-align: center; color: var(--fg); }
.map-state code { max-width: 100%; overflow-wrap: anywhere; color: var(--fg); }
.map-zoom { position: absolute; left: 12px; bottom: 12px; }
.map-zoom button { color: var(--fg); border-color: var(--line); background: var(--bg); min-width: 36px; }
.galaxy-sidebar { min-width: 0; display: flex; flex-direction: column; gap: 15px; }
.galaxy-stats, .point-card { padding: 13px; border: 1px solid var(--line); border-radius: var(--radius); overflow-wrap: anywhere; }
.galaxy-stats strong { display: block; margin-bottom: 3px; }
.galaxy-stats p { margin: 8px 0 0; }
.galaxy-search, .galaxy-filters { display: grid; gap: 7px; font-size: 13px; }
.galaxy-filters select { width: 100%; min-width: 0; }
.clear-filter { justify-self: start; }
.search-row { flex-wrap: nowrap; }
.search-row input { min-width: 0; flex: 1; }
.search-results, .point-legend { list-style: none; padding: 0; margin: 0; }
.search-results { display: grid; gap: 4px; max-height: 200px; overflow: auto; }
.search-results button { width: 100%; text-align: left; overflow-wrap: anywhere; }
.point-card h2 { margin-bottom: 6px; }
.point-card p { margin: 5px 0; }
.point-card dl { display: grid; grid-template-columns: 1fr auto; gap: 2px 8px; font-size: 13px; margin: 8px 0; }
.point-card dd { margin: 0; }
.point-legend { display: flex; flex-wrap: wrap; gap: 5px; }
.point-legend button { display: inline-flex; align-items: center; gap: 5px; padding: 4px 7px; background: var(--bg); color: var(--muted); border-color: var(--line); font-size: 12px; }
.point-legend button[aria-pressed="true"] { color: var(--accent-ink); background: var(--card); border-color: var(--accent-ink); }
.point-legend span { width: 8px; height: 8px; border-radius: 50%; }
@media (max-width: 760px) {
  .galaxy-head { display: grid; gap: 12px; }
  .galaxy-layout { grid-template-columns: minmax(0, 1fr); }
  .map { min-height: min(58vh, 440px); }
}
</style>
