"""Tests for the ITL auth client, the OIDC helpers and the scope registry."""

import pytest

from itl_controlplane_sdk.auth import client
from itl_controlplane_sdk.auth import oidc
from itl_controlplane_sdk.auth.scopes import REGISTRY


def test_bare_resource_name_resolves_to_default_action():
    """A bare resource name resolves to its default action's client."""
    full_name, client_id, request_scope = client.resolve("git")
    assert full_name == "git.push"
    assert client_id == "forgejo"
    assert request_scope == "openid profile email"


def test_scope_with_optional_client_scope_requests_it():
    """An action with an optional client-scope requests that scope by name."""
    _, client_id, request_scope = client.resolve("packages.write")
    assert client_id == "forgejo-packages-write"
    assert request_scope == "forgejo-packages-write"


def test_kubernetes_access_uses_the_kubernetes_oidc_client():
    """kubernetes.access is registered against the kubernetes-oidc client."""
    full_name, client_id, _ = client.resolve("kubernetes.access")
    assert full_name == "kubernetes.access"
    assert client_id == "kubernetes-oidc"


def test_resource_id_resolves_to_the_same_scope_as_its_name():
    """A resource_id resolves to the same scope as the resource's bare name."""
    git = REGISTRY.resource("git")
    assert REGISTRY.resolve(git.resource_id)[0] == "git.push"


def test_unknown_scope_is_rejected():
    """An unregistered scope name raises KeyError instead of resolving to something else."""
    with pytest.raises(KeyError):
        client.resolve("does-not-exist")


def test_issuer_strips_trailing_slash():
    """The issuer URL is built from the realm without a double slash."""
    assert client.issuer_for("https://sts.example.com/", "realm") == "https://sts.example.com/realms/realm"


def test_scope_without_session_is_not_logged_in():
    """Without a stored session, every lookup reports 'not logged in'."""
    assert client.is_logged_in("packages.read") is False
    assert client.access_token("packages.read") is None
    assert client.token_with_expiry("packages.read", "id") is None
    assert client.identity("packages.read") is None


def test_logout_without_session_reports_nothing_removed():
    """logout returns False when there was no session to remove."""
    assert client.logout("packages.read") is False


def test_https_is_required_for_endpoints():
    """Plain HTTP and URLs with credentials are rejected."""
    assert oidc.require_https("https://sts.example.com/x", "Issuer") == "https://sts.example.com/x"
    with pytest.raises(RuntimeError):
        oidc.require_https("http://sts.example.com/x", "Issuer")
    with pytest.raises(RuntimeError):
        oidc.require_https("https://user:secret@sts.example.com/x", "Issuer")


def test_unadvertised_scope_is_rejected_before_login():
    """A requested scope missing from scopes_supported fails before any login starts."""
    metadata = {"scopes_supported": ["openid", "profile"]}
    with pytest.raises(RuntimeError, match="forgejo-packages-read"):
        oidc.ensure_scope_supported("openid forgejo-packages-read", metadata)


def test_issuer_without_scope_list_is_accepted():
    """An issuer that publishes no scopes_supported is not rejected."""
    assert oidc.supported_scopes({}) is None
    oidc.ensure_scope_supported("openid profile email", {})


def test_session_name_must_be_a_plain_identifier():
    """Session names with path or separator characters are refused."""
    from itl_controlplane_sdk.auth import session

    with pytest.raises(RuntimeError):
        session.service_name("../evil", "identity")
