<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { relationLabel } from '@/shared/relationLabels'

import { NODE_H, NODE_W, traceLineage, type Layout } from './layout'

const props = defineProps<{
  layout: Layout
  root: string
  selectedId: string | null
  inspecting: boolean
  pageAnchor?: string | null
  busy?: boolean
}>()

const emit = defineEmits<{
  (e: 'select-node', id: string): void
  (e: 'select-edge', id: string): void
  (e: 'reroot', id: string): void
  (e: 'clear-selection'): void
}>()

type Point = { x: number; y: number }
type CameraMode = 'focus' | 'fit' | 'manual'
type Camera = { zoom: number; offset: Point }

const MIN_ZOOM = 0.04
const MAX_ZOOM = 2.8
const READABLE_ZOOM = 0.88
const canvas = ref<SVGSVGElement>()
const viewport = ref({ width: 1, height: 1 })
const scale = ref(1)
const offset = ref<Point>({ x: 0, y: 0 })
const dragging = ref(false)
const hoveredEdge = ref<string>()
const graphId = useId()
const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
let mode: CameraMode = 'focus'
let resize: ResizeObserver | undefined
let drag: { id: number; start: Point; offset: Point } | undefined
let dragged = false
let motion: { start: number; from: Camera; to: Camera; frame: number } | undefined

const viewBox = computed(() => `0 0 ${viewport.value.width} ${viewport.value.height}`)
const transform = computed(() => `translate(${offset.value.x} ${offset.value.y}) scale(${scale.value})`)
const zoomLabel = computed(() => `${Math.round(scale.value * 100)}%`)
const gridSpacing = computed(() => Math.max(11, Math.min(26, 15 * scale.value)))
const gridOffset = computed(() => `translate(${offset.value.x % gridSpacing.value} ${offset.value.y % gridSpacing.value})`)
const roleLabels = { focal: 'Focal model', ancestor: 'Ancestor', descendant: 'Descendant', 'id-only': 'ID only', model: 'Model' }
const lit = computed(() => {
  if (!props.inspecting || !props.selectedId) return null
  const edge = props.layout.edges.find(({ id }) => id === props.selectedId)
  if (edge) return { nodes: new Set([edge.source, edge.target]), edges: new Set([edge.id]) }

  return traceLineage(props.layout.edges, props.selectedId)
})

const nodes = computed(() => props.layout.nodes.map((node) => {
  const slash = node.id.indexOf('/')
  const namespace = slash < 0 ? (node.ghost ? 'ID only' : 'Model') : node.id.slice(0, slash)
  const role = node.ghost ? 'id-only'
    : node.id === props.root ? 'focal'
    : node.level < 0 ? 'ancestor' : node.level > 0 ? 'descendant' : 'model'
  return {
    ...node,
    role,
    overviewLabel: roleLabels[role],
    namespace: shorten(namespace, 24),
    name: shorten(node.id.slice(slash + 1), 24),
  }
}))

function shorten(text: string, max: number): string {
  if (text.length <= max) return text
  return text.slice(0, max - 9) + '…' + text.slice(-8)
}

function clampZoom(value: number): number {
  return Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, value))
}

function fitScale(): number {
  const { width, height } = viewport.value
  const { bounds } = props.layout
  return clampZoom(Math.min(1.25, (width - 48) / bounds.width, (height - 112) / bounds.height))
}

function graphCenter(): Point {
  const bounds = props.layout.bounds
  return { x: bounds.x + bounds.width / 2, y: bounds.y + bounds.height / 2 }
}

function stopCamera() {
  if (motion) cancelAnimationFrame(motion.frame)
  motion = undefined
}

function moveCamera(to: Camera, duration: number) {
  stopCamera()
  if (!duration || reduceMotion.matches) {
    scale.value = to.zoom
    offset.value = to.offset
    return
  }

  const flight = { from: { zoom: scale.value, offset: offset.value }, to, start: performance.now(), frame: 0 }
  motion = flight
  function draw(time: number) {
    const fraction = Math.max(0, Math.min(1, (time - flight.start) / duration))
    const easing = 1 - (1 - fraction) ** 3
    scale.value = flight.from.zoom + (flight.to.zoom - flight.from.zoom) * easing
    offset.value = {
      x: flight.from.offset.x + (flight.to.offset.x - flight.from.offset.x) * easing,
      y: flight.from.offset.y + (flight.to.offset.y - flight.from.offset.y) * easing,
    }
    if (fraction < 1) flight.frame = requestAnimationFrame(draw)
    else motion = undefined
  }
  flight.frame = requestAnimationFrame(draw)
}

