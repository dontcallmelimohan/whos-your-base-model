CREATE TABLE verification_materials (
    snapshot_id TEXT NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (snapshot_id, model_id)
);

CREATE INDEX verification_material_lookup ON verification_materials(model_id, snapshot_id);

-- Preserve historical reviews/evidence. Previously accepted candidates need a
-- version-aware decision before they can appear in the completed graph.
UPDATE relations SET status='pending' WHERE is_baseline=0 AND origin='candidate' AND status='confirmed';

-- Each run preserves the sources, license declarations and verdicts actually seen.
CREATE TABLE verification_runs (
    id INTEGER PRIMARY KEY,
    snapshot_id TEXT NOT NULL REFERENCES snapshots(id) ON DELETE CASCADE,
    model_id TEXT NOT NULL,
    parent_id TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    result TEXT NOT NULL
);
CREATE INDEX verification_history ON verification_runs(snapshot_id, model_id, id);
CREATE TABLE verification_decisions (
    relation_id TEXT PRIMARY KEY REFERENCES relations(id) ON DELETE CASCADE,
    run_id INTEGER NOT NULL REFERENCES verification_runs(id) ON DELETE CASCADE,
    publishable INTEGER NOT NULL,
    evidence_ids TEXT NOT NULL
);
