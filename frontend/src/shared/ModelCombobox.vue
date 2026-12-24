<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'

import { errorText } from './api'
import { formatNumber } from './format'
import { fetchModels, modelSearchTerm } from './models'
import type { ItemList, ModelSummary } from './types'

const props = defineProps<{
  label: string
  placeholder?: string
  snapshotId?: string
  required?: boolean
  search?: boolean
  popup?: boolean
}>()
const query = defineModel<string>({ required: true })
const emit = defineEmits<{ select: [model: ModelSummary] }>()
const inputId = useId()
const listId = inputId + '-matches'
const field = ref<HTMLInputElement>()
const matches = ref<ItemList<ModelSummary> | null>(null)
const open = ref(false)
const loading = ref(false)
const error = ref('')
const active = ref(-1)
const term = computed(() => modelSearchTerm(query.value))
const models = computed(() => matches.value?.items ?? [])
const expanded = computed(() => open.value && models.value.length > 0)
const hasMore = computed(() => Boolean(matches.value && models.value.length < matches.value.total))
const status = computed(() => {
  if (!open.value || !term.value) return ''
  if (loading.value && !matches.value) return 'Searching…'
  return error.value || (matches.value?.total === 0 ? 'No matching models in this snapshot.' : '')
})
const optionId = (index: number) => listId + '-' + index

let timer: number | undefined
let request: AbortController | undefined

function cancelLookup() {
  window.clearTimeout(timer)
  request?.abort()
  request = undefined
}

async function lookup(page = 1) {
  cancelLookup()
  const controller = new AbortController()
  request = controller
  loading.value = true
  error.value = ''
  const previous = page > 1 ? models.value : []
  try {
    const result = await fetchModels({
      q: term.value, snapshot_id: props.snapshotId, sort: 'relevance', page, page_size: 8,
    }, controller.signal)
    if (!controller.signal.aborted) matches.value = { ...result, items: [...previous, ...result.items] }
  } catch (err) {
    if (!controller.signal.aborted) error.value = errorText(err)
  } finally {
    if (request === controller) loading.value = false
  }
}

watch([term, () => props.snapshotId, open], ([value, snapshot, isOpen]) => {
  cancelLookup()
  matches.value = null
  active.value = -1
  error.value = ''
  loading.value = Boolean(value && isOpen && snapshot !== '')
  if (loading.value) timer = window.setTimeout(() => { void lookup() }, 160)
}, { flush: 'sync' })
onBeforeUnmount(cancelLookup)

function choose(model: ModelSummary) {
  open.value = false
  query.value = model.model_id
  emit('select', model)
}

async function submitLookup() {
  const submittedTerm = term.value
  const snapshot = props.snapshotId
  if (!submittedTerm) return
  open.value = true
  if (!matches.value) await lookup()
  if (!open.value || term.value !== submittedTerm || props.snapshotId !== snapshot) return
  const exact = models.value.find((model) => model.model_id.toLowerCase() === submittedTerm.toLowerCase())
  const match = exact ?? (matches.value?.total === 1 ? models.value[0] : undefined)
  if (match) choose(match)
  else field.value?.focus()
}

async function move(step: number) {
  open.value = true
  const count = models.value.length
  if (!count) return
  active.value = active.value < 0 ? (step > 0 ? 0 : count - 1) : (active.value + step + count) % count
  const id = optionId(active.value)
  await nextTick()
  document.getElementById(id)?.scrollIntoView({ block: 'nearest' })
}

async function loadMore() {
  if (!matches.value || !hasMore.value || loading.value) return
  const firstNew = models.value.length
  await lookup(matches.value.page + 1)
  if (models.value.length <= firstNew) return
  field.value?.focus({ preventScroll: true })
  await nextTick()
  document.getElementById(optionId(firstNew))?.scrollIntoView({ block: 'nearest' })
}

