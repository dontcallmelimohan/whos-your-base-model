-- Keep snapshot-level aggregates off the much wider rows with provenance.
CREATE INDEX IF NOT EXISTS idx_analysis_edges
  ON relations(snapshot_id, is_baseline, parent_id, child_id, relation_type);
CREATE INDEX IF NOT EXISTS idx_analysis_models
  ON models(snapshot_id, family, ghost);
CREATE INDEX IF NOT EXISTS idx_analysis_candidates
  ON relations(snapshot_id, status, parent_id, child_id) WHERE origin = 'candidate';
