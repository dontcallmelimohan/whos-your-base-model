<script setup lang="ts">
/**
 * 右侧详情面板，版式参考 lineage-explorer 的 Model 面板：
 * 标题栏 + 分组（本体 / 关系）+ 键值行 + 徽标。
 */
import { computed } from 'vue'
import { formatNumber } from '@/shared/format'
import { relationLabel } from '@/shared/relationLabels'

import type { GraphEdge, GraphNode } from './api'
import RelationEvidence from './RelationEvidence.vue'

const props = defineProps<{
  node: GraphNode | null
  edge: GraphEdge | null
  edges: GraphEdge[]
  root: string
  snapshotId?: string
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'focus', id: string): void
  (e: 'select-edge', id: string): void
}>()

const title = computed(() => (props.edge ? 'Relation' : 'Model'))

const related = computed(() => {
  if (!props.node) return []
  return props.edges
    .filter((item) => item.source === props.node!.id || item.target === props.node!.id)
    .map((item) => {
      const outgoing = item.source === props.node!.id
      return {
        edge: item,
        outgoing,
        other: outgoing ? item.target : item.source,
      }
    })
})

function copy(text: string) {
  navigator.clipboard?.writeText(text)
}
</script>

<template>
  <aside id="lineage-details" class="panel-side" aria-label="Graph details">
    <header class="panel-head">
      <span class="detail-mark" :class="{ relation: edge }" aria-hidden="true">{{ edge ? '↗' : '◇' }}</span>
      <strong>{{ title }}</strong>
      <button type="button" class="panel-close" aria-label="Close details" @click="emit('close')">✕</button>
    </header>

    <Transition name="swap" mode="out-in">
      <!-- 节点 -->
      <div v-if="node" :key="'n-' + node.id">
      <section class="panel-section">
        <div class="model-heading">
          <code class="break">{{ node.id }}</code>
          <button type="button" class="copy" aria-label="Copy model ID" @click="copy(node.id)">⧉</button>
        </div>
        <div class="model-state">
          <span v-if="node.id === root" class="badge badge-accent">Focal model</span>
          <span v-if="node.ghost" class="badge badge-warn">ID only</span>
          <button v-if="node.id !== root" type="button" class="ghost" @click="emit('focus', node.id)">Explore lineage</button>
          <RouterLink v-if="snapshotId" class="chip" :to="{ name: 'galaxy', query: { model: node.id, snapshot: snapshotId } }">
            Locate on Map
          </RouterLink>
        </div>
        <dl class="kv">
          <dt>Author</dt>
          <dd>{{ node.author ?? '—' }}</dd>
          <dt>Family</dt>
          <dd>{{ node.family ?? '—' }}</dd>
          <dt>Task</dt>
          <dd>{{ node.pipeline ?? '—' }}</dd>
          <dt>Downloads</dt>
          <dd class="num-inline">{{ formatNumber(node.downloads) }}</dd>
        </dl>
      </section>

      <section class="panel-section">
        <h3>Relations · {{ related.length }}</h3>
        <div v-if="!related.length" class="muted small">No incident edges in this view.</div>
        <ul v-else class="relations">
          <li v-for="item in related" :key="item.edge.id">
            <button type="button" class="relation-model" @click="emit('focus', item.other)">
              <span>{{ item.outgoing ? 'Child' : 'Parent' }}</span>
              <code>{{ item.other }}</code>
            </button>
            <button
              type="button"
              class="badge rel-badge"
              :aria-label="`Inspect ${relationLabel(item.edge.type)} relation with ${item.other}`"
              @click="emit('select-edge', item.edge.id)"
            >{{ relationLabel(item.edge.type) }}</button>
          </li>
        </ul>
      </section>
      </div>

      <!-- 边 -->
      <div v-else-if="edge" :key="'e-' + edge.id">
      <section class="panel-section">
        <h3>Dependency</h3>
        <dl class="kv">
          <dt>Parent</dt>
          <dd><code class="break">{{ edge.source }}</code></dd>
          <dt>Child</dt>
          <dd><code class="break">{{ edge.target }}</code></dd>
          <dt>Type</dt>
          <dd><span class="badge badge-accent">{{ relationLabel(edge.type) }}</span></dd>
          <dt>Source field</dt>
          <dd><code>{{ edge.source_field ?? '—' }}</code></dd>
        </dl>
      </section>
      <RelationEvidence v-if="snapshotId" :key="snapshotId + ':' + edge.id" :snapshot-id="snapshotId" :relation-id="edge.id" />
      </div>
    </Transition>

    <div v-if="!node && !edge" class="panel-empty muted small">Select a node or an edge.</div>
    <footer v-if="snapshotId" class="panel-section inspector-provenance">
      <RouterLink :to="{ name: 'data', query: { snapshot: snapshotId } }">Snapshot provenance</RouterLink>
    </footer>
  </aside>
</template>

<style scoped>
.panel-side {
  --bg: var(--graph-surface);
  --card: var(--graph-card);
  --fg: var(--graph-text);
  --muted: var(--graph-muted);
  --faint: var(--graph-muted);
  --line: var(--graph-line);
  --line-soft: var(--graph-line-soft);
  --accent-ink: var(--graph-accent);
  min-width: 0; max-height: none; scrollbar-color: var(--graph-line) var(--bg);
}
.panel-head { background: var(--graph-header); }
.detail-mark {
  display: grid; width: 30px; height: 30px; place-items: center; border-radius: 50%;
  color: var(--graph-accent); background: var(--graph-active-bg); font-size: 1.06rem;
}
.detail-mark.relation { color: var(--graph-descendant); background: color-mix(in srgb, var(--graph-descendant) 20%, var(--graph-card)); }
.model-heading { display: flex; align-items: flex-start; gap: .5rem; }
.model-heading code { min-width: 0; overflow-wrap: anywhere; word-break: normal; padding: 0; background: none; border: 0; font-weight: 600; }
.model-heading .copy { flex: none; }
.model-state { display: flex; flex-wrap: wrap; align-items: center; gap: .5rem; margin: .6rem 0 .85rem; }
.model-state:empty { margin-top: .85rem; }
.kv { grid-template-columns: 70px minmax(0, 1fr); }
.kv dd { overflow-wrap: anywhere; }
.relations { list-style: none; margin: 0; padding: 0; }
.relations li { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: .35rem; padding: .4rem 0; }
.relations li + li { border-top: 1px solid var(--line-soft); }
.relation-model {
  display: grid; min-width: 0; height: auto; gap: .15rem; padding: .15rem 0; text-align: left;
  white-space: normal; line-height: 1.4; background: transparent; color: var(--accent-ink); border: 0;
}
.relation-model span { color: var(--muted); font-size: .72rem; }
.relation-model code { padding: 0; border: 0; background: none; overflow-wrap: anywhere; font-size: .77rem; }
.relation-model:hover code { text-decoration: underline; }
.inspector-provenance { margin-top: auto; border-bottom: 0; font-size: .8rem; }
</style>
