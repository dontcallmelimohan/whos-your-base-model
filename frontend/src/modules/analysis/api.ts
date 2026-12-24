import { api, buildQuery } from '@/shared/api'
import type { DiffResponse } from '@/shared/types'

export const fetchDiff = (snapshotId?: string) =>
  api<DiffResponse>(`/api/diff${buildQuery({ snapshot_id: snapshotId })}`)

export const exportCsvUrl = (view: 'declared' | 'completed', snapshotId?: string) =>
  `/api/analysis/export.csv${buildQuery({ snapshot_id: snapshotId, view })}`

export interface SnapshotTrends {
  snapshot_id: string
  snapshot_date: string
  months: string[]
  series: { family: string; before_window: number; monthly: number[]; undated: number }[]
}

export const fetchTrends = (snapshotId: string) =>
  api<SnapshotTrends>(`/api/catalog/trends${buildQuery({ snapshot_id: snapshotId })}`)
