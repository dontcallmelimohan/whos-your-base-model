<script setup lang="ts">
import { computed, ref } from 'vue'
import { formatNumber as num } from '@/shared/format'
import study from './study.json'

const scope = ref(0)
const kind = ref<'quantized' | 'adapter' | 'finetune'>('quantized')
const kinds = [
  { key: 'quantized', label: 'Quantization' },
  { key: 'adapter', label: 'Adapter' },
  { key: 'finetune', label: 'Fine-tuning' },
] as const
const textOnly = ref(true)
const metric = ref<'children' | 'publishers' | 'without_anchor'>('children')
const choices = [
  { key: 'children', label: 'Child models' },
  { key: 'publishers', label: 'Child publishers' },
  { key: 'without_anchor', label: 'Exclude Qwen & Llama' },
] as const
const groups = ['CN', 'US'] as const
const period = ref(2026)
const sample = computed(() => study.results.find(d => d.limit === scope.value && d.text === textOnly.value)!)
const yearly = computed(() => sample.value.coverage.map(c => ({
  ...c, entries: sample.value.rows.filter(r => r.yr === c.yr),
})))
const maximum = computed(() => Math.max(1, ...sample.value.rows.map(r => r[metric.value])))
const active = computed(() => yearly.value.find(d => d.yr === period.value)!)
const overlap = computed(() => sample.value.overlap.find(d => d.yr === period.value)!)
const pct = (a: number, b: number) => b ? (100 * a / b).toFixed(1) + '%' : '—'
const sampleName = (limit: number) => limit ? 'Top ' + num(limit) : 'Full archive'
const comparison = computed(() => study.results.filter(d => d.text === textOnly.value).map(d => ({
  label: sampleName(d.limit),
  limit: d.limit,
  entries: d.rows.filter(r => r.yr === period.value),
})))
const orgs = computed(() => sample.value.organizations.filter(r => r.yr === period.value))
const note = computed(() => {
  const [cn, us] = active.value.entries
  const ratio = cn[metric.value] / us[metric.value]
  const name = metric.value === 'publishers' ? 'distinct child publishers' : 'child models'
  if (!isFinite(ratio) || !ratio) return 'No comparable records for this slice.'
  return (ratio >= 1 ? 'The China panel' : 'The US panel') + ' has ' +
    Math.max(ratio, 1 / ratio).toFixed(2) + '× as many ' + name + ' in this cohort.'
})
function download() {
  const rows = sample.value.rows.map(r => ({
    archive_date: study.snapshot, download_scope: sampleName(scope.value),
    task: textOnly.value ? 'text-generation' : 'all', months: 'Jan-Oct', ...r,
    ...sample.value.coverage.find(d => d.yr === r.yr),
    ...sample.value.overlap.find(d => d.yr === r.yr),
  }))
  const csv = [Object.keys(rows[0]).join(','), ...rows.map(row => Object.values(row).map(value =>
    '"' + String(value).replaceAll('"', '""') + '"').join(','))].join('\n')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  link.download = ['reuse', study.snapshot, scope.value || 'full', textOnly.value ? 'text-generation' : 'all', 'Jan-Oct.csv'].join('-')
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}
</script>

