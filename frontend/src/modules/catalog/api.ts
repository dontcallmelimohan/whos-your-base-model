import { api, buildQuery } from '@/shared/api'
import type { ModelDetail } from '@/shared/types'

export interface CatalogDetail extends ModelDetail {
  declared_parents: { model_id: string; relation_type: string; source_field: string | null }[]
  license_declaration: { license: string | null; license_name: string | null; license_link: string | null; source_field: string } | null
}

export const fetchModel = (modelId: string, snapshotId?: string) =>
  api<CatalogDetail>(`/api/model${buildQuery({ model_id: modelId, snapshot_id: snapshotId })}`)
