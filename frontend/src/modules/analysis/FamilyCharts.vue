<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, buildQuery, errorText } from '@/shared/api'
import { relationLabels as kinds } from '@/shared/relationLabels'

const props = defineProps<{ snapshot: string }>()
type Kind = keyof typeof kinds
interface Family {
  name: string; roots: string[]; missing_dates: number; future_dates: number; descendants: number
  cumulative: number[]; types: Record<Kind, number>
}
interface Series {
  snapshot_id: string; view: string; months: string[]; families: Family[]
  observations: string[]
}
const view = ref('declared')
const data = ref<Series | null>(null)
const chartError = ref('')
const colors = ['#087e93', '#ae5915', '#7764b1']
const typeColors: Record<Kind, string> = { finetune: '#087e93', adapter: '#ae5915', quantized: '#7764b1', merge: '#63874c', unknown: '#929aa2' }
watch([() => props.snapshot, view], async ([snapshot, selected], _, cleanup) => {
  let current = true
  cleanup(() => { current = false })
  data.value = null
  chartError.value = ''
  try {
    const report = await api<Series>('/api/analysis/families' + buildQuery({ snapshot_id: snapshot, view: selected }))
    if (current) data.value = report
  } catch (e) { if (current) chartError.value = errorText(e) }
}, { immediate: true })
const max = computed(() => Math.max(1, ...data.value?.families.map(f => f.cumulative[f.cumulative.length - 1] || 0) || []))
const x = (i: number) => 48 + i * 620 / Math.max(1, (data.value?.months.length || 1) - 1)
const y = (count: number) => 168 - 142 * count / max.value
const sum = (f: Family) => Object.values(f.types).reduce((a, b) => a + b, 0)
const tickMonths = computed(() => {
  const last = (data.value?.months.length || 1) - 1
  return [...new Set([0, Math.round(last / 3), Math.round(2 * last / 3), last])]
})
</script>

<template>
  <section class="family-block">
    <header><h2>Reachable descendants by family</h2>
      <select aria-label="Family graph view" v-model="view"><option value="declared">Declared</option><option value="completed">Augmented</option></select>
    </header>
    <p v-if="chartError" role="alert">{{ chartError }}</p>
    <p v-else-if="!data" role="status">Computing family statistics…</p>
    <template v-else>
      <div class="plots">
        <figure class="panel">
          <figcaption>Cumulative reachable descendants by creation month</figcaption>
          <svg viewBox="0 0 700 198" role="img" aria-label="Cumulative descendants by family">
            <g v-for="tick in [0, .5, 1]" :key="tick">
              <line x1="48" x2="668" :y1="y(tick*max)" :y2="y(tick*max)" stroke="var(--line)" />
              <text x="40" :y="y(tick*max)+4" text-anchor="end">{{ Math.round(tick*max) }}</text>
            </g>
            <text v-for="i in tickMonths" :key="i" :x="x(i)" y="192" text-anchor="middle">{{ data.months[i] }}</text>
            <polyline v-for="(f,i) in data.families" :key="f.name" fill="none" :stroke="colors[i]" stroke-width="3"
              :points="f.cumulative.map((n,j) => x(j)+','+y(n)).join(' ')"><title>{{ f.name }}</title></polyline>
          </svg>
          <div v-for="(f,i) in data.families" :key="f.name" class="legend">
            <i :style="{background: colors[i]}" />{{ f.name }} · {{ f.missing_dates }} undated
            <span v-if="f.future_dates"> · {{ f.future_dates }} after snapshot date</span>
          </div>
        </figure>
        <figure class="panel">
          <figcaption>Edge types by family</figcaption>
          <div v-for="f in data.families" :key="f.name" class="composition">
            <strong>{{ f.name }}</strong> · {{ sum(f) }} edges
            <div class="stack">
              <span v-for="(label, k) in kinds" :key="k" :title="label + ' · ' + f.types[k]"
                :style="{width: (100 * f.types[k] / (sum(f) || 1))+'%', background: typeColors[k]}" />
            </div>
            <small>{{ Object.entries(kinds).map(([k,l]) => l+' '+f.types[k as Kind]).join(' · ') }}</small>
          </div>
        </figure>
      </div>
      <details><summary>Methods, roots, and monthly counts</summary>
        <p>Directed traversal starts at the listed roots. IDs are deduplicated within each family. The time series excludes undated models.</p>
        <p v-for="note in data.observations" :key="note">{{ note }}</p>
        <p v-for="f in data.families" :key="f.name">{{ f.name }} · {{ f.roots.join(', ') }}</p>
        <table class="data-table"><thead><tr><th>Month</th><th v-for="f in data.families" :key="f.name">{{ f.name }}</th></tr></thead>
          <tbody><tr v-for="(m,i) in data.months" :key="m"><td>{{ m }}</td><td v-for="f in data.families" :key="f.name">{{ f.cumulative[i] }}</td></tr></tbody>
        </table>
      </details>
    </template>
  </section>
</template>
<style scoped>
.family-block { margin: 1.3rem 0; }
header,.legend { display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; }
header { justify-content:space-between; }
h2,figure { margin:0; }
.plots { display:grid; grid-template-columns:1.4fr 1fr; gap:1rem; }
figcaption { font-weight:650; margin-bottom:.5rem; }
svg { width:100%; }
svg text { fill:var(--muted); font-size:13px; }
.legend i { width:18px; height:3px; }
.composition { margin-top:.8rem; }
.stack { display:flex; height:10px; margin:.3rem 0; background:var(--line-soft); }
small { color:var(--muted); }
@media(max-width:850px){.plots {grid-template-columns:1fr;}}
</style>
