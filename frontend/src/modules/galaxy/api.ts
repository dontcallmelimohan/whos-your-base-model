import { api, buildQuery } from '@/shared/api'

export const POINT_STYLES = [
  { kind: 'finetune', label: '微调', color: '#5aa9ff' },
  { kind: 'adapter', label: '适配器', color: '#ffa34d' },
  { kind: 'quantized', label: '量化', color: '#6ee7a0' },
  { kind: 'merge', label: '合并', color: '#ff709d' },
  { kind: 'unknown', label: '未知', color: '#bbbcd1' },
  { kind: 'root', label: '根模型', color: '#ffd166' },
  { kind: 'ghost', label: '属性未收录', color: '#8b8b9b' },
] as const

export type PointKind = (typeof POINT_STYLES)[number]['kind']

export interface GalaxyCluster {
  name: string
  start: number
  count: number
}

export interface GalaxyMeta {
  snapshot_id: string
  snapshot_date: string
  generation: string
  n: number
  connected_total: number
  radius: number
  family_count: number
  families: { name: string; x: number; y: number; radius: number; points: number }[]
}

export interface GalaxyPoint {
  point_index: number
  model_id: string
  cluster: string
  kind: PointKind
  downloads: number | null
  direct_downstream: number
}

type Version = Pick<GalaxyMeta, 'snapshot_id' | 'generation'>
const version = ({ snapshot_id, generation }: Version) => ({ snapshot_id, generation })

export const fetchGalaxy = (snapshot_id: string, signal: AbortSignal) =>
  api<GalaxyMeta>(`/api/galaxy${buildQuery({ snapshot_id })}`, { signal })

export async function fetchPositions(meta: Version, signal: AbortSignal) {
  const response = await fetch(`/api/galaxy/points${buildQuery(version(meta))}`, { signal })
  if (!response.ok) throw new Error('点云坐标读取失败，请重新加载。')
  return response.arrayBuffer()
}

export const fetchClusters = (meta: Version, signal: AbortSignal) =>
  api<{ items: GalaxyCluster[] }>(`/api/galaxy/clusters${buildQuery(version(meta))}`, { signal })

export const searchGalaxy = (meta: Version, q: string, cluster: string, kind: PointKind | '') =>
  api<{ items: GalaxyPoint[] }>(`/api/galaxy/search${buildQuery({ ...version(meta), q, cluster, kind })}`)

export const fetchPoint = (meta: Version, point_index: number) =>
  api<GalaxyPoint>(`/api/galaxy/point${buildQuery({ ...version(meta), point_index })}`)
