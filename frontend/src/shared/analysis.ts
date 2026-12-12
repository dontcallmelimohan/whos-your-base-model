import { api, buildQuery } from './api'
import type { AnalysisResponse } from './types'

export const fetchAnalysis = (snapshotId?: string) =>
  api<AnalysisResponse>(`/api/analysis${buildQuery({ snapshot_id: snapshotId })}`)
