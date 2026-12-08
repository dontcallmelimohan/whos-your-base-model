<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError, api, errorText } from '@/shared/api'
import type { ItemList, Snapshot } from '@/shared/types'

import { fetchGalaxy, fetchPoint, fetchPositions, POINT_STYLES, searchGalaxy, type GalaxyMeta, type GalaxyPoint } from './api'
import { createRenderer } from './renderer'

const route = useRoute()
const router = useRouter()
const snapshots = ref<Snapshot[]>([])
const snapshotId = computed({
  get: () => typeof route.query.snapshot === 'string' ? route.query.snapshot : snapshots.value[0]?.id ?? '',
  set: (snapshot: string) => { void router.replace({ name: 'galaxy', query: { snapshot } }) },
})
const canvas = ref<HTMLCanvasElement>()
const overlay = ref<HTMLCanvasElement>()
const meta = ref<GalaxyMeta>()
const selected = ref<GalaxyPoint>()
const query = ref('')
const results = ref<GalaxyPoint[] | null>(null)
const loading = ref(true)
const searching = ref(false)
const loadError = ref('')
const actionError = ref('')
const missing = ref(false)
const reload = ref(0)
const dragging = ref(false)
const label = (kind: GalaxyPoint['kind']) => POINT_STYLES.find(style => style.kind === kind)?.label
let renderer: ReturnType<typeof createRenderer> | undefined
let action = 0
let pointer: { id: number; x: number; y: number } | null = null

onMounted(async () => {
  try {
    const { items } = await api<ItemList<Snapshot>>('/api/snapshots')
    snapshots.value = items
    if (!items.length && !snapshotId.value) {
      loading.value = false
      loadError.value = '暂无快照，请先在数据管理中导入模型数据。'
    }
  } catch (error) {
    loading.value = false
    loadError.value = errorText(error)
  }
})

watch([snapshotId, reload], async ([id], _, cleanup) => {
  if (!id) return
  const request = new AbortController()
  cleanup(() => request.abort())
  renderer?.destroy()
  renderer = undefined
  action++
  loading.value = true
  searching.value = false
  missing.value = false
  meta.value = selected.value = undefined
  results.value = null
  loadError.value = actionError.value = ''
  try {
    const info = await fetchGalaxy(id, request.signal)
    if (request.signal.aborted) return
    meta.value = info
    if (!info.n) return
    const data = await fetchPositions(info, request.signal)
    await nextTick()
    if (!request.signal.aborted && canvas.value && overlay.value) {
      renderer = createRenderer(canvas.value, overlay.value, info, data)
    }
  } catch (error) {
    if (request.signal.aborted) return
    missing.value = error instanceof ApiError && error.code === 'data_not_ready'
    loadError.value = errorText(error)
  } finally {
    if (!request.signal.aborted) loading.value = false
  }
}, { immediate: true })

onBeforeUnmount(() => {
  action++
  renderer?.destroy()
})

function select(point?: GalaxyPoint, focus = false) {
  selected.value = point
  renderer?.select(point?.point_index ?? null)
  if (point && focus) renderer?.focus(point.point_index)
}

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
    const { items } = await searchGalaxy(info, term)
    if (request !== action) return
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
    const point = await fetchPoint(info, index)
    if (request === action) select(point)
  } catch (error) {
    if (request === action) actionError.value = errorText(error)
  }
}

function startDrag(event: PointerEvent) {
  if (!renderer || event.button !== 0 || pointer) return
  pointer = { id: event.pointerId, x: event.clientX, y: event.clientY }
  canvas.value?.setPointerCapture(event.pointerId)
}

function move(event: PointerEvent) {
  if (!pointer || pointer.id !== event.pointerId) return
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
  event.preventDefault()
  const bounds = canvas.value.getBoundingClientRect()
  const delta = event.deltaY * (event.deltaMode === 1 ? 16 : 1)
  renderer.zoom(Math.exp(-delta * 0.0015), event.clientX - bounds.left, event.clientY - bounds.top)
}

function scaleBy(factor: number) { renderer?.zoom(factor) }
function fitAll() { renderer?.fit() }
</script>

