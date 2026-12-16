BEGIN;
CREATE TABLE IF NOT EXISTS project_memberships (
    project_id uuid NOT NULL DEFAULT engram_current_project() REFERENCES projects(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('owner','admin','editor','viewer','legacy')),
    accepted_at timestamptz,
    invited_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz,
    PRIMARY KEY (project_id,user_id)
);
CREATE INDEX IF NOT EXISTS membership_lookup ON project_memberships(user_id,project_id)
    WHERE revoked_at IS NULL;
-- The migration marker prevents reruns from granting access to new accounts.
CREATE TABLE IF NOT EXISTS membership_bootstrap (id boolean PRIMARY KEY CHECK(id));
REVOKE ALL ON membership_bootstrap FROM engram_runtime;
INSERT INTO project_memberships(project_id,user_id,role,accepted_at)
 SELECT project_id,user_id,role,now() FROM project_members
 WHERE NOT EXISTS (SELECT 1 FROM membership_bootstrap)
 ON CONFLICT DO NOTHING;
WITH first_run AS (
  INSERT INTO membership_bootstrap VALUES(true) ON CONFLICT DO NOTHING RETURNING id
)
INSERT INTO project_memberships(project_id,user_id,role,accepted_at)
 SELECT '00000000-0000-0000-0000-000000000001',u.id,'legacy',now()
 FROM users u CROSS JOIN first_run WHERE NOT u.is_admin AND NOT u.team_only
 ON CONFLICT DO NOTHING;
ALTER TABLE project_memberships ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS member_project ON project_memberships;
CREATE POLICY member_project ON project_memberships USING (project_id=engram_current_project())
 WITH CHECK (project_id=engram_current_project());
DROP POLICY IF EXISTS own_memberships ON project_memberships;
CREATE POLICY own_memberships ON project_memberships FOR SELECT
 USING (user_id=nullif(current_setting('engram.list_user',true),'')::uuid);
GRANT SELECT,INSERT,UPDATE ON project_memberships TO engram_runtime;
REVOKE DELETE ON project_memberships FROM engram_runtime;
-- Prevent a deleted user's scoped key becoming an ownerless service key.
CREATE OR REPLACE FUNCTION revoke_user_keys() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 UPDATE api_keys SET revoked_at=now() WHERE owner_id=OLD.id AND revoked_at IS NULL;
 RETURN OLD;
END $$;
DROP TRIGGER IF EXISTS revoke_user_keys_before_delete ON users;
CREATE TRIGGER revoke_user_keys_before_delete BEFORE DELETE ON users FOR EACH ROW EXECUTE FUNCTION revoke_user_keys();
COMMIT;
