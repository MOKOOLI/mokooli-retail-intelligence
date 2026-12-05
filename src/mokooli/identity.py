"""Trusted identity normalization for the Streamlit OIDC boundary.

This module does not authenticate users. Streamlit's OIDC integration must
validate the provider response first; this module then validates the claims
the application relies on and deliberately treats workspace roles as
database-owned authorization data, never as identity-provider claims.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


class IdentityError(ValueError):
    """Raised when an authenticated identity is missing required trusted claims."""


@dataclass(frozen=True)
class IdentityPrincipal:
    subject: str
    issuer: str
    email: str | None = None
    display_name: str | None = None
    email_verified: bool = False


def principal_from_oidc_claims(
    claims: Mapping[str, Any],
    *,
    expected_issuer: str,
    expected_audience: str,
) -> IdentityPrincipal:
    """Build a principal from claims already validated by the OIDC client."""
    if not expected_issuer.strip() or not expected_audience.strip():
        raise IdentityError("Expected OIDC issuer and audience must be configured.")

    subject = claims.get("sub")
    issuer = claims.get("iss")
    audience = claims.get("aud")

    if not isinstance(subject, str) or not subject.strip():
        raise IdentityError("OIDC subject (sub) is required.")
    if not isinstance(issuer, str) or issuer.rstrip("/") != expected_issuer.rstrip("/"):
        raise IdentityError("OIDC issuer does not match the configured issuer.")

    audiences = audience if isinstance(audience, (list, tuple)) else [audience]
    if expected_audience not in audiences:
        raise IdentityError("OIDC audience does not include this application.")

    email = claims.get("email")
    display_name = claims.get("name")
    return IdentityPrincipal(
        subject=subject.strip(),
        issuer=issuer.rstrip("/"),
        email=email.strip().lower() if isinstance(email, str) and email.strip() else None,
        display_name=display_name.strip() if isinstance(display_name, str) and display_name.strip() else None,
        email_verified=claims.get("email_verified") is True,
    )
