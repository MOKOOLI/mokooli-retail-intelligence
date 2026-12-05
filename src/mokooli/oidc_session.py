"""Fail-closed adapter for Streamlit's server-validated OIDC session.

Streamlit owns the OIDC protocol (discovery, state, nonce, token validation and
session cookie). This module only normalizes claims exposed by st.user after
that authentication step; it never decodes or trusts a browser-supplied JWT.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import time

from mokooli.identity import IdentityPrincipal, principal_from_oidc_claims


class OIDCConfigurationError(RuntimeError):
    """Raised when OIDC configuration is incomplete or inconsistent."""


@dataclass(frozen=True)
class OIDCConfig:
    issuer: str
    audience: str


def load_oidc_config(secrets: Mapping[str, Any]) -> OIDCConfig | None:
    """Return OIDC config, None only when no OIDC settings are present.

    A partially configured provider is an error, never a reason to fall back
    silently to the unauthenticated pilot.
    """
    auth = secrets.get("auth")
    auth = auth if isinstance(auth, Mapping) else {}

    auth_keys = ("redirect_uri", "cookie_secret", "client_id", "client_secret", "server_metadata_url")
    present = [key for key in auth_keys if auth.get(key)]
    issuer = "https://accounts.google.com"
    if not present:
        return None
    missing = [key for key in auth_keys if not auth.get(key)]
    if missing:
        raise OIDCConfigurationError(
            "Google sign-in configuration is incomplete. Configure redirect_uri, cookie_secret, client_id and client_secret in [auth]."
        )
    metadata_url = auth.get("server_metadata_url")
    if metadata_url != "https://accounts.google.com/.well-known/openid-configuration":
        raise OIDCConfigurationError("Google OIDC discovery URL must use the official accounts.google.com endpoint.")
    audience = auth["client_id"]
    if not isinstance(audience, str) or not audience.strip():
        raise OIDCConfigurationError("OIDC client_id must be a non-empty string.")
    return OIDCConfig(issuer=issuer.strip().rstrip("/"), audience=audience.strip())


def principal_from_streamlit_user(
    user: Any,
    config: OIDCConfig,
    *,
    now: float | None = None,
) -> IdentityPrincipal:
    """Normalize a logged-in st.user object; reject incomplete/untrusted claims."""
    if getattr(user, "is_logged_in", False) is not True:
        raise OIDCConfigurationError("An authenticated Streamlit OIDC session is required.")
    to_dict = getattr(user, "to_dict", None)
    if not callable(to_dict):
        raise OIDCConfigurationError("The authenticated identity claims are unavailable.")
    claims = to_dict()
    if not isinstance(claims, Mapping):
        raise OIDCConfigurationError("The authenticated identity claims are malformed.")
    current_time = time.time() if now is None else now
    issued_at = claims.get("iat")
    expires_at = claims.get("exp")
    if (isinstance(issued_at, bool) or not isinstance(issued_at, (int, float))
            or isinstance(expires_at, bool) or not isinstance(expires_at, (int, float))):
        raise OIDCConfigurationError("The OIDC token must contain numeric iat and exp claims.")
    if issued_at > current_time + 60 or expires_at <= current_time or expires_at <= issued_at:
        raise OIDCConfigurationError("The OIDC identity token is not currently valid.")
    try:
        return principal_from_oidc_claims(
            claims,
            expected_issuer=config.issuer,
            expected_audience=config.audience,
        )
    except ValueError as exc:
        raise OIDCConfigurationError("The authenticated OIDC claims failed validation.") from exc
