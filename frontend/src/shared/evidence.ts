import { api, buildQuery } from './api'
import type { VerificationResult } from './evidenceFields'
import type { RelationDetail } from './types'

function relationPath(id: string) {
  return '/api/relations/' + encodeURIComponent(id)
}

export const fetchRelation = (id: string, snapshotId: string, signal?: AbortSignal) =>
  api<RelationDetail>(relationPath(id) + buildQuery({ snapshot_id: snapshotId }), { signal })

export const fetchRelationVerification = (id: string, snapshotId: string, signal: AbortSignal) =>
  api<VerificationResult | null>(
    relationPath(id) + '/verification' + buildQuery({ snapshot_id: snapshotId }), { signal },
  )

export const verifyRelation = (relationId: string, snapshotId: string, online: boolean) =>
  api<VerificationResult>('/api/verifications', {
    method: 'POST',
    body: JSON.stringify({ relation_id: relationId, snapshot_id: snapshotId, online }),
  })
