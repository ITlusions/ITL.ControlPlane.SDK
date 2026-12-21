"""Tests for the itlc Plugin base class's shared conveniences (cli_name/usage/event_name/token)."""

import pytest

from itl_controlplane_sdk.plugin.base import EventNames, Plugin, cli_name, event_name, usage


class _DummyPlugin(Plugin):
    def build(self):
        raise NotImplementedError


@pytest.fixture(autouse=True)
def _clean_cli_name_env(monkeypatch):
    monkeypatch.delenv("ITLC_CLI_NAME", raising=False)


def test_cli_name_defaults_to_itlc():
    assert cli_name() == "itlc"


def test_cli_name_env_override():
    import os

    os.environ["ITLC_CLI_NAME"] = "mycli"
    try:
        assert cli_name() == "mycli"
    finally:
        del os.environ["ITLC_CLI_NAME"]


def test_usage_joins_cli_name_and_parts():
    assert usage("plugins", "install", "arm") == "itlc plugins install arm"


def test_event_name_builds_dotted_name():
    assert event_name("argocd", "invoked") == "argocd.invoked"


def test_event_names_exposes_constants_and_frozenset():
    events = EventNames("argocd", "invoked", "completed", "binary_installed")
    assert events.INVOKED == "argocd.invoked"
    assert events.COMPLETED == "argocd.completed"
    assert events.BINARY_INSTALLED == "argocd.binary_installed"
    assert events.names == frozenset({"argocd.invoked", "argocd.completed", "argocd.binary_installed"})


def test_plugin_instance_exposes_cli_name_and_usage():
    plugin = _DummyPlugin()
    assert plugin.cli_name == "itlc"
    assert plugin.usage("login") == "itlc login"


def test_token_raises_actionable_error_when_not_logged_in(monkeypatch):
    from itl_controlplane_sdk.auth import session as auth_session

    def _raise_not_logged_in(name, token_type="id", session_id=None, scope=None):
        raise RuntimeError(f"No CLI session named {name!r} for scope {scope!r}; log in first")

    monkeypatch.setattr(auth_session, "get_token", _raise_not_logged_in)
    plugin = _DummyPlugin()
    with pytest.raises(RuntimeError, match=r"itlc login --scope pulumi\.write"):
        plugin.token("pulumi.write")


def test_token_returns_access_token_when_logged_in(monkeypatch):
    from itl_controlplane_sdk.auth import session as auth_session

    def _fake_get_token(name, token_type="id", session_id=None, scope=None):
        assert name == "itlc"
        assert token_type == "access"
        assert scope == "pulumi.write"
        return "fake-access-token", 1234567890.0

    monkeypatch.setattr(auth_session, "get_token", _fake_get_token)
    plugin = _DummyPlugin()
    assert plugin.token("pulumi.write") == "fake-access-token"
