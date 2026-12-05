from types import SimpleNamespace

import pytest

from mokooli.oidc_session import (
    OIDCConfig,
    OIDCConfigurationError,
    load_oidc_config,
    principal_from_streamlit_user,
)


def valid_secrets():
    return {
        "auth": {
            "redirect_uri": "https://example.com/oauth2callback",
            "cookie_secret": "long-random-cookie-secret",
            "client_id": "retail-client",
            "client_secret": "provider-secret",
            "server_metadata_url": "https://accounts.google.com/.well-known/openid-configuration",
        },
    }


def test_absent_oidc_configuration_keeps_unconfigured_pilot_state():
    assert load_oidc_config({}) is None


def test_partial_oidc_configuration_fails_closed():
    with pytest.raises(OIDCConfigurationError, match="incomplete"):
        load_oidc_config({"auth": {"client_id": "client"}})


def test_complete_oidc_configuration_returns_non_secret_settings():
    config = load_oidc_config(valid_secrets())
    assert config == OIDCConfig(issuer="https://accounts.google.com", audience="retail-client")
    assert not hasattr(config, "client_secret")


def test_authenticated_streamlit_claims_become_principal():
    user = SimpleNamespace(
        is_logged_in=True,
        to_dict=lambda: {
            "sub": "issuer|user-1",
            "iss": "https://accounts.google.com",
            "aud": "retail-client",
            "email": "Person@example.com",
            "email_verified": True,
            "iat": 900,
            "exp": 1100,
            "name": "Person",
        },
    )
    principal = principal_from_streamlit_user(
        user, OIDCConfig("https://accounts.google.com", "retail-client"), now=1000
    )
    assert principal.subject == "issuer|user-1"
    assert principal.email == "person@example.com"
    assert principal.email_verified is True


def test_logged_out_or_missing_claims_are_rejected():
    config = OIDCConfig("https://accounts.google.com", "retail-client")
    with pytest.raises(OIDCConfigurationError, match="authenticated"):
        principal_from_streamlit_user(SimpleNamespace(is_logged_in=False), config)
    user = SimpleNamespace(is_logged_in=True, to_dict=lambda: {"sub": "user-1"})
    with pytest.raises(OIDCConfigurationError, match="numeric iat and exp"):
        principal_from_streamlit_user(user, config)


def test_issuer_and_audience_mismatch_are_rejected():
    config = OIDCConfig("https://accounts.google.com", "retail-client")
    user = SimpleNamespace(
        is_logged_in=True,
        to_dict=lambda: {
            "sub": "user-1",
            "iss": "https://attacker.example",
            "aud": "other-client",
            "iat": 900,
            "exp": 1100,
        },
    )
    with pytest.raises(OIDCConfigurationError):
        principal_from_streamlit_user(user, config)


def test_expired_or_future_issued_identity_tokens_are_rejected():
    config = OIDCConfig("https://accounts.google.com", "retail-client")
    base = {"sub": "user-1", "iss": "https://accounts.google.com", "aud": "retail-client"}
    for iat, exp in ((900, 999), (1061, 1200), (1100, 1000)):
        claims = {**base, "iat": iat, "exp": exp}
        user = SimpleNamespace(is_logged_in=True, to_dict=lambda claims=claims: claims)
        with pytest.raises(OIDCConfigurationError, match="token"):
            principal_from_streamlit_user(user, config, now=1000)


def test_non_google_discovery_endpoint_is_rejected():
    config = valid_secrets()
    config["auth"]["server_metadata_url"] = "https://attacker.example/.well-known/openid-configuration"
    with pytest.raises(OIDCConfigurationError, match="official"):
        load_oidc_config(config)
