"""Minimal, privacy-conscious workspace audit event writer.

Call only inside an active authorized workspace transaction. The database RLS
policy remains the final enforcement layer; this module adds application-side
role, actor, workspace and metadata validation.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from mokooli.access_control import (
    AccessDenied,
    WorkspacePermission,
    require_workspace_permission,
)
from mokooli.postgres import AuthorizedWorkspace

_ACTION_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*){1,3}$")
_RESOURCE_TYPES = frozenset({
    "workspace", "member", "invitation", "store", "connector",
    "export", "data_import", "billing",
})
_METADATA_KEYS = frozenset({
    "target_user_id", "target_role", "invitation_id", "resource_label",
    "reason_code", "provider", "status", "count",
})
_SENSITIVE_KEY_PARTS = (
    "email", "token", "secret", "password", "credential", "authorization",
    "cookie", "phone", "address", "card",
)


@dataclass(frozen=True)
class AuditEvent:
    event_id: int
    created_at: datetime | None


def _safe_metadata(metadata: Mapping[str, Any] | None) -> str:
    if metadata is None:
        metadata = {}
    if not isinstance(metadata, Mapping) or len(metadata) > 20:
        raise ValueError("Audit metadata must be a mapping with at most 20 fields.")
    cleaned: dict[str, str | int | float | bool | None] = {}
    for key, value in metadata.items():
        if not isinstance(key, str) or key not in _METADATA_KEYS:
            raise ValueError("Audit metadata contains an unsupported field.")
        if any(part in key.lower() for part in _SENSITIVE_KEY_PARTS):
            raise ValueError("Sensitive fields are not permitted in audit metadata.")
        if value is not None and not isinstance(value, (str, int, float, bool)):
            raise ValueError("Audit metadata values must be scalar.")
        if isinstance(value, str) and len(value) > 256:
            raise ValueError("Audit metadata string values must be at most 256 characters.")
        if isinstance(value, float) and (value != value or abs(value) == float("inf")):
            raise ValueError("Audit metadata cannot contain non-finite numbers.")
        cleaned[key] = value
    return json.dumps(cleaned, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def record_audit_event(
    authorized: AuthorizedWorkspace,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    request_id: str | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> AuditEvent:
    """Insert one audit event using the actor/workspace from authorization."""
    membership = authorized.membership
    require_workspace_permission(
        membership,
        expected_workspace_id=membership.workspace_id,
        permission=WorkspacePermission.MANAGE_MEMBERS,
    )
    if not isinstance(action, str) or not _ACTION_RE.fullmatch(action):
        raise ValueError("Audit action must be a namespaced lowercase identifier.")
    if resource_type not in _RESOURCE_TYPES:
        raise ValueError("Unsupported audit resource type.")
    for label, value in (("resource_id", resource_id), ("request_id", request_id)):
        if value is not None and (not isinstance(value, str) or len(value) > 128):
            raise ValueError(f"{label} must be a string of at most 128 characters.")
    metadata_json = _safe_metadata(metadata)
    row = authorized.connection.execute(
        """
        INSERT INTO audit_events (
            workspace_id, actor_user_id, action, resource_type,
            resource_id, request_id, metadata
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb)
        RETURNING id, created_at
        """,
        (
            membership.workspace_id,
            membership.user_id,
            action,
            resource_type,
            resource_id,
            request_id,
            metadata_json,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("The audit event insert did not return an event identifier.")
    return AuditEvent(event_id=int(row[0]), created_at=row[1])
