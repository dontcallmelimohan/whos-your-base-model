import { api, buildQuery } from '@/shared/api'
import { relationLabels } from '@/shared/relationLabels'

export const POINT_STYLES = [
  { kind: 'finetune', label: relationLabels.finetune, color: { light: '#195da6', dark: '#5aa9ff' } },
  { kind: 'adapter', label: relationLabels.adapter, color: { light: '#af4e14', dark: '#ffa34d' } },
  { kind: 'quantized', label: relationLabels.quantized, color: { light: '#147252', dark: '#6ee7a0' } },
  { kind: 'merge', label: relationLabels.merge, color: { light: '#b2295e', dark: '#ff709d' } },
  { kind: 'unknown', label: relationLabels.unknown, color: { light: '#59678a', dark: '#bbbcd1' } },
  { kind: 'root', label: 'Root', color: { light: '#936400', dark: '#ffd166' } },
  { kind: 'ghost', label: 'ID only', color: { light: '#565f70', dark: '#8b8b9b' } },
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

export function clusterLabel(name: string): string {
  if (name === '未归类') return 'Unclassified'
  if (name === '环与未归根分支') return 'Cycles and unrooted branches'
  return name
}

export const fetchGalaxy = (snapshot_id: string, signal: AbortSignal) =>
  api<GalaxyMeta>(`/api/galaxy${buildQuery({ snapshot_id })}`, { signal })

export async function fetchPositions(meta: Version, signal: AbortSignal) {
  const response = await fetch(`/api/galaxy/points${buildQuery(version(meta))}`, { signal })
  if (!response.ok) throw new Error('Could not load layout coordinates. Reload to try again.')
  return response.arrayBuffer()
}

export const fetchClusters = (meta: Version, signal: AbortSignal) =>
  api<{ items: GalaxyCluster[] }>(`/api/galaxy/clusters${buildQuery(version(meta))}`, { signal })

export const searchGalaxy = (meta: Version, q: string, cluster: string, kind: PointKind | '') =>
  api<{ items: GalaxyPoint[] }>(`/api/galaxy/search${buildQuery({ ...version(meta), q, cluster, kind })}`)

export const fetchPoint = (meta: Version, target: number | string, signal?: AbortSignal) => {
  const point = typeof target === 'number' ? { point_index: target } : { model_id: target }
  return api<GalaxyPoint>(`/api/galaxy/point${buildQuery({ ...version(meta), ...point })}`, { signal })
}
