<script setup lang="ts">
/**
 * 任务 2：谱系图。
 *
 * 交互参考 EQTY Lab 的 Lineage Explorer（Apache-2.0）：左侧画布 + 右侧详情面板，
 * 但数据源不是它的 .eqtylab manifest，而是本项目 SQLite 里的 base_model 边。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'

import { errorText } from '@/shared/api'
import { fetchMeta } from '@/shared/meta'
import type { ModelSummary } from '@/shared/types'

import DetailPanel from './DetailPanel.vue'
import GraphCanvas from './GraphCanvas.vue'
import {
  fetchDownstream, fetchGraph, searchModels,
  type Direction, type DownstreamPage, type GraphEdge, type GraphElements, type GraphNode,
} from './api'
import { layoutGraph } from './layout'

interface OpenGraph extends GraphElements {
  snapshot_id: string
  truncatedAt?: number
}

const route = useRoute()
const root = ref('')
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
const relationType = ref('')
const view = ref<'declared' | 'completed'>('declared')

const selectedNodeId = ref<string | null>(null)
const selectedEdgeId = ref<string | null>(null)

const query = ref('')
const suggestions = ref<ModelSummary[]>([])
const showSuggestions = ref(false)
const typing = ref(false)
const relationTypes = ref<string[]>([])
const showAll = ref(false)

const layout = computed(() =>
  graph.value ? layoutGraph(graph.value, downstream.value ? Infinity : showAll.value ? 24 : 8) : null,
)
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
  typing.value = false
  showSuggestions.value = false
  root.value = modelId
  query.value = modelId
  try {
    if (layers === 1 && way !== 'upstream') {
      const page = await fetchDownstream(filters)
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
    selectedNodeId.value = modelId
    selectedEdgeId.value = null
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
    const page = await fetchDownstream({ ...graphFilters(base.root), snapshot_id: base.snapshot_id, after })
    if (request !== graphRequest) return
    pageAnchor.value = page.nodes[0]?.id ?? null
    appendDownstream(base, page)
  } catch (err) {
    if (request === graphRequest) error.value = errorText(err)
  } finally {
    if (request === graphRequest) loadingMore.value = false
  }
}

let timer: number | undefined
watch(query, (value) => {
  window.clearTimeout(timer)
  if (!value.trim() || !typing.value) {
    suggestions.value = []
    return
  }
  timer = window.setTimeout(async () => {
    try {
      const { items } = await searchModels(value.trim(), snapshot.value)
      if (query.value === value && typing.value) {
        suggestions.value = items
        showSuggestions.value = true
      }
    } catch {
      suggestions.value = []
    }
  }, 250)
})

function pick(model: ModelSummary) {
  typing.value = false
  showSuggestions.value = false
  query.value = model.model_id
  load(model.model_id)
}

function onSelectNode(id: string) {
  selectedNodeId.value = id
  selectedEdgeId.value = null
}

function onSelectEdge(id: string) {
  selectedEdgeId.value = id
  selectedNodeId.value = null
}

onMounted(async () => {
  try {
    const meta = await fetchMeta()
    relationTypes.value = meta.relation_types
  } catch {
    relationTypes.value = ['finetune', 'adapter', 'quantized', 'merge', 'unknown']
  }
})

watch(
  [() => route.query.model, () => route.query.snapshot ?? route.query.snapshot_id, () => route.query.view],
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
    query.value = ''
    try {
      const first = await searchModels('qwen2.5', snapshot.value)
      if (request === graphRequest && first.items.length && !typing.value) {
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
  <section>
    <div class="page-head" style="margin-bottom: 20px">
      <div>
        <h1>供应链小图</h1>
        <p class="lede">
          围绕一个模型查看上下游。深度 1 支持分批展开直接下游。
        </p>
      </div>
      <div class="search-wrap">
        <input
          v-model="query"
          type="search"
          aria-label="搜索模型"
          placeholder="搜索模型，回车打开"
          style="width: 280px"
          @input="typing = true"
          @focus="showSuggestions = typing && suggestions.length > 0"
          @blur="((typing = false), (showSuggestions = false))"
          @keydown.enter="load(query.trim() || root)"
        />
        <ul v-if="showSuggestions && suggestions.length" class="suggest">
          <li v-for="item in suggestions" :key="item.model_id" @mousedown.prevent="pick(item)">
            <code>{{ item.model_id }}</code>
            <span class="muted small">{{ item.downloads?.toLocaleString() ?? '—' }} 下载</span>
          </li>
        </ul>
      </div>
    </div>

    <div class="toolbar">
      <div class="row">
        <select v-model="direction" aria-label="展开方向" @change="load()">
          <option value="both">双向</option>
          <option value="upstream">只看上游</option>
          <option value="downstream">只看下游</option>
        </select>
        <select v-model.number="depth" aria-label="展开深度" @change="load()">
          <option :value="1">深度 1</option>
          <option :value="2">深度 2</option>
        </select>
        <select v-model="view" aria-label="图视图" @change="load()">
          <option value="declared">声明图</option>
          <option value="completed">补全图</option>
        </select>
        <select v-model="relationType" aria-label="关系类型" @change="load()">
          <option value="">全部关系</option>
          <option v-for="type in relationTypes" :key="type" :value="type">{{ type }}</option>
        </select>
        <button class="ghost" :disabled="loading" @click="load()">
          {{ loading ? '加载中…' : '重新展开' }}
        </button>
      </div>
      <div class="row">
        <span v-if="graph" class="badge">{{ graph.nodes.length }} 节点 / {{ graph.edges.length }} 边</span>
        <span v-if="graph?.truncatedAt" class="badge badge-warn">
          {{ downstream ? '上游' : '局部图' }}已截断至 {{ graph.truncatedAt }} 个节点
        </span>
        <button
          v-if="layout && (layout.hidden || showAll)"
          class="badge badge-warn"
          style="cursor: pointer"
          @click="showAll = !showAll"
        >
          {{ showAll ? '收起' : `另有 ${layout.hidden} 个节点未绘制 · 展开` }}
        </button>
      </div>
      <div v-if="downstream" class="row">
        <span class="muted small" aria-live="polite">
          直接下游已加载 {{ downstream.loaded.toLocaleString() }} / {{ downstream.total.toLocaleString() }}
        </span>
        <button v-if="downstream.nextCursor" class="ghost" :disabled="loading || loadingMore" @click="loadMore">
          {{ loadingMore ? '加载下游中…' : '加载更多下游' }}
        </button>
      </div>
    </div>

    <div v-if="error" class="alert alert-error">{{ error }}</div>

    <div class="split">
      <div v-if="!layout" class="canvas canvas-empty muted small">
        {{ loading ? '正在展开…' : '还没有图。搜索一个模型或点上方按钮。' }}
      </div>
      <GraphCanvas
        v-else
        :layout="layout"
        :root="graph?.root ?? root"
        :page-anchor="pageAnchor"
        :busy="loading"
        :selected-id="selectedEdgeId ?? selectedNodeId"
        @select-node="onSelectNode"
        @select-edge="onSelectEdge"
        @reroot="load($event)"
      />

      <DetailPanel
        :node="selectedNode"
        :edge="selectedEdge"
        :edges="graph?.edges ?? []"
        :root="graph?.root ?? root"
        :snapshot-id="graph?.snapshot_id"
        @select-edge="onSelectEdge"
        @close="((selectedNodeId = null), (selectedEdgeId = null))"
        @focus="load($event)"
      />
    </div>

    <p class="footnote" style="margin-top: 20px">
      关系方向为「上游 → 下游」。
      <span v-if="graph?.snapshot_id">当前数据版本：<code>{{ graph.snapshot_id }}</code></span>
      <span v-if="view === 'completed'">· 补全图包含已核验通过的关系</span>
    </p>
  </section>
</template>
