CREATE TABLE active_snapshot (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    snapshot_id TEXT REFERENCES snapshots(id) ON DELETE SET NULL
);