function position(point: Point, zoom: number, screen: Point = viewportCenter(), duration = 0) {
  moveCamera({ zoom, offset: { x: screen.x - zoom * point.x, y: screen.y - zoom * point.y } }, duration)
}

function viewportCenter(): Point {
  return { x: viewport.value.width / 2, y: viewport.value.height / 2 }
}

function fit(animate = false) {
  mode = 'fit'
  position(graphCenter(), fitScale(), viewportCenter(), animate ? 800 : 0)
}

function focus(animate = false) {
  mode = 'focus'
  const duration = animate ? 600 : 0
  const fitZoom = fitScale()
  if (fitZoom >= READABLE_ZOOM) {
    position(graphCenter(), fitZoom, viewportCenter(), duration)
    return
  }

  const root = props.layout.nodes.find((node) => node.id === props.root)
  if (!root) return fit(animate)
  const { width, height } = viewport.value
  const centered = width / 2 + (root.x - graphCenter().x) * READABLE_ZOOM
  const inset = Math.min(width / 2, Math.max(24 + NODE_W * READABLE_ZOOM / 2, width * 0.27))
  const nearestLeft = Math.max(...props.layout.nodes.filter((node) => node.x < root.x).map((node) => node.x), -Infinity)
  const nearestRight = Math.min(...props.layout.nodes.filter((node) => node.x > root.x).map((node) => node.x), Infinity)
  const halfCard = NODE_W * READABLE_ZOOM / 2
  const left = Number.isFinite(nearestLeft) ? Math.max(inset, 24 + halfCard + (root.x - nearestLeft) * READABLE_ZOOM) : inset
  const right = Number.isFinite(nearestRight) ? Math.min(width - inset, width - 24 - halfCard - (nearestRight - root.x) * READABLE_ZOOM) : width - inset
  const [minX, maxX] = left <= right ? [left, right] : [inset, width - inset]
  position(root, READABLE_ZOOM, { x: Math.max(minX, Math.min(maxX, centered)), y: height / 2 }, duration)
}

function measure() {
  const rect = canvas.value?.getBoundingClientRect()
  if (!rect?.width || !rect.height) return
  const old = viewport.value
  viewport.value = { width: rect.width, height: rect.height }
  if (mode === 'manual') {
    const delta = { x: (rect.width - old.width) / 2, y: (rect.height - old.height) / 2 }
    function shift(point: Point): Point { return { x: point.x + delta.x, y: point.y + delta.y } }
    offset.value = shift(offset.value)
    if (motion) {
      motion.from.offset = shift(motion.from.offset)
      motion.to.offset = shift(motion.to.offset)
    }
  } else if (mode === 'fit') fit()
  else focus()
}

watch([() => props.layout, () => props.root, () => props.pageAnchor], ([, root, anchor], [, oldRoot, oldAnchor]) => {
  if (root !== oldRoot) {
    focus(true)
  } else if (anchor && anchor !== oldAnchor) {
    const node = props.layout.nodes.find((item) => item.id === anchor)
    if (node) {
      mode = 'manual'
      position(node, Math.max(scale.value, READABLE_ZOOM), viewportCenter(), 600)
    }
  } else if (mode === 'fit') fit()
  else if (mode === 'focus') focus()
}, { flush: 'post' })

watch([() => props.selectedId, () => props.inspecting], ([id, active]) => {
  if (!id || !active) return
  const node = props.layout.nodes.find((item) => item.id === id)
  if (!node) return
  mode = 'manual'
  // Match the Explorer's selection framing while retaining our snapshot graph.
  position(node, 1.05, viewportCenter(), 1000)
}, { flush: 'post' })

function zoom(factor: number, point = viewportCenter(), animate = false) {
  mode = 'manual'
  const next = clampZoom((animate ? motion?.to.zoom ?? scale.value : scale.value) * factor)
  const ratio = next / scale.value
  moveCamera({ zoom: next, offset: {
    x: point.x + (offset.value.x - point.x) * ratio,
    y: point.y + (offset.value.y - point.y) * ratio,
  } }, animate ? 120 : 0)
}

