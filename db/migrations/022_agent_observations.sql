-- Keep the opt-in schedule as the only source of automatic observations.
ALTER TABLE agent_scan_schedules ADD COLUMN IF NOT EXISTS last_memory_id uuid;
ALTER TABLE notifications DROP CONSTRAINT IF EXISTS notifications_kind_check;
ALTER TABLE notifications ADD CONSTRAINT notifications_kind_check CHECK (kind IN (
    'connector_failure','important_conflict','backup_failure','important_update',
    'stale_credentials','unresolved_candidates','agent_review','agent_failure'
));
CREATE INDEX IF NOT EXISTS agent_active_runs_idx ON agent_scan_runs(project_id,created_at)
    WHERE status IN ('queued','running');
CREATE INDEX IF NOT EXISTS memories_observation_idx ON memories(project_id,id)
    WHERE deleted_at IS NULL AND archived_at IS NULL;
