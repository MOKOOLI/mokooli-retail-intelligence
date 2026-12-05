-- MOKOOLI Retail Intelligence — audit event hardening
-- Apply after 001_saas_tenancy.sql and 002_workspace_invitations.sql.
-- The runtime application role must not own these tables or hold TRUNCATE,
-- ALTER, DROP, trigger-disable, or migration privileges.
BEGIN;

-- Bind the actor recorded in the event to the identity set by the trusted
-- server-side authorization transaction. A caller cannot attribute an event
-- to another user while still satisfying this policy.
DROP POLICY IF EXISTS audit_events_admin_insert ON audit_events;
CREATE POLICY audit_events_admin_insert ON audit_events
    FOR INSERT WITH CHECK (
        workspace_id = NULLIF(current_setting('app.workspace_id', true), '')::uuid
        AND actor_user_id = NULLIF(current_setting('app.user_id', true), '')
        AND workspace_user_has_role(
            workspace_id,
            current_setting('app.user_id', true),
            ARRAY['owner', 'admin']
        )
    );

-- Audit events are append-only for application/runtime roles.
CREATE OR REPLACE FUNCTION prevent_audit_event_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
BEGIN
    RAISE EXCEPTION 'Audit events are immutable'
        USING ERRCODE = '55000';
END;
$$;

REVOKE ALL ON FUNCTION prevent_audit_event_mutation() FROM PUBLIC;

DROP TRIGGER IF EXISTS audit_events_immutable ON audit_events;
CREATE TRIGGER audit_events_immutable
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_mutation();

COMMENT ON TABLE audit_events IS
    'Append-only workspace audit trail. Runtime role must not own table or hold TRUNCATE/DDL privileges.';

COMMIT;
