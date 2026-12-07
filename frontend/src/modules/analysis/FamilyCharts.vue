<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { api, buildQuery, errorText } from '@/shared/api'

const props = defineProps<{ snapshot: string }>()
const kinds = { finetune: '微调', adapter: '适配器', quantized: '量化', merge: '合并', unknown: '未知' }
type Kind = keyof typeof kinds
interface Family {
  name: string; roots: string[]; missing_dates: number; future_dates: number; descendants: number
  cumulative: number[]; types: Record<Kind, number>
}
interface Series {
  snapshot_id: string; view: string; months: string[]; families: Family[]
  observations: string[]; scope_note: string; model_count: number
}
interface Change {
  relation_id: string; parent_id: string; child_id: string; relation_type: Kind
  declared_direct: number; completed_direct: number; delta: number; evidence_ids: string[]; run_id: number
}
const view = ref('declared')
const kind = ref('')
const data = ref<Series | null>(null)
const changes = ref<Change[]>([])
const chartError = ref('')
const diffError = ref('')
const loading = ref(false)
const colors = ['#087e93', '#ae5915', '#7764b1']
const typeColors: Record<Kind, string> = { finetune: '#087e93', adapter: '#ae5915', quantized: '#7764b1', merge: '#63874c', unknown: '#929aa2' }
const diffQuery = computed(() => buildQuery({ snapshot_id: props.snapshot, relation_type: kind.value }))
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
    <header><h2>家族增长与衍生方式</h2>
      <select aria-label="家族图视图" v-model="view"><option value="declared">声明图</option><option value="completed">补全图</option></select>
    </header>
    <p v-if="chartError" role="alert">{{ chartError }}</p>
    <p v-else-if="!data" role="status">正在计算家族后代…</p>
    <template v-else>
      <p class="muted">{{ data.scope_note }} · 当前图共 {{ data.model_count.toLocaleString() }} 个节点。</p>
      <div class="plots">
        <figure class="panel">
          <figcaption>按创建月份累计的后代数</figcaption>
          <svg viewBox="0 0 700 198" role="img" aria-label="各家族累计后代折线图">
            <g v-for="tick in [0, .5, 1]" :key="tick">
              <line x1="48" x2="668" :y1="y(tick*max)" :y2="y(tick*max)" stroke="var(--line)" />
              <text x="40" :y="y(tick*max)+4" text-anchor="end">{{ Math.round(tick*max) }}</text>
            </g>
            <text v-for="i in tickMonths" :key="i" :x="x(i)" y="192" text-anchor="middle">{{ data.months[i] }}</text>
            <polyline v-for="(f,i) in data.families" :key="f.name" fill="none" :stroke="colors[i]" stroke-width="3"
              :points="f.cumulative.map((n,j) => x(j)+','+y(n)).join(' ')"><title>{{ f.name }}</title></polyline>
          </svg>
          <div v-for="(f,i) in data.families" :key="f.name" class="legend">
            <i :style="{background: colors[i]}" />{{ f.name }} · 缺少创建日期 {{ f.missing_dates }} 个
            <span v-if="f.future_dates"> · 晚于快照 {{ f.future_dates }} 个</span>
          </div>
        </figure>
        <figure class="panel">
          <figcaption>家族内各衍生类型的关系占比</figcaption>
          <div v-for="f in data.families" :key="f.name" class="composition">
            <strong>{{ f.name }}</strong> · {{ sum(f) }} 条
            <div class="stack">
              <span v-for="(label, k) in kinds" :key="k" :title="label + ' · ' + f.types[k]"
                :style="{width: (100 * f.types[k] / (sum(f) || 1))+'%', background: typeColors[k]}" />
            </div>
            <small>{{ Object.entries(kinds).map(([k,l]) => l+' '+f.types[k as Kind]).join(' · ') }}</small>
          </div>
        </figure>
      </div>
      <p v-for="note in data.observations" :key="note">{{ note }}</p>
      <details><summary>根模型、统计口径与月度数据</summary>
        <p>从所列根模型沿有向边遍历。家族内按模型 ID 去重，跨家族可重复计入。缺少创建日期的后代仅计入总数和类型图。</p>
        <p v-for="f in data.families" :key="f.name">{{ f.name }} · {{ f.roots.join('、') }}</p>
        <table class="data-table"><thead><tr><th>月份</th><th v-for="f in data.families" :key="f.name">{{ f.name }}</th></tr></thead>
          <tbody><tr v-for="(m,i) in data.months" :key="m"><td>{{ m }}</td><td v-for="f in data.families" :key="f.name">{{ f.cumulative[i] }}</td></tr></tbody>
        </table>
      </details>
    </template>
  </section>
  <section class="family-block panel">
    <header><h2>核验补边与直接下游变化</h2>
      <div class="row"><select aria-label="差分关系类型" v-model="kind"><option value="">全部类型</option>
        <option v-for="(label,k) in kinds" :key="k" :value="k">{{ label }}</option></select>
        <a class="chip" :href="'/api/analysis/changes.csv'+diffQuery" download>导出差分 CSV</a></div>
    </header>
    <p v-if="diffError" role="alert">{{ diffError }}</p><p v-else-if="loading">正在计算差分…</p>
    <p v-else-if="!changes.length" class="muted">当前快照与类型下尚无自动补入的关系。</p>
    <div v-else class="scroll"><table class="data-table"><thead><tr><th>上游 → 下游</th><th>类型</th><th>直接下游（前 → 后）</th><th>证据</th></tr></thead>
      <tbody><tr v-for="r in changes" :key="r.relation_id">
        <td>{{ r.parent_id }} → {{ r.child_id }}</td><td>{{ kinds[r.relation_type] }}</td>
        <td>{{ r.declared_direct }} → {{ r.completed_direct }}（+{{ r.delta }}）</td>
        <td><RouterLink :to="{ path: '/evidence', query: { snapshot, run: r.run_id } }">{{ r.evidence_ids.join(', ') }}</RouterLink></td>
      </tr></tbody></table></div>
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
.scroll { overflow:auto; }
small { color:var(--muted); }
@media(max-width:850px){.plots {grid-template-columns:1fr;}}
</style>