<template>
  <section class="study">
    <div class="page-head">
      <div>
        <h1>Who builds on whose models?</h1>
        <p class="lede">Direct reuse across eight Hugging Face accounts · January–October each year</p>
      </div>
      <button class="ghost" @click="download">Download CSV ↓</button>
    </div>
    <div class="filters">
      <label>Downstream task
        <select v-model="textOnly"><option :value="true">Text generation</option><option :value="false">All tasks</option></select>
      </label>
      <label>Download rank
        <select v-model="scope"><option v-for="d in comparison" :key="d.limit" :value="d.limit">{{ d.label }}</option></select>
      </label>
      <label>Inspect cohort
        <select v-model="period"><option v-for="y in yearly" :key="y.yr" :value="y.yr">Jan–Oct {{ y.yr }}</option></select>
      </label>
      <div class="source">Fixed archive · {{ study.snapshot }}<br>{{ num(study.checks.source_rows) }} source rows</div>
    </div>
    <div class="twocol">
      <article class="panel">
        <h2>Direct downstream reach</h2>
        <div class="mode" role="group" aria-label="Reach metric">
          <button v-for="choice in choices" :key="choice.key" class="ghost"
            :aria-pressed="metric === choice.key" @click="metric = choice.key">{{ choice.label }}</button>
        </div>
        <div class="legend"><span class="CN">China panel</span><span class="US">US panel</span></div>
        <button v-for="year in yearly" :key="year.yr" class="year" :aria-pressed="year.yr === period"
          @click="period = year.yr">
          <strong>{{ year.yr }}</strong>
          <span class="bars">
            <span v-for="r in year.entries" :key="r.panel" class="entry" :class="r.panel">
              <span class="tag">{{ r.panel }}</span>
              <span class="track"><span :style="{ width: 100 * r[metric] / maximum + '%' }" /></span>
              <b>{{ num(r[metric]) }}</b>
            </span>
          </span>
        </button>
        <p class="readout" aria-live="polite">{{ note }}</p>
        <p v-if="metric === 'without_anchor'" class="small muted">Excludes upstream links from Qwen and meta-llama. A child with another eligible parent still counts.</p>
      </article>
      <article class="panel">
        <h2>How much does sampling change the result?</h2>
        <div class="mode" role="group" aria-label="Downstream relation type">
          <button v-for="item in kinds" :key="item.key" class="ghost"
            :aria-pressed="kind === item.key" @click="kind = item.key">{{ item.label }}</button>
        </div>
        <p class="small muted">Child models with this link type · Jan–Oct {{ period }}</p>
        <table>
          <thead><tr><th>Download rank</th><th class="CN">China panel</th><th class="US">US panel</th></tr></thead>
          <tbody>
            <tr v-for="d in comparison" :key="d.limit" :class="{ active: d.limit === scope }">
              <td><button class="rank" @click="scope = d.limit">{{ d.label }}</button></td>
              <td v-for="row in d.entries" :key="row.panel" :class="row.panel">
                <b>{{ pct(row[kind], row.children) }}</b>
                <small>{{ num(row[kind]) }} / {{ num(row.children) }}</small>
              </td>
            </tr>
          </tbody>
        </table>
        <p class="small muted">Each cut ranks models by downloads in the fixed snapshot before filtering by task and creation date. Click a row label to change the sample.</p>
      </article>
    </div>
    <div class="twocol">
      <article class="panel">
        <h2>Which upstream accounts drive reuse?</h2>
        <p class="small muted">Jan–Oct {{ period }} · {{ sampleName(scope) }} · {{ textOnly ? 'Text generation' : 'All tasks' }}</p>
        <div class="accounts">
          <div v-for="group in groups" :key="group">
            <strong :class="group">{{ group === 'CN' ? 'China' : 'US' }} panel</strong>
            <div v-for="org in study.panel[group]" :key="org" class="org">
              <a :href="'https://huggingface.co/' + org" target="_blank" rel="noopener">{{ org }}</a>
              <b>{{ num(orgs.find(r => r.org === org)?.children ?? 0) }}</b>
            </div>
          </div>
        </div>
        <p class="small muted">Distinct child IDs per account. Multi-parent models can appear in several rows.</p>
      </article>
      <article class="panel">
        <h2>Who uses both groups?</h2>
        <p class="big">{{ num(overlap.both) }} <small>of {{ num(overlap.unique_publishers) }} publishers</small></p>
        <p>In Jan–Oct {{ period }}, {{ pct(overlap.both, overlap.unique_publishers) }} of the matched downstream accounts released models linked to both groups.</p>
        <p class="small muted">The panels cover {{ num(active.matched) }} of {{ num(active.eligible) }} eligible downstream models ({{ pct(active.matched, active.eligible) }}). {{ num(active.shared) }} models link to both groups.</p>
      </article>
    </div>
    <details class="panel methods">
      <summary>Methods, sources and limitations</summary>
      <p>This study uses one frozen archive, independent of the active workspace. Years refer to child creation dates in UTC. Later edits, deletions and missing declarations affect which edges remain visible.</p>
      <p>We count distinct child IDs and publisher namespaces per panel. The parent and child must have different namespaces. The text filter uses the child’s text-generation tag. The same child may match several types or panels. Excluding Qwen and Llama affects only the reach chart.</p>
      <p>The eight selected upstream accounts represent specific organizations. Country labels describe the selected publishers only. They cannot measure national output, quality, usage or the location of downstream developers.</p>
      <p>Sources include the <a :href="study.archive.replace('/resolve/', '/blob/')">weekly archive</a>,
        <a :href="study.labels.replace('/resolve/', '/blob/')">Open Model Evolution annotations</a> and
        <a href="https://huggingface.co/meta-llama">Meta’s Llama account</a>. Meta is linked to the company label for facebook.
        See <a href="https://arxiv.org/abs/2512.03073">Economies of Open Intelligence</a> and
        <a href="https://arxiv.org/abs/2508.06811">Anatomy of a Machine Learning Ecosystem</a>.</p>
    </details>
  </section>
