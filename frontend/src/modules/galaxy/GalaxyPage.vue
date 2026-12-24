<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'

import { ApiError, errorText } from '@/shared/api'
import { formatNumber } from '@/shared/format'
import { useActiveSnapshotId } from '@/shared/snapshots'
import { theme } from '@/shared/theme'
import ThemeToggle from '@/shared/ThemeToggle.vue'

import {
  clusterLabel, fetchClusters, fetchGalaxy, fetchPoint, fetchPositions, POINT_STYLES, searchGalaxy,
  type GalaxyCluster, type GalaxyMeta, type GalaxyPoint, type PointKind,
} from './api'
import { createRenderer } from './renderer'
import { mapPalette } from './palette'

const route = useRoute()
const workspace = ref<HTMLElement>()
const panelOpen = ref(false)
const clean = ref(false)
const fullscreenAvailable = ref(document.fullscreenEnabled)
const fullscreen = ref(false)

function updateFullscreen() {
  fullscreen.value = document.fullscreenElement === workspace.value
}

async function toggleFullscreen() {
  try {
    if (fullscreen.value) await document.exitFullscreen()
    else await workspace.value?.requestFullscreen()
  } catch {
    // Embedded browsers can block native fullscreen. The map still fills the viewport.
    fullscreenAvailable.value = false
  }
}

function toggleControls() {
  clearHover()
  clean.value = !clean.value
}

function shortcuts(event: KeyboardEvent) {
  if (event.defaultPrevented || event.repeat || event.metaKey || event.altKey || event.ctrlKey || event.isComposing) return
  if (event.key === 'Escape') {
    if (clean.value) clean.value = false
    else panelOpen.value = false
    return
  }
  if (event.target instanceof HTMLElement && event.target.closest('input, textarea, select, [contenteditable]')) return
  if (event.key.toLowerCase() === 'h') toggleControls()
  if (event.key.toLowerCase() === 'f' && fullscreenAvailable.value) void toggleFullscreen()
}

onMounted(() => {
  document.addEventListener('fullscreenchange', updateFullscreen)
  window.addEventListener('keydown', shortcuts)
})

const snapshotId = useActiveSnapshotId()
const linkedModel = computed(() => route.name === 'galaxy' && typeof route.query.model === 'string' ? route.query.model : '')
const canvas = ref<HTMLCanvasElement>()
const overlay = ref<HTMLCanvasElement>()
const meta = ref<GalaxyMeta>()
const mapReady = ref<GalaxyMeta>()
const clusters = shallowRef<GalaxyCluster[]>([])
const clusterName = ref('')
const familySearch = ref('')
const matchingClusters = computed(() => {
  const term = familySearch.value.trim().toLowerCase()
  return term ? clusters.value.filter(c => clusterLabel(c.name).toLowerCase().includes(term)) : clusters.value
})
const options = computed(() => {
  const subset = matchingClusters.value.slice(0, 80)
  const selected = clusters.value.find(c => c.name === clusterName.value)
  if (selected && !subset.includes(selected)) subset.unshift(selected)
  return subset
})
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
  familySearch.value = ''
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
  document.removeEventListener('fullscreenchange', updateFullscreen)
  window.removeEventListener('keydown', shortcuts)
  action++
  clearHover()
  renderer?.destroy()
})

watch(actionError, message => { if (message) panelOpen.value = true })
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
  familySearch.value = ''
  clusterName.value = pointKind.value = ''
}

