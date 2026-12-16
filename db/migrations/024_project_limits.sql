BEGIN;
CREATE TABLE IF NOT EXISTS project_limits (
 project_id uuid PRIMARY KEY DEFAULT engram_current_project() REFERENCES projects(id) ON DELETE CASCADE,
 memory_limit integer CHECK(memory_limit>0),
 user_limit integer CHECK(user_limit>0)
);
CREATE TABLE IF NOT EXISTS activation_consent (
 project_id uuid NOT NULL DEFAULT engram_current_project() REFERENCES projects(id) ON DELETE CASCADE,
 user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 consented_at timestamptz NOT NULL DEFAULT now(),
 retrieved_at timestamptz,
 PRIMARY KEY(project_id,user_id)
);
ALTER TABLE project_limits ENABLE ROW LEVEL SECURITY;
ALTER TABLE activation_consent ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS project_access ON project_limits;
CREATE POLICY project_access ON project_limits USING (project_id=engram_current_project()) WITH CHECK (project_id=engram_current_project());
DROP POLICY IF EXISTS project_access ON activation_consent;
CREATE POLICY project_access ON activation_consent USING (project_id=engram_current_project()) WITH CHECK (project_id=engram_current_project());
GRANT SELECT,INSERT,UPDATE,DELETE ON project_limits,activation_consent TO engram_runtime;
CREATE INDEX IF NOT EXISTS quota_memories ON memories(project_id,owner_id) WHERE deleted_at IS NULL;
CREATE OR REPLACE FUNCTION enforce_memory_quota() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE limits project_limits%ROWTYPE;
BEGIN
 IF NEW.deleted_at IS NOT NULL THEN RETURN NEW; END IF;
 IF TG_OP='UPDATE' AND OLD.deleted_at IS NULL AND OLD.project_id=NEW.project_id
    AND OLD.owner_id IS NOT DISTINCT FROM NEW.owner_id THEN RETURN NEW; END IF;
 SELECT * INTO limits FROM project_limits WHERE project_id=NEW.project_id FOR UPDATE;
 IF NOT FOUND THEN RETURN NEW; END IF;
 IF (limits.memory_limit IS NOT NULL AND (SELECT count(*) FROM memories
      WHERE project_id=NEW.project_id AND deleted_at IS NULL AND id<>NEW.id)>=limits.memory_limit)
 OR (limits.user_limit IS NOT NULL AND NEW.owner_id IS NOT NULL AND (SELECT count(*) FROM memories
      WHERE project_id=NEW.project_id AND owner_id=NEW.owner_id AND deleted_at IS NULL AND id<>NEW.id)>=limits.user_limit)
 THEN RAISE EXCEPTION 'Project memory quota reached' USING ERRCODE='P3702'; END IF;
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS enforce_memory_quota ON memories;
CREATE TRIGGER enforce_memory_quota BEFORE INSERT OR UPDATE OF deleted_at,owner_id,project_id ON memories
 FOR EACH ROW EXECUTE FUNCTION enforce_memory_quota();
COMMIT;
