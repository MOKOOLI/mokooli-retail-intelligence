-- MOKOOLI Retail Intelligence — PostgreSQL SaaS tenancy foundation
-- Apply only to a dedicated PostgreSQL database after backup/review.
-- The application must set app.user_id and app.workspace_id inside each
-- transaction after authenticating the user and verifying membership.
-- Never expose the database credential to browsers or untrusted clients.

BEGIN;

CREATE TABLE IF NOT EXISTS workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 160),
    slug TEXT NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
    default_currency CHAR(3) NOT NULL DEFAULT 'EUR',
    timezone TEXT NOT NULL DEFAULT 'UTC',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS workspace_memberships (
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL CHECK (length(trim(user_id)) > 0),
    role TEXT NOT NULL CHECK (role IN ('owner', 'admin', 'analyst', 'viewer')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('invited', 'active', 'suspended')),
    invited_at TIMESTAMPTZ,
    joined_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (workspace_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_workspace_memberships_user
    ON workspace_memberships (user_id, status);

CREATE TABLE IF NOT EXISTS stores (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 160),
    platform TEXT NOT NULL CHECK (platform IN ('csv', 'woocommerce', 'shopify', 'pos', 'other')),
    external_store_id TEXT,
    currency CHAR(3) NOT NULL DEFAULT 'EUR',
    timezone TEXT NOT NULL DEFAULT 'UTC',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'disconnected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (workspace_id, id),
    UNIQUE (workspace_id, platform, external_store_id)
);

CREATE INDEX IF NOT EXISTS idx_stores_workspace ON stores (workspace_id);

-- Store only a vault/KMS reference here, never a raw OAuth token or secret.
CREATE TABLE IF NOT EXISTS connector_credentials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    store_id UUID NOT NULL,
    provider TEXT NOT NULL,
    secret_reference TEXT NOT NULL,
    granted_scopes TEXT[] NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'revoked', 'expired', 'error')),
    last_rotated_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (workspace_id, store_id) REFERENCES stores(workspace_id, id) ON DELETE CASCADE,
    UNIQUE (workspace_id, store_id, provider)
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    store_id UUID NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled')),
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    rows_read BIGINT NOT NULL DEFAULT 0 CHECK (rows_read >= 0),
    rows_written BIGINT NOT NULL DEFAULT 0 CHECK (rows_written >= 0),
    rows_rejected BIGINT NOT NULL DEFAULT 0 CHECK (rows_rejected >= 0),
    safe_error_summary TEXT,
    checkpoint_reference TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (workspace_id, store_id) REFERENCES stores(workspace_id, id) ON DELETE CASCADE,
    CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);

CREATE INDEX IF NOT EXISTS idx_sync_runs_store_created
    ON sync_runs (workspace_id, store_id, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    actor_user_id TEXT,
    action TEXT NOT NULL CHECK (length(trim(action)) > 0),
    resource_type TEXT NOT NULL,
    resource_id TEXT,
    request_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_workspace_created
    ON audit_events (workspace_id, created_at DESC);

-- SECURITY DEFINER avoids recursive membership-table RLS evaluation.
-- A fixed search_path and fully qualified table name prevent object shadowing.
CREATE OR REPLACE FUNCTION workspace_user_has_role(
    target_workspace UUID,
    target_user TEXT,
    allowed_roles TEXT[] DEFAULT ARRAY['owner', 'admin', 'analyst', 'viewer']
) RETURNS BOOLEAN
LANGUAGE SQL
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.workspace_memberships AS membership
        WHERE membership.workspace_id = target_workspace
          AND membership.user_id = target_user
          AND membership.status = 'active'
          AND membership.role = ANY(allowed_roles)
    );
$$;

REVOKE ALL ON FUNCTION workspace_user_has_role(UUID, TEXT, TEXT[]) FROM PUBLIC;

ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspaces FORCE ROW LEVEL SECURITY;
ALTER TABLE workspace_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_memberships FORCE ROW LEVEL SECURITY;
ALTER TABLE stores ENABLE ROW LEVEL SECURITY;
ALTER TABLE stores FORCE ROW LEVEL SECURITY;
ALTER TABLE connector_credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE connector_credentials FORCE ROW LEVEL SECURITY;
ALTER TABLE sync_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE sync_runs FORCE ROW LEVEL SECURITY;
ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS workspace_member_read ON workspaces;
CREATE POLICY workspace_member_read ON workspaces
    FOR SELECT USING (
        id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(id, current_setting('app.user_id', true))
    );

DROP POLICY IF EXISTS workspace_owner_update ON workspaces;
CREATE POLICY workspace_owner_update ON workspaces
    FOR UPDATE USING (
        id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(id, current_setting('app.user_id', true), ARRAY['owner'])
    )
    WITH CHECK (
        id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(id, current_setting('app.user_id', true), ARRAY['owner'])
    );

DROP POLICY IF EXISTS membership_same_workspace_read ON workspace_memberships;
CREATE POLICY membership_same_workspace_read ON workspace_memberships
    FOR SELECT USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true))
    );

DROP POLICY IF EXISTS membership_admin_manage ON workspace_memberships;
CREATE POLICY membership_admin_manage ON workspace_memberships
    FOR ALL USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    )
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    );

DROP POLICY IF EXISTS stores_member_access ON stores;
CREATE POLICY stores_member_access ON stores
    FOR ALL USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true))
    )
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    );

DROP POLICY IF EXISTS credentials_admin_access ON connector_credentials;
CREATE POLICY credentials_admin_access ON connector_credentials
    FOR ALL USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    )
    WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    );

DROP POLICY IF EXISTS sync_runs_member_read ON sync_runs;
CREATE POLICY sync_runs_member_read ON sync_runs
    FOR SELECT USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true))
    );

DROP POLICY IF EXISTS sync_runs_admin_write ON sync_runs;
CREATE POLICY sync_runs_admin_write ON sync_runs
    FOR INSERT WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    );

DROP POLICY IF EXISTS audit_events_member_read ON audit_events;
CREATE POLICY audit_events_member_read ON audit_events
    FOR SELECT USING (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true))
    );

DROP POLICY IF EXISTS audit_events_admin_insert ON audit_events;
CREATE POLICY audit_events_admin_insert ON audit_events
    FOR INSERT WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND workspace_user_has_role(workspace_id, current_setting('app.user_id', true), ARRAY['owner', 'admin'])
    );

COMMIT;
