import { api, buildQuery } from './api'
import type { ItemList, ModelSummary } from './types'

export function modelSearchTerm(value: string) {
  return value.trim().replace(/^https?:\/\/huggingface\.co\//i, '').replace(/\/$/, '')
}

export type ModelSort = 'downloads' | 'downloads_all' | 'likes' | 'created' | 'model_id'
export type BoardMetric = 'model_id' | 'total' | 'direct' | 'recent' | 'finetune' | 'adapter' | 'quantized' | 'merge'

interface ModelQuery {
  snapshot_id?: string
  q?: string
  family?: string
  include_ghost?: boolean
  page?: number
  page_size?: number
}

export type BoardRow = Record<Exclude<BoardMetric, 'model_id'>, number> & {
  model_id: string
  family: string | null
  ghost: boolean
}

export const fetchModels = (
  params: ModelQuery & { sort?: ModelSort | 'relevance'; ascending?: boolean },
  signal?: AbortSignal,
) => api<ItemList<ModelSummary>>(`/api/models${buildQuery(params)}`, { signal })

export const fetchBoard = (params: ModelQuery & { sort: BoardMetric; ascending: boolean }) =>
  api<{ items: BoardRow[]; total: number; families: string[] }>(
    `/api/catalog/leaderboard${buildQuery(params)}`,
  )