</template>

<style scoped>
.study { --cn: #08786e; --us: #495db2; font-variant-numeric:tabular-nums; }
:global([data-theme="dark"]) .study { --cn: #4dd9bd; --us: #a4b5ff; }
.filters,.legend,.mode { display:flex; align-items:center; gap:.8rem; flex-wrap:wrap; }
.filters { margin:0 0 1rem; }
.filters label { display:grid; gap:.3rem; color:var(--muted); font-size:.8rem; }
.source { margin-left:auto; text-align:right; color:var(--muted); font-size:.82rem; line-height:1.7; }
.twocol { display:grid; grid-template-columns:1.15fr 1fr; gap:1rem; margin-bottom:1rem; }
.panel { margin:0; min-width:0; padding:clamp(14px,2vw,25px); }
h2 { font-size:1.1rem; margin:0 0 .75rem; }
.mode { gap:.3rem; }
.mode button { font-size:.8rem; padding:.36rem .64rem; }
.mode button[aria-pressed=true] { background:var(--accent-ink); color:var(--bg); }
.legend { font-size:.8rem; margin:1rem 0 .5rem; }
.legend span::before { content:''; display:inline-block; width:.6rem; height:.6rem; background:currentColor; border-radius:2px; margin-right:.35rem; }
.CN { color:var(--cn); }
.US { color:var(--us); }
.year { color:var(--fg); height:auto; background:transparent; border:1px solid transparent; width:100%; display:grid; grid-template-columns:3rem 1fr; gap:.8rem; align-items:center; text-align:left; padding:.68rem; }
.year[aria-pressed=true], tr.active { background:var(--card); }
.year:hover { border-color:var(--accent); }
.bars { display:grid; gap:.4rem; }
.entry { display:grid; grid-template-columns:1.6rem 1fr 4.3rem; gap:.4rem; align-items:center; font-size:.85rem; text-align:right; }
.tag { font-size:.7rem; }
.track { height:.65rem; background:var(--line-soft); border-radius:2px; }
.track span { display:block; background:currentColor; height:100%; min-width:2px; border-radius:2px; }
.readout { margin:.85rem 0 0; font-weight:600; color:var(--accent-ink); }
.study .lede { max-width:none; }
td,th { text-align:right; padding:.82rem .55rem; }
td:first-child,th:first-child { text-align:left; }
td b { font-size:1.25rem; }
td small { display:block; color:var(--muted); margin-top:.25rem; }
.rank { font:inherit; background:transparent; padding:0; color:var(--accent-ink); border:0; text-decoration:underline; text-underline-offset:.25rem; }
.accounts { display:grid; grid-template-columns:1fr 1fr; gap:1.5rem; font-size:.9rem; }
.org { display:flex; justify-content:space-between; padding:.6rem 0; border-bottom:1px solid var(--line-soft); }
.big { font-size:2rem; font-weight:600; margin:.8rem 0; }
.big small { font-size:.95rem; color:var(--muted); font-weight:400; }
p { line-height:1.55; }
p:last-child { margin-bottom:0; }
.methods { margin-bottom:1.5rem; font-size:.92rem; }
summary { cursor:pointer; font-weight:600; }
@media(max-width:960px) { .twocol { grid-template-columns:1fr; } }
@media(max-width:540px) {
  .accounts { grid-template-columns:1fr; }
  .year { padding:.6rem 0; gap:.2rem; }
  .source { margin-left:0; text-align:left; }
  td,th { padding:.7rem .25rem; font-size:.75rem; }
  td b { font-size:1rem; }
  .mode button { font-size:.74rem; }
}
</style>