function onWheel(event: WheelEvent) {
  if (event.deltaY === 0) return
  const rect = canvas.value?.getBoundingClientRect()
  if (!rect) return
  const delta = Math.max(-120, Math.min(120, event.deltaY * (event.deltaMode ? 24 : 1)))
  zoom(Math.exp(-delta * 0.0025), { x: event.clientX - rect.left, y: event.clientY - rect.top })
}

function onPointerDown(event: PointerEvent) {
  if (!event.isPrimary || event.button !== 0) return
  stopCamera()
  dragged = false
  drag = { id: event.pointerId, start: { x: event.clientX, y: event.clientY }, offset: offset.value }
}

function onPointerMove(event: PointerEvent) {
  if (!drag || drag.id !== event.pointerId) return
  const x = event.clientX - drag.start.x
  const y = event.clientY - drag.start.y
  if (!dragging.value && Math.hypot(x, y) < 4) return
  dragging.value = dragged = true
  mode = 'manual'
  offset.value = { x: drag.offset.x + x, y: drag.offset.y + y }
}

function onPointerEnd(event: PointerEvent) {
  if (drag?.id !== event.pointerId) return
  drag = undefined
  dragging.value = false
}

function panKey(event: KeyboardEvent) {
  const steps: Record<string, Point> = {
    ArrowUp: { x: 0, y: 60 }, ArrowDown: { x: 0, y: -60 },
    ArrowLeft: { x: 60, y: 0 }, ArrowRight: { x: -60, y: 0 },
  }
  const step = steps[event.key]
  if (!step) return
  event.preventDefault()
  stopCamera()
  mode = 'manual'
  offset.value = { x: offset.value.x + step.x, y: offset.value.y + step.y }
}

function inspect(event: MouseEvent, kind: 'node' | 'edge', id: string) {
  if (event.detail && dragged) return
  if (kind === 'node') emit('select-node', id)
  else emit('select-edge', id)
}

onMounted(() => {
  measure()
  resize = new ResizeObserver(measure)
  if (canvas.value) resize.observe(canvas.value)
  window.addEventListener('pointermove', onPointerMove)
  window.addEventListener('pointerup', onPointerEnd)
  window.addEventListener('pointercancel', onPointerEnd)
})

onBeforeUnmount(() => {
  stopCamera()
  resize?.disconnect()
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerEnd)
  window.removeEventListener('pointercancel', onPointerEnd)
})
</script>