function onKeydown(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault()
    void move(event.key === 'ArrowDown' ? 1 : -1)
  } else if (event.key === 'Escape' && open.value) {
    event.preventDefault()
    open.value = false
  } else if (event.key === 'Enter' && expanded.value && active.value >= 0) {
    event.preventDefault()
    choose(models.value[active.value])
  }
}

function onFocusOut(event: FocusEvent) {
  if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) open.value = false
}

defineExpose({ submitLookup })
</script>

<template>
  <div class="model-combobox" :class="{ 'model-combobox-popup': popup }" @focusout="onFocusOut">
    <label v-if="!search" :for="inputId">{{ label }}</label>
    <div class="combobox-controls">
      <slot name="leading" />
      <input
        :id="inputId"
        ref="field"
        v-model="query"
        :type="search ? 'search' : 'text'"
        role="combobox"
        :aria-label="search ? label : undefined"
        aria-autocomplete="list"
        :aria-expanded="expanded"
        :aria-controls="listId"
        :aria-activedescendant="expanded && active >= 0 ? optionId(active) : undefined"
        :placeholder="placeholder"
        :required="required"
        autocomplete="off"
        autocapitalize="none"
        spellcheck="false"
        :enterkeyhint="search ? 'search' : undefined"
        @focus="open = true"
        @input="open = true"
        @keydown="onKeydown"
      />
      <slot name="trailing" />
    </div>
    <div class="combobox-results">
      <div v-show="expanded" class="match-panel">
        <ul :id="listId" class="matches" role="listbox"
          :aria-label="search ? 'Matching models' : 'Matches for ' + label">
          <li v-for="(model, index) in models" :id="optionId(index)" :key="model.model_id" role="option"
            :aria-selected="active === index" @mousedown.prevent @click="choose(model)">
            <span class="model-id">{{ model.model_id }}</span>
            <span v-if="model.pipeline" class="model-task">{{ model.pipeline }}</span>
          </li>
        </ul>
        <div v-if="hasMore" class="match-footer">
          <span>{{ formatNumber(models.length) }} of {{ formatNumber(matches?.total) }} matches</span>
          <button type="button" class="ghost" :aria-disabled="loading" @mousedown.prevent @click="loadMore">
            {{ loading ? 'Loading…' : 'Show more' }}
          </button>
        </div>
      </div>
      <p v-if="status" class="lookup-status" role="status">{{ status }}</p>
    </div>
  </div>
</template>

<style scoped>
.model-combobox { position: relative; min-width: 0; }
.model-combobox > label { display: block; margin-bottom: .3rem; }
.combobox-controls input { width: 100%; min-width: 0; }
.model-combobox-popup .combobox-results { position: absolute; z-index: 5; inset: 100% 0 auto; }
.match-panel {
  margin: .4rem 0 0;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--bg);
  box-shadow: 0 8px 26px rgb(14 30 48 / 12%);
}
.matches {
  max-height: min(20rem, 50vh);
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-color: var(--line) transparent;
  list-style: none;
  margin: 0;
  padding: .28rem;
}
.match-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: .5rem;
  padding: .4rem .65rem;
  border-top: 1px solid var(--line);
  color: var(--muted);
  font-size: .8rem;
}
.match-footer button { padding: .28rem .55rem; font-size: inherit; }
.matches li {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: .2rem .75rem;
  padding: .55rem .65rem;
  border-radius: 5px;
  cursor: pointer;
}
.matches li:hover, .matches li[aria-selected="true"] {
  background: color-mix(in srgb, var(--accent) 13%, var(--bg));
}
.model-id { min-width: 0; overflow-wrap: anywhere; font: 500 .83rem/1.5 var(--mono); color: var(--fg); }
.model-task { color: var(--muted); font-size: .77rem; }
.lookup-status { color: var(--muted); font-size: .87rem; margin: .4rem 0 0; }
.model-combobox-popup .lookup-status {
  padding: .55rem .65rem;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--bg);
}
</style>
