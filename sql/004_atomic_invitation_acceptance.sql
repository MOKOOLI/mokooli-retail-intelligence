-- MOKOOLI Retail Intelligence — atomic invitation acceptance
-- Apply after migrations 001–003 using a dedicated non-login BYPASSRLS function-owner role with narrowly scoped table privileges.
--
-- IMPORTANT: FORCE ROW LEVEL SECURITY is enabled on these tables. The
-- SECURITY DEFINER function owner must be a dedicated, non-login BYPASSRLS
-- role with only the table/sequence privileges required by this function.
-- Do not make the application runtime role a member of that role.
BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = current_user AND rolbypassrls
    ) THEN
        RAISE EXCEPTION
            'Migration must be applied by a BYPASSRLS role so the narrowly scoped acceptance function can operate under FORCE RLS';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION accept_workspace_invitation(
    p_token_hash CHAR(64)
)
RETURNS TABLE (workspace_id UUID, assigned_role TEXT)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
SET row_security = off
AS $$
DECLARE
    trusted_user_id TEXT;
    trusted_email TEXT;
    trusted_email_verified TEXT;
    invitation RECORD;
BEGIN
    trusted_user_id := NULLIF(current_setting('app.user_id', true), '');
    trusted_email := lower(trim(NULLIF(current_setting('app.email', true), '')));
    trusted_email_verified := NULLIF(current_setting('app.email_verified', true), '');

    IF trusted_user_id IS NULL OR trusted_email IS NULL
       OR trusted_email_verified IS DISTINCT FROM 'true' THEN
        RAISE EXCEPTION 'A trusted user identity and verified email are required'
            USING ERRCODE = '42501';
    END IF;

    IF p_token_hash IS NULL OR p_token_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'Invitation is invalid or unavailable'
            USING ERRCODE = '22023';
    END IF;

    SELECT wi.id, wi.workspace_id, wi.email, wi.role, wi.token_hash, wi.status, wi.expires_at, wi.created_at
    INTO invitation
    FROM public.workspace_invitations AS wi
    WHERE wi.token_hash = p_token_hash
    FOR UPDATE;

    IF NOT FOUND
       OR invitation.status <> 'pending'
       OR invitation.expires_at <= now()
       OR invitation.email <> trusted_email THEN
        RAISE EXCEPTION 'Invitation is invalid, expired, or unavailable'
            USING ERRCODE = '42501';
    END IF;

    -- A user cannot use an invitation to overwrite or reactivate an existing
    -- workspace membership; an administrator must manage that membership.
    IF EXISTS (
        SELECT 1
        FROM public.workspace_memberships AS membership
        WHERE membership.workspace_id = invitation.workspace_id
          AND membership.user_id = trusted_user_id
    ) THEN
        RAISE EXCEPTION 'A workspace membership already exists'
            USING ERRCODE = '23505';
    END IF;

    INSERT INTO public.workspace_memberships (
        workspace_id, user_id, role, status, invited_at, joined_at
    )
    VALUES (
        invitation.workspace_id, trusted_user_id, invitation.role,
        'active', invitation.created_at, now()
    );

    UPDATE public.workspace_invitations
    SET status = 'accepted',
        accepted_by = trusted_user_id,
        accepted_at = now()
    WHERE id = invitation.id;

    INSERT INTO public.audit_events (
        workspace_id, actor_user_id, action, resource_type,
        resource_id, metadata
    )
    VALUES (
        invitation.workspace_id, trusted_user_id,
        'workspace.invitation.accepted', 'invitation',
        invitation.id::text,
        jsonb_build_object('invitation_id', invitation.id::text, 'status', 'accepted')
    );

    RETURN QUERY SELECT invitation.workspace_id, invitation.role;
END;
$$;

REVOKE ALL ON FUNCTION accept_workspace_invitation(CHAR(64)) FROM PUBLIC;
COMMENT ON FUNCTION accept_workspace_invitation(CHAR(64)) IS
    'Atomically accepts one pending invitation using trusted transaction-local OIDC identity context. Grant EXECUTE only to the trusted server runtime role.';

COMMIT;