<template>
  <div class="lineage-canvas">
    <svg ref="canvas" :viewBox="viewBox" class="lineage-svg"
      :class="{ dragging, busy, overview: scale < 0.5 }" aria-label="Interactive lineage graph" tabindex="0"
      @keydown.self="panKey" @keydown.esc.stop="emit('clear-selection')"
      @pointerdown="onPointerDown" @wheel.prevent="onWheel"
      @click.self="!dragged && emit('clear-selection')">
      <defs>
        <pattern :id="graphId + '-grid'" patternUnits="userSpaceOnUse"
          :width="gridSpacing" :height="gridSpacing" :patternTransform="gridOffset">
          <circle :cx="gridSpacing / 2" :cy="gridSpacing / 2" r="0.82" class="grid-dot" />
        </pattern>
        <marker :id="graphId + '-arrow'" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse">
          <path class="arrow-tip" d="M1 1L7 4L1 7" />
        </marker>
        <marker :id="graphId + '-active-arrow'" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse">
          <path class="arrow-tip active" d="M1 1L7 4L1 7" />
        </marker>
      </defs>
      <rect width="100%" height="100%" :fill="'url(#' + graphId + '-grid)'" pointer-events="none" />

      <g :transform="transform">
        <g v-for="edge in layout.edges" :key="edge.id" class="lineage-link"
          :class="{ selected: lit?.edges.has(edge.id), dimmed: lit && !lit.edges.has(edge.id), hovered: hoveredEdge === edge.id }"
          role="button" tabindex="0" :aria-label="edge.source + ' → ' + edge.target + ' · ' + relationLabel(edge.type)"
          :aria-pressed="inspecting && selectedId === edge.id"
          @click.stop="inspect($event, 'edge', edge.id)"
          @keydown.enter.prevent.stop="emit('select-edge', edge.id)"
          @keydown.space.prevent.stop="emit('select-edge', edge.id)"
          @pointerenter="hoveredEdge = edge.id" @pointerleave="hoveredEdge = undefined">
          <title>{{ relationLabel(edge.type) }} · {{ edge.source }} → {{ edge.target }}</title>
          <path :d="edge.path" class="edge-hit" />
          <path :d="edge.path" class="edge-stroke" :marker-end="'url(#' + graphId +
            (lit?.edges.has(edge.id) || hoveredEdge === edge.id ? '-active-arrow)' : '-arrow)')" />
          <circle :cx="edge.ports[0].x" :cy="edge.ports[0].y" r="2.7" class="edge-port" />
        </g>

        <g v-for="node in nodes" :key="node.id" class="lineage-node"
          :class="[node.role, { selected: node.id === selectedId && inspecting, dimmed: lit && !lit.nodes.has(node.id) }]"
          :transform="'translate(' + node.x + ' ' + node.y + ')'" role="button" tabindex="0"
          :aria-label="'Inspect ' + node.id"
          :aria-pressed="inspecting && selectedId === node.id"
          @click.stop="inspect($event, 'node', node.id)"
          @dblclick.stop="node.id !== root && emit('reroot', node.id)"
          @keydown.enter.prevent.stop="emit('select-node', node.id)"
          @keydown.space.prevent.stop="emit('select-node', node.id)">
          <title>{{ node.id }}</title>
          <g class="node-entry">
            <rect v-if="node.id === selectedId && inspecting" class="node-halo"
              :x="-NODE_W / 2 - 4" :y="-NODE_H / 2 - 4" :width="NODE_W + 8" :height="NODE_H + 8" :rx="NODE_H / 2 + 4" />
            <rect class="lineage-node-box" :x="-NODE_W / 2" :y="-NODE_H / 2" :width="NODE_W" :height="NODE_H" :rx="NODE_H / 2" />
            <g class="node-icon-disc" :transform="'translate(' + (-NODE_W / 2 + 28) + ' 0)'">
              <circle r="17" />
              <path v-if="node.role === 'focal'" d="M0 -7L7 0L0 7L-7 0Z M0 -2V2" />
              <path v-else-if="node.role === 'ancestor'" d="M-7 2L0 -5L7 2 M-5 6L0 1L5 6" />
              <path v-else-if="node.role === 'descendant'" d="M-6 -6V6 M-6 0H6 M3 -3L6 0L3 3" />
              <path v-else d="M-5 -5H5V5H-5Z M-2 0H2" />
            </g>
            <text class="lineage-namespace" :x="-NODE_W / 2 + 53" y="-5">{{ node.namespace }}</text>
            <text class="lineage-label" :x="-NODE_W / 2 + 53" y="14">{{ node.name }}</text>
            <text class="overview-label" aria-hidden="true" :x="-NODE_W / 2 + 53" y="7">{{ node.overviewLabel }}</text>
          </g>
        </g>
      </g>
    </svg>

    <div class="lineage-camera" role="group" aria-label="Graph zoom">
      <button type="button" aria-label="Zoom out" :disabled="scale <= MIN_ZOOM" @click="zoom(1 / 1.22, viewportCenter(), true)">−</button>
      <output aria-label="Graph zoom level">{{ zoomLabel }}</output>
      <button type="button" aria-label="Zoom in" :disabled="scale >= MAX_ZOOM" @click="zoom(1.22, viewportCenter(), true)">+</button>
      <button type="button" aria-label="Fit graph" @click="fit(true)">Fit</button>
      <button type="button" aria-label="Focus focal model" @click="focus(true)">Focus</button>
    </div>
  </div>
</template>