function select(point?: GalaxyPoint, focus = false) {
  selected.value = point
  if (point) panelOpen.value = true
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
  if (clean.value) return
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
    if (clean.value) clean.value = false
    else void pick(event.clientX - bounds.left, event.clientY - bounds.top)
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
  <section ref="workspace" class="galaxy-page" aria-label="Ecosystem Map" :class="{ clean }">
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
        <div v-if="!clean && meta?.n && !loadError" class="map-tools map-zoom">
          <button type="button" aria-label="Zoom in" @click="scaleBy(1.35)">+</button>
          <button type="button" aria-label="Zoom out" @click="scaleBy(1 / 1.35)">−</button>
          <button type="button" @click="fitAll">Fit map</button>
        </div>
        <p v-if="!clean && hasFilter && !visibleCount && !loadError" class="map-empty" role="status">No models match these filters.</p>
      </div>

      <template v-if="!clean">
        <div class="map-tools map-back">
          <RouterLink :to="{ name: 'catalog', query: { snapshot: snapshotId } }" aria-label="Back to ecosystem">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H4m7-7-7 7 7 7"/></svg>
            <span>Ecosystem</span>
          </RouterLink>
        </div>
        <div class="map-tools map-actions">
          <button type="button" aria-controls="map-panel" :aria-expanded="panelOpen"
            :class="{ active: panelOpen || hasFilter }" aria-label="Search and filters" @click="panelOpen = !panelOpen">
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10" cy="10" r="6.7"/><path d="m15 15 6 6"/></svg>
            <span>Search &amp; filters</span>
          </button>
          <ThemeToggle />
          <button type="button" title="Hide controls (H) · Click the map to restore" aria-label="Hide controls"
            aria-keyshortcuts="H" @click="toggleControls">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18M9 5.5a11 11 0 0 1 3-.5c6 0 10 7 10 7a21 21 0 0 1-3 4M6 7C3 9 2 12 2 12s4 7 10 7c2 0 3.3-.4 5-1.3M10 10a3 3 0 0 0 4 4"/></svg>
          </button>
          <button v-if="fullscreenAvailable" type="button" :title="fullscreen ? 'Exit fullscreen (F)' : 'Fullscreen (F)'"
            :aria-label="fullscreen ? 'Exit fullscreen' : 'Fullscreen'" aria-keyshortcuts="F" @click="toggleFullscreen">
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path v-if="fullscreen" d="M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6"/>
              <path v-else d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6"/>
            </svg>
          </button>
        </div>
      </template>
      <aside v-show="panelOpen && !clean" id="map-panel" class="galaxy-sidebar" aria-label="Search and filters">
        <div class="panel-heading">
          <strong>Ecosystem Map</strong>
          <button type="button" class="ghost" aria-label="Close panel" @click="panelOpen = false">×</button>
        </div>
        <div class="galaxy-stats" v-if="meta">
          <strong>{{ formatNumber(meta.n) }} models</strong>
          <div class="small muted">{{ formatNumber(meta.family_count) }} clusters · Declared · {{ meta.snapshot_date }}</div>
          <div v-if="hasFilter" class="small" role="status">Showing {{ formatNumber(visibleCount) }} of {{ formatNumber(meta.n) }} models</div>
          <p v-if="meta.n < meta.connected_total" class="small muted">Map coverage {{ (100 * meta.n / meta.connected_total).toFixed(1) }}% of {{ formatNumber(meta.connected_total) }} connected models. Sampled by downloads and linked pairs. Lineage uses the full snapshot.</p>
        </div>
        <div v-if="meta?.n && !loading" class="galaxy-filters">
          <label for="galaxy-cluster">Model family</label>
          <input v-if="clusters.length > 80" v-model="familySearch" type="search"
            aria-label="Find a family" placeholder="Filter family names" />
          <select id="galaxy-cluster" v-model="clusterName">
            <option value="">All families</option>
            <option v-for="cluster in options" :key="cluster.name" :value="cluster.name">{{ clusterLabel(cluster.name) }} ({{ formatNumber(cluster.count) }})</option>
          </select>
          <small v-if="matchingClusters.length > 80" class="muted">Largest 80 of {{ formatNumber(matchingClusters.length) }} matches. Type to narrow.</small>
          <small v-else-if="!matchingClusters.length" class="muted">No matching families.</small>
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
.galaxy-page {
  position: fixed; inset: 0; overflow: hidden; isolation: isolate;
  --gutter: clamp(10px, 1.3vw, 22px);
  --glass: color-mix(in srgb, var(--bg) 93%, transparent);
}
.galaxy-layout, .map { position: absolute; inset: 0; overflow: hidden; }
.map-tools, .galaxy-sidebar {
  position: absolute; background: var(--glass); color: var(--fg);
  border: 1px solid var(--line); border-radius: 12px;
  box-shadow: 0 3px 18px #0002; backdrop-filter: blur(14px);
}
.map-tools { display: flex; align-items: center; gap: 2px; padding: 4px; }
.map-back { top: var(--gutter); left: var(--gutter); }
.map-actions { top: var(--gutter); right: var(--gutter); }
.map-zoom { bottom: var(--gutter); left: var(--gutter); }
.map-tools button, .map-tools a {
  display: inline-flex; align-items: center; justify-content: center; gap: 8px;
  min-width: 36px; height: 36px; border: none; color: inherit; background: transparent;
  border-radius: 8px; padding: 0 9px; text-decoration: none; font-size: 13px; font-weight: 550;
}
.map-tools button:hover, .map-tools a:hover, .map-tools .active { background: var(--line-soft); color: var(--accent-ink); }
.map-tools svg { width: 18px; height: 18px; stroke: currentColor; fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.map-zoom button:nth-child(-n+2) { font-size: 20px; }
.clean .stage canvas { cursor: none; }
.galaxy-sidebar {
  right: var(--gutter); top: calc(var(--gutter) + 56px); width: min(335px, 100% - 2 * var(--gutter));
  max-height: calc(100% - 2 * var(--gutter) - 56px); overflow-y: auto; overscroll-behavior: contain;
  padding: 16px; display: flex; flex-direction: column; gap: 14px; box-sizing: border-box;
}
.galaxy-sidebar > * { flex: none; }
.panel-heading { display: flex; align-items: center; justify-content: space-between; }
.panel-heading button { font-size: 20px; line-height: 1; padding: 4px 8px; }
.stage, canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
canvas { cursor: grab; touch-action: none; }
canvas.dragging { cursor: grabbing; }
.map-labels { pointer-events: none; }
.point-tooltip, .map-empty { position: absolute; padding: 5px 9px; border: 1px solid var(--line); border-radius: var(--radius); background: var(--bg); color: var(--fg); font-size: 12px; }
.point-tooltip { pointer-events: none; max-width: min(15rem, calc(100% - 16px)); overflow-wrap: anywhere; }
.map-empty { top: 80px; left: var(--gutter); margin: 0; }
.map-state { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; padding: 18px; text-align: center; color: var(--fg); }
.map-state code { max-width: 100%; overflow-wrap: anywhere; color: var(--fg); }
.galaxy-stats, .point-card { padding: 13px; border: 1px solid var(--line); border-radius: var(--radius); overflow-wrap: anywhere; }
.galaxy-stats strong { display: block; margin-bottom: 3px; }
.galaxy-stats p { margin: 8px 0 0; }
.galaxy-search, .galaxy-filters { display: grid; gap: 7px; font-size: 13px; }
.galaxy-filters select, .galaxy-filters input { width: 100%; min-width: 0; }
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
@media (max-width: 600px) {
  .map-tools span { display: none; }
  .map-tools button, .map-tools a { padding: 0 8px; }
}
</style>
