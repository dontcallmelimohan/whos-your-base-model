import { computed } from 'vue'
import { useRoute } from 'vue-router'

import { api } from './api'
import type { Health, ItemList, Snapshot } from './types'

export const fetchHealth = () => api<Health>('/api/health')
export const fetchSnapshots = () => api<ItemList<Snapshot>>('/api/snapshots?history=true')

export function useActiveSnapshotId() {
  const route = useRoute()
  return computed(() => typeof route.query.snapshot === 'string' ? route.query.snapshot : '')
}
