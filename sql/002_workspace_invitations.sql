-- MOKOOLI Retail Intelligence — invitations and last-owner invariant
-- Apply after 001_saas_tenancy.sql using the migration/owner role.
BEGIN;

CREATE TABLE IF NOT EXISTS workspace_invitations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    email TEXT NOT NULL CHECK (email = lower(trim(email)) AND position('@' in email) > 1),
    role TEXT NOT NULL CHECK (role IN ('admin', 'analyst', 'viewer')),
    token_hash CHAR(64) NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    invited_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'revoked', 'expired')),
    expires_at TIMESTAMPTZ NOT NULL,
    accepted_by TEXT,
    accepted_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (workspace_id, invited_by)
        REFERENCES workspace_memberships(workspace_id, user_id),
    CHECK ((status <> 'accepted') OR (accepted_by IS NOT NULL AND accepted_at IS NOT NULL)),
    CHECK ((status <> 'revoked') OR revoked_at IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_workspace_invitations_workspace_status
    ON workspace_invitations (workspace_id, status, expires_at);
CREATE UNIQUE INDEX IF NOT EXISTS idx_workspace_invitations_one_pending_email
    ON workspace_invitations (workspace_id, email) WHERE status = 'pending';

ALTER TABLE workspace_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_invitations FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS invitation_admin_manage ON workspace_invitations;
CREATE POLICY invitation_admin_manage ON workspace_invitations
    FOR ALL USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    )
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    );

-- Serialize owner-changing operations on the parent workspace row.
CREATE OR REPLACE FUNCTION prevent_last_active_workspace_owner()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    remaining_owners BIGINT;
BEGIN
    -- Cascading workspace deletion must not be blocked by the last-owner guard.
    IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN
        RETURN OLD;
    END IF;

    IF OLD.role = 'owner' AND OLD.status = 'active'
       AND (TG_OP = 'DELETE' OR NEW.role <> 'owner' OR NEW.status <> 'active') THEN
        PERFORM 1 FROM public.workspaces WHERE id = OLD.workspace_id FOR UPDATE;
        SELECT count(*) INTO remaining_owners
        FROM public.workspace_memberships
        WHERE workspace_id = OLD.workspace_id
          AND user_id <> OLD.user_id
          AND role = 'owner' AND status = 'active';
        IF remaining_owners < 1 THEN
            RAISE EXCEPTION 'A workspace must retain at least one active owner'
                USING ERRCODE = '23514';
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION prevent_last_active_workspace_owner() FROM PUBLIC;

DROP TRIGGER IF EXISTS workspace_memberships_last_owner_guard ON workspace_memberships;
CREATE TRIGGER workspace_memberships_last_owner_guard
    BEFORE UPDATE OF role, status OR DELETE ON workspace_memberships
    FOR EACH ROW EXECUTE FUNCTION prevent_last_active_workspace_owner();

COMMIT;