<template>
  <section class="galaxy-page">
    <div class="page-head galaxy-head">
      <div>
        <h1>模型星系</h1>
        <p class="lede">按家族查看模型谱系。点选模型可打开同快照的局部图。</p>
      </div>
      <label class="snapshot-field">数据快照
        <select v-model="snapshotId" :disabled="!snapshots.length">
          <option v-for="snapshot in snapshots" :key="snapshot.id" :value="snapshot.id">{{ snapshot.id }}</option>
        </select>
      </label>
    </div>

    <div class="galaxy-layout">
      <div class="map">
        <div v-show="meta?.n" class="stage">
          <canvas ref="canvas" aria-label="模型谱系点云" role="img" :class="{ dragging }"
            @pointerdown="startDrag" @pointermove="move" @pointerup="endDrag"
            @pointercancel="endDrag" @lostpointercapture="endDrag" @wheel="wheel" />
          <canvas ref="overlay" class="map-labels" aria-hidden="true" />
        </div>
        <div v-if="loading || loadError || !meta?.n" class="map-state">
          <p v-if="loading" role="status">正在读取点云…</p>
          <template v-else-if="loadError">
            <p role="alert">{{ loadError }}</p>
            <code v-if="missing">python -m scripts.build_galaxy --snapshot &lt;快照 ID&gt;</code>
            <p v-if="missing" class="small">在 backend 目录生成后，重新加载此快照。</p>
            <button v-if="snapshotId" class="ghost" @click="reload++">重新加载</button>
          </template>
          <p v-else>此快照没有可展示的声明关系。</p>
        </div>
        <div v-if="meta?.n && !loadError" class="row map-zoom">
          <button type="button" aria-label="放大" @click="scaleBy(1.35)">+</button>
          <button type="button" aria-label="缩小" @click="scaleBy(1 / 1.35)">−</button>
          <button type="button" @click="fitAll">全图</button>
        </div>
      </div>

      <aside class="galaxy-sidebar">
        <div class="galaxy-stats" v-if="meta">
          <strong>{{ meta.n.toLocaleString() }} 个模型</strong>
          <div class="small muted">{{ meta.family_count.toLocaleString() }} 个分组 · 声明图 · {{ meta.snapshot_date }}</div>
          <p v-if="meta.n < meta.connected_total" class="small muted">快照共 {{ meta.connected_total.toLocaleString() }} 个有关系的模型。大图优先展示下载量较高且保有连边的模型。</p>
        </div>
        <form class="galaxy-search" @submit.prevent="search">
          <label for="galaxy-search">搜索模型</label>
          <div class="row search-row">
            <input id="galaxy-search" type="search" v-model="query" maxlength="200" placeholder="模型 ID 或关键词" :disabled="!meta?.n" />
            <button :disabled="!meta?.n || !query.trim() || searching">搜索</button>
          </div>
        </form>
        <p v-if="actionError" class="small" role="alert">{{ actionError }}</p>
        <template v-if="results">
          <p v-if="!results.length" class="small muted" role="status">点云中没有匹配的模型。</p>
          <ul v-else class="search-results" aria-label="模型搜索结果">
            <li v-for="point in results" :key="point.point_index">
              <button class="ghost" @click="choose(point)">{{ point.model_id }}</button>
            </li>
          </ul>
        </template>
        <article v-if="selected && meta" class="point-card" aria-live="polite">
          <h2>选中模型</h2>
          <strong>{{ selected.model_id }}</strong>
          <p class="small muted">{{ label(selected.kind) }} · {{ selected.cluster }}</p>
          <dl>
            <dt>下载量</dt><dd>{{ selected.downloads?.toLocaleString() ?? '—' }}</dd>
            <dt>图内直接下游</dt><dd>{{ selected.direct_downstream.toLocaleString() }}</dd>
          </dl>
          <RouterLink :to="{ name: 'lineage', query: { model: selected.model_id, snapshot: meta.snapshot_id, view: 'declared' } }">打开局部谱系 →</RouterLink>
        </article>
        <ul class="point-legend" aria-label="点颜色图例">
          <li v-for="style in POINT_STYLES" :key="style.kind">
            <span :style="{ backgroundColor: style.color }" aria-hidden="true" />{{ style.label }}
          </li>
        </ul>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.galaxy-head { margin-bottom: 20px; align-items: end; }
.snapshot-field { display: grid; gap: 5px; min-width: 0; max-width: 100%; font-size: 13px; }
.snapshot-field select { width: 100%; }
.galaxy-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(230px, 290px); gap: 16px; }
.map { position: relative; min-height: clamp(380px, 64vh, 840px); background: #070a12; border-radius: var(--radius); overflow: hidden; }
.stage, canvas { position: absolute; inset: 0; width: 100%; height: 100%; }
canvas { cursor: grab; touch-action: none; }
canvas.dragging { cursor: grabbing; }
.map-labels { pointer-events: none; }
.map-state { position: absolute; inset: 0; display: grid; place-content: center; justify-items: center; padding: 18px; text-align: center; color: #edf1ff; }
.map-state code { max-width: 100%; overflow-wrap: anywhere; color: var(--fg); }
.map-zoom { position: absolute; left: 12px; bottom: 12px; }
.map-zoom button { color: #edf1ff; border-color: #4b5a78; background: #161f34; min-width: 36px; }
.galaxy-sidebar { min-width: 0; display: flex; flex-direction: column; gap: 15px; }
.galaxy-stats, .point-card { padding: 13px; border: 1px solid var(--line); border-radius: var(--radius); overflow-wrap: anywhere; }
.galaxy-stats strong { display: block; margin-bottom: 3px; }
.galaxy-stats p { margin: 8px 0 0; }
.galaxy-search { display: grid; gap: 5px; font-size: 13px; }
.search-row { flex-wrap: nowrap; }
.search-row input { min-width: 0; flex: 1; }
.search-results, .point-legend { list-style: none; padding: 0; margin: 0; }
.search-results { display: grid; gap: 4px; max-height: 200px; overflow: auto; }
.search-results button { width: 100%; text-align: left; overflow-wrap: anywhere; }
.point-card h2 { margin-bottom: 6px; }
.point-card p { margin: 5px 0; }
.point-card dl { display: grid; grid-template-columns: 1fr auto; gap: 2px 8px; font-size: 13px; margin: 8px 0; }
.point-card dd { margin: 0; }
.point-legend { display: flex; flex-wrap: wrap; gap: 5px 12px; font-size: 12px; color: var(--muted); }
.point-legend li { display: inline-flex; align-items: center; gap: 5px; }
.point-legend span { width: 8px; height: 8px; border-radius: 50%; }
@media (max-width: 760px) {
  .galaxy-head { display: grid; gap: 12px; }
  .galaxy-layout { grid-template-columns: minmax(0, 1fr); }
  .map { min-height: min(58vh, 440px); }
}
</style>
