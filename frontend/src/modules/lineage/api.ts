import { api, buildQuery } from '@/shared/api'
import type { ItemList, ModelSummary, RelationType } from '@/shared/types'

export type Direction = 'upstream' | 'downstream' | 'both'

export interface GraphNode {
  id: string
  label: string
  ghost: boolean
  family: string | null
  downloads: number | null
  pipeline: string | null
  author: string | null
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  type: RelationType
  source_field: string | null
}

export interface GraphElements {
  root: string
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export interface GraphResponse extends GraphElements {
  snapshot_id: string
  view: 'declared' | 'completed'
  direction: Direction
  depth: number
  truncated: boolean
  node_limit: number
  node_count: number
  edge_count: number
}

export interface DownstreamPage extends GraphElements {
  snapshot_id: string
  root_node: GraphNode
  total: number
  next_cursor: string | null
}

interface GraphFilters {
  model_id: string
  snapshot_id?: string
  relation_type?: string
  view?: 'declared' | 'completed'
}

export const fetchGraph = (params: GraphFilters & {
  direction?: Direction
  depth?: number
  limit?: number
}) => api<GraphResponse>(`/api/graph${buildQuery(params)}`)

export const fetchDownstream = (params: GraphFilters & { after?: string }) =>
  api<DownstreamPage>(`/api/graph/downstream${buildQuery(params)}`)

export const searchModels = (q: string, snapshot_id?: string) =>
  api<ItemList<ModelSummary>>(`/api/models${buildQuery({ q, snapshot_id, page_size: 8 })}`)