<style scoped>
.lineage-canvas { position: relative; width: 100%; height: 100%; min-width: 0; min-height: 0; }
.lineage-svg { display: block; width: 100%; height: 100%; touch-action: none; user-select: none; cursor: grab; }
.lineage-svg.dragging, .lineage-svg.dragging * { cursor: grabbing; }
.lineage-svg.busy { opacity: .65; }
.grid-dot { fill: var(--graph-grid); opacity: .82; }
.lineage-link, .lineage-node { cursor: pointer; }
.lineage-link { transition: opacity 1.15s ease; }
.lineage-node { transition: opacity 500ms ease; }
.lineage-link.dimmed { opacity: .12; }
.lineage-node.dimmed { opacity: .29; }
.lineage-link.hovered, .lineage-link:focus-visible,
.lineage-node:hover, .lineage-node:focus-visible { opacity: 1; }
.edge-hit, .edge-stroke { fill: none; vector-effect: non-scaling-stroke; }
.edge-hit { stroke: transparent; stroke-width: 14; pointer-events: stroke; }
.edge-stroke { stroke: var(--graph-edge); stroke-width: 1.45; pointer-events: none; transition: stroke 220ms ease, stroke-width 220ms ease; }
.edge-port { fill: var(--graph-bg); stroke: var(--graph-port); stroke-width: 1; pointer-events: none; }
.arrow-tip { fill: none; stroke: var(--graph-port); stroke-linecap: round; stroke-linejoin: round; }
.lineage-link.selected .edge-stroke,
.lineage-link.hovered .edge-stroke,
.lineage-link:focus-visible .edge-stroke { stroke: var(--graph-edge-active); stroke-width: 2.1; }
.arrow-tip.active { stroke: var(--graph-edge-active); }
.lineage-node { --node-tone: var(--graph-node-tone); outline: none; }
.lineage-node.focal { --node-tone: var(--graph-focal); }
.lineage-node.ancestor { --node-tone: var(--graph-ancestor); }
.lineage-node.descendant { --node-tone: var(--graph-descendant); }
.lineage-node.id-only { --node-tone: var(--graph-id-only); }
.node-entry { animation: node-arrive 290ms ease-out both; }
@keyframes node-arrive { from { opacity: 0; } to { opacity: 1; } }
.lineage-node-box {
  fill: var(--graph-node); stroke: color-mix(in srgb, var(--node-tone) 40%, var(--graph-line));
  stroke-width: 1; vector-effect: non-scaling-stroke;
  transition: fill 220ms ease, stroke 220ms ease, stroke-width 220ms ease;
}
.id-only .lineage-node-box { stroke-dasharray: 4 3; }
.focal .lineage-node-box { fill: var(--graph-active-bg); stroke: var(--node-tone); }
.selected .lineage-node-box,
.lineage-node:hover .lineage-node-box,
.lineage-node:focus-visible .lineage-node-box {
  fill: color-mix(in srgb, var(--node-tone) 14%, var(--graph-node));
  stroke: var(--node-tone); stroke-width: 1.65;
}
.node-halo {
  fill: none; stroke: var(--node-tone); stroke-width: 4; opacity: .27;
  vector-effect: non-scaling-stroke; animation: node-select 320ms ease-out both;
}
@keyframes node-select { from { opacity: 0; } to { opacity: .27; } }
.node-icon-disc circle { fill: color-mix(in srgb, var(--node-tone) 23%, var(--graph-header)); }
.node-icon-disc path { stroke: var(--node-tone); fill: none; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.lineage-namespace { font: 500 11.5px var(--font); fill: var(--graph-muted); }
.lineage-label { font: 600 12.5px var(--mono); fill: var(--graph-text); }
.overview-label { font: 650 18px var(--font); fill: var(--node-tone); opacity: 0; }
.overview .overview-label { opacity: 1; }
.overview .lineage-namespace, .overview .lineage-label { opacity: 0; }
.overview-label, .lineage-namespace, .lineage-label { transition: opacity 190ms ease; }
.lineage-camera {
  position: absolute; left: 12px; bottom: 12px; display: flex; align-items: center; gap: 2px;
  background: var(--graph-surface); border: 1px solid var(--graph-line); border-radius: 8px; padding: 3px; z-index: 1;
}
.lineage-camera button {
  min-width: 34px; min-height: 34px; padding: 0 8px; background: transparent;
  color: var(--graph-text); border: 0; font-size: 13px;
}
.lineage-camera button:hover:not(:disabled) { background: var(--graph-hover); }
.lineage-camera output { min-width: 46px; text-align: center; font: 12px var(--mono); color: var(--graph-muted); }
@media (prefers-reduced-motion: reduce) {
  .lineage-link, .lineage-node, .edge-stroke, .lineage-node-box,
  .overview-label, .lineage-namespace, .lineage-label { transition: none; }
  .node-entry, .node-halo { animation: none; }
}
</style>
