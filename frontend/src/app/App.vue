<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink, RouterView, useRoute } from 'vue-router'

import { fetchHealth } from '@/shared/snapshots'
import ThemeToggle from '@/shared/ThemeToggle.vue'
import type { Health } from '@/shared/types'

const route = useRoute()
const fullWindow = computed(() => route.name === 'lineage' || route.name === 'galaxy')
const ecosystem = computed(() => route.meta.ecosystem === true)
const ecosystemViews = [
  { name: 'catalog', label: 'Catalog' },
  { name: 'rankings', label: 'Rankings' },
  { name: 'trends', label: 'Trends' },
  { name: 'galaxy', label: 'Map' },
  { name: 'analysis', label: 'Analysis' },
  { name: 'study', label: 'Study' },
  { name: 'evidence', label: 'Evidence' },
  { name: 'data', label: 'Data' },
]
const health = ref<Health | null>(null)
const offline = ref(false)
const snapshotQuery = computed(() => {
  const snapshot = route.query.snapshot
  return typeof snapshot === 'string' && snapshot ? { snapshot } : {}
})

async function refresh() {
  try {
    health.value = await fetchHealth()
    offline.value = false
  } catch {
    offline.value = true
  }
}

onMounted(refresh)
</script>

<template>
  <div class="app" :class="{ 'app-viewport': fullWindow }">
    <header v-if="!fullWindow" class="topbar">
      <RouterLink class="brand" :to="{ name: 'home', query: snapshotQuery }" aria-label="Who Is Your Base Model? Home">
        Who Is Your Base Model?
      </RouterLink>

      <nav class="nav" aria-label="Main navigation">
        <RouterLink :to="{ name: 'home', query: snapshotQuery }">Search</RouterLink>
        <RouterLink :to="{ name: 'catalog', query: snapshotQuery }" :class="{ 'section-active': ecosystem }">Ecosystem</RouterLink>
      </nav>

      <div class="status">
        <span v-if="offline" class="badge badge-danger" role="status">Server offline</span>
        <span v-else-if="health && !health.data_ready" class="badge badge-warn">No snapshots</span>
        <span v-else-if="route.name === 'study'" class="badge">Fixed study · 2026-11-11</span>
        <RouterLink v-else-if="snapshotQuery.snapshot" class="badge snapshot-status-link"
          :to="{ name: 'data', query: snapshotQuery }" :title="snapshotQuery.snapshot">
          {{ snapshotQuery.snapshot }}
        </RouterLink>

        <ThemeToggle />
      </div>
    </header>

    <main class="content" :class="{
      'content-viewport': fullWindow,
      'content-wide': ecosystem && !fullWindow,
    }">
      <nav v-if="ecosystem && !fullWindow" class="ecosystem-nav" aria-label="Ecosystem views">
        <RouterLink v-for="view in ecosystemViews" :key="view.name" :to="{ name: view.name, query: snapshotQuery }">
          {{ view.label }}
        </RouterLink>
      </nav>
      <RouterView v-slot="{ Component }">
        <component :is="Component" :key="route.name" v-bind="route.name === 'home'
          ? { snapshotId: snapshotQuery.snapshot ?? health?.snapshot_id ?? undefined }
          : {}" @data-updated="refresh" />
      </RouterView>
    </main>
  </div>
</template>

<style scoped>
.app-viewport { min-height: 0; }
.nav .section-active { color: var(--accent-ink); font-weight: 550; border-bottom-color: var(--accent-ink); }
.ecosystem-nav {
  display: flex;
  flex-wrap: wrap;
  gap: .25rem clamp(.85rem, 3vw, 1.6rem);
  border-bottom: 1px solid var(--line);
  margin-bottom: 1.3rem;
}
.ecosystem-nav a {
  padding: .5rem .1rem;
  border-bottom: 2px solid transparent;
  margin-bottom: -1px;
  color: var(--muted);
  font-size: .9rem;
  font-weight: 600;
  text-decoration: none;
}
.ecosystem-nav a:hover { color: var(--fg); }
.ecosystem-nav a[aria-current='page'] { color: var(--accent-ink); border-color: currentColor; }
.content.content-viewport {
  max-width: none; height: 100vh; height: 100dvh; flex: none;
  margin: 0; padding: 0; overflow: hidden;
}
</style>
