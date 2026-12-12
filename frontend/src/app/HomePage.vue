<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import ModelCombobox from '@/shared/ModelCombobox.vue'
import { modelSearchTerm } from '@/shared/models'
import type { ModelSummary } from '@/shared/types'

const props = defineProps<{ snapshotId?: string }>()
const router = useRouter()
const query = ref('')
const lookup = ref<InstanceType<typeof ModelCombobox>>()

function navigate(model: ModelSummary) {
  void router.push({ name: 'lineage', query: { model: model.model_id, snapshot: props.snapshotId } })
}
</script>

<template>
  <section class="lookup-home" aria-labelledby="lookup-title">
    <h1 id="lookup-title">Who Is Your Base Model?</h1>
    <p>Look up a model to trace its declared lineage and inspect supporting evidence.</p>

    <form class="lookup lookup-form" role="search" @submit.prevent="lookup?.submitLookup()">
      <ModelCombobox ref="lookup" v-model="query" :snapshot-id="snapshotId" search
        label="Search models" placeholder="Search by model ID or organization" @select="navigate">
        <template #leading><span class="search-icon" aria-hidden="true"></span></template>
        <template #trailing><button type="submit" :disabled="!modelSearchTerm(query)">Search</button></template>
      </ModelCombobox>
    </form>
  </section>
</template>

<style scoped>
.lookup-home {
  max-width: 850px;
  margin-inline: auto;
  padding-top: clamp(2.5rem, 13vh, 9rem);
  text-align: center;
}
.lookup-home h1 {
  margin: 0;
  font-size: clamp(2.5rem, 6.8vw, 5.25rem);
  line-height: 1.03;
  text-wrap: balance;
}
.lookup-home p {
  max-width: 43ch;
  margin: 1.25rem auto 0;
  color: var(--muted);
  font-size: clamp(.93rem, 2vw, 1.12rem);
  text-wrap: balance;
}
.lookup {
  width: min(100%, 660px);
  margin: clamp(1.8rem, 5vh, 2.7rem) auto 0;
  text-align: left;
}
.lookup-form :deep(.combobox-controls) {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: .75rem;
  padding: .42rem;
  padding-inline-start: .95rem;
  border: 1px solid var(--line);
  border-radius: 9px;
  background: var(--bg);
  box-shadow: 0 6px 24px rgb(14 30 48 / 6%);
}
.lookup-form :deep(.combobox-controls:focus-within) {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--accent-soft);
}
.search-icon {
  position: relative;
  width: 14px;
  height: 14px;
  margin-right: 3px;
  border: 1.65px solid var(--muted);
  border-radius: 50%;
}
.search-icon::after {
  content: '';
  position: absolute;
  width: 6px;
  height: 1.65px;
  top: 10px;
  left: 9px;
  transform: rotate(45deg);
  transform-origin: left center;
  background: var(--muted);
}
.lookup-form :deep(input) {
  width: 100%;
  min-width: 0;
  height: 44px;
  padding: 0;
  border: 0;
  outline: none;
  background: transparent;
  font-size: 1rem;
}
.lookup-form button {
  height: 42px;
  padding-inline: clamp(.7rem, 3vw, 1rem);
  border-color: var(--accent-ink);
  background: var(--accent-ink);
  color: var(--bg);
  font-weight: 600;
}
@media (max-width: 520px) {
  .lookup-form :deep(.combobox-controls) { gap: .5rem; padding-inline-start: .65rem; }
  .lookup-form :deep(input) { font-size: .93rem; }
}
</style>
