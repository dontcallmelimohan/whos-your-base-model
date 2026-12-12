<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { api, buildQuery, errorText } from '@/shared/api'
import { relationLabels as kinds } from '@/shared/relationLabels'

const props = defineProps<{ snapshot: string }>()
type Kind = keyof typeof kinds
interface Change {
  relation_id: string; parent_id: string; child_id: string; relation_type: Kind
  declared_direct: number; completed_direct: number; delta: number; evidence_ids: string[]; run_id: number
}
const kind = ref('')
const changes = ref<Change[]>([])
const diffError = ref('')
const loading = ref(false)
const diffQuery = computed(() => buildQuery({ snapshot_id: props.snapshot, relation_type: kind.value }))

watch(diffQuery, async (query, _, cleanup) => {
  let current = true
  cleanup(() => { current = false })
  changes.value = []
  loading.value = true
  diffError.value = ''
  try {
    const result = await api<{ items: Change[] }>('/api/analysis/changes' + query)
    if (current) changes.value = result.items
  } catch (e) { if (current) diffError.value = errorText(e) }
  finally { if (current) loading.value = false }
}, { immediate: true })
</script>

<template>
  <section class="family-block panel">
    <header><h2>Evidence-supported additions</h2>
      <div class="row"><select aria-label="Added relation type" v-model="kind"><option value="">All types</option>
        <option v-for="(label,k) in kinds" :key="k" :value="k">{{ label }}</option></select>
        <a class="chip" :href="'/api/analysis/changes.csv'+diffQuery" download>Export changes CSV</a></div>
    </header>
    <p v-if="diffError" role="alert">{{ diffError }}</p><p v-else-if="loading">Computing changes…</p>
    <p v-else-if="!changes.length" class="muted">No verified additions for this snapshot and filter.</p>
    <div v-else class="scroll"><table class="data-table"><thead><tr><th>Parent → Child</th><th>Type</th><th>Direct descendants (before → after)</th><th>Evidence</th></tr></thead>
      <tbody><tr v-for="r in changes" :key="r.relation_id">
        <td><RouterLink :to="{ name: 'lineage', query: { model: r.child_id, snapshot, view: 'completed' } }">
          {{ r.parent_id }} → {{ r.child_id }}
        </RouterLink></td><td>{{ kinds[r.relation_type] }}</td>
        <td>{{ r.declared_direct }} → {{ r.completed_direct }}(+{{ r.delta }})</td>
        <td><RouterLink :to="{ name: 'evidence', query: { snapshot, run: r.run_id } }">{{ r.evidence_ids.join(', ') }}</RouterLink></td>
      </tr></tbody></table></div>
  </section>
</template>

<style scoped>
.family-block { margin: 1.3rem 0; }
header { display: flex; gap: .75rem; align-items: center; justify-content: space-between; flex-wrap: wrap; }
h2 { margin: 0; }
.scroll { overflow: auto; }
</style>
