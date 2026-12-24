import { createRouter, createWebHashHistory } from 'vue-router'

import DataPage from '@/modules/data/DataPage.vue'
import AnalysisPage from '@/modules/analysis/AnalysisPage.vue'
import TrendsPage from '@/modules/analysis/TrendsPage.vue'
import CatalogPage from '@/modules/catalog/CatalogPage.vue'
import EvidencePage from '@/modules/evidence/EvidencePage.vue'
import GalaxyPage from '@/modules/galaxy/GalaxyPage.vue'
import LineagePage from '@/modules/lineage/LineagePage.vue'
import { fetchHealth } from '@/shared/snapshots'

import HomePage from './HomePage.vue'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', name: 'home', component: HomePage },
    {
      path: '/data',
      name: 'data',
      component: DataPage,
      meta: { title: 'Data and Provenance', owner: '1', ecosystem: true },
    },
    {
      path: '/catalog',
      name: 'catalog',
      component: CatalogPage,
      meta: { title: 'Model Catalog', owner: '1', ecosystem: true },
    },
    {
      path: '/lineage',
      name: 'lineage',
      component: LineagePage,
      meta: { title: 'Lineage Graph', owner: '2' },
    },
    {
      path: '/evidence',
      name: 'evidence',
      component: EvidencePage,
      meta: { title: 'Evidence Tools', owner: '4', ecosystem: true },
    },
    {
      path: '/galaxy',
      name: 'galaxy',
      component: GalaxyPage,
      meta: { title: 'Ecosystem Map', owner: 'extension', ecosystem: true },
    },
    {
      path: '/analysis',
      name: 'analysis',
      component: AnalysisPage,
      meta: { title: 'Ecosystem Analysis', owner: '1', ecosystem: true },
    },
    {
      path: '/ecosystem/study',
      name: 'study',
      component: () => import('@/modules/analysis/StudyPage.vue'),
      meta: { title: 'Model Reuse Study', ecosystem: true },
    },
    {
      path: '/ecosystem/rankings',
      name: 'rankings',
      component: CatalogPage,
      props: { mode: 'board' },
      meta: { title: 'Lineage Rankings', owner: '1', ecosystem: true },
    },
    {
      path: '/ecosystem/trends',
      name: 'trends',
      component: TrendsPage,
      meta: { title: 'Family Trends', owner: '1', ecosystem: true },
    },
  ],
})

router.beforeEach(async (to) => {
  const { snapshot_id: legacySnapshot, snapshot: requestedSnapshot, ...query } = to.query
  const requested = requestedSnapshot ?? legacySnapshot
  const activeSnapshot = typeof requested === 'string' && requested
    ? requested : (await fetchHealth().catch(() => null))?.snapshot_id
  if (activeSnapshot) query.snapshot = activeSnapshot
  if (to.name === 'catalog' && (query.view === 'board' || query.view === 'trends')) {
    const { view, ...filters } = query
    return { name: view === 'board' ? 'rankings' : 'trends', query: filters, hash: to.hash, replace: true }
  }
  if (legacySnapshot !== undefined || requestedSnapshot !== query.snapshot) {
    return { path: to.path, query, hash: to.hash, replace: true }
  }
})

router.afterEach((to) => {
  const name = 'Who Is Your Base Model?'
  document.title = to.meta.title ? `${to.meta.title} | ${name}` : name
})

export default router
