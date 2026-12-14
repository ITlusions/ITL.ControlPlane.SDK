"""Tests for the ITL auth client, the OIDC helpers and the scope registry."""

import os
import stat

import pytest

from itl_controlplane_sdk.auth import client
from itl_controlplane_sdk.auth import oidc
from itl_controlplane_sdk.auth.scopes import REGISTRY

ISSUER = 'https://sts.example.com/realms/itlusions'


@pytest.fixture(autouse=True)
def _fresh_discovery_cache():
    oidc._discovery_cache.clear()
    yield
    oidc._discovery_cache.clear()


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


class _FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError('no JSON body')
        return self._body


def test_controlplane_login_requests_no_admin_optional_scope():
    """controlplane.admin asks only for the default OIDC scopes, not an admin client-scope."""
    from itl_controlplane_sdk.auth import session

    assert session._request_scope('controlplane.admin') == 'openid profile email'
    assert client.resolve('controlplane')[2] == 'openid profile email'


def test_get_token_defaults_to_the_access_token(monkeypatch):
    """Without a token_type, get_token returns the access token, not the ID token."""
    from itl_controlplane_sdk.auth import session

    tokens = {'access_token': 'access-value', 'id_token': 'id-value'}
    monkeypatch.setattr(session, '_verified_session', lambda name, session_id, scope: (
        {'tokens': tokens, 'access_expires_at': 99.0}, {'sub': 'alice', 'exp': 1.0}))
    assert session.get_token('itlc', scope='kubernetes.access') == ('access-value', 99.0)
    assert session.get_token('itlc', token_type='id', scope='kubernetes.access') == ('id-value', 1.0)


def test_get_token_rejects_an_unknown_token_type():
    """A token_type other than 'access' or 'id' is refused, not silently answered with the access token."""
    from itl_controlplane_sdk.auth import session

    with pytest.raises(ValueError):
        session.get_token('itlc', token_type='refresh')


def test_id_token_request_fails_when_the_session_has_none(monkeypatch):
    """Asking for an ID token from a session refreshed without one fails clearly."""
    from itl_controlplane_sdk.auth import session

    monkeypatch.setattr(session, '_verified_session', lambda name, session_id, scope: (
        {'tokens': {'access_token': 'access-value'}, 'access_expires_at': 99.0}, {'sub': 'alice'}))
    with pytest.raises(RuntimeError, match='no ID token'):
        session.get_token('itlc', token_type='id')


def _webfinger_answer(monkeypatch, href):
    def fake_get(url, **kwargs):
        return _FakeResponse(200, {'links': [{'rel': oidc.OIDC_ISSUER_REL, 'href': href}]})

    monkeypatch.setattr(oidc.requests, 'get', fake_get)


def test_webfinger_rejects_an_issuer_on_another_domain(monkeypatch):
    """An issuer whose host is not the identifier domain is refused."""
    _webfinger_answer(monkeypatch, 'https://sts.attacker.example/realms/itlusions')
    with pytest.raises(RuntimeError, match='not the identifier domain'):
        oidc.webfinger_discover_issuer('alice@itlusions.com')


def test_webfinger_accepts_an_issuer_on_the_identifier_domain(monkeypatch):
    """An issuer on the identifier's own domain is returned."""
    _webfinger_answer(monkeypatch, 'https://itlusions.com/realms/itlusions')
    assert oidc.webfinger_discover_issuer('alice@itlusions.com') == 'https://itlusions.com/realms/itlusions'


def test_webfinger_accepts_an_explicitly_allowed_host_only(monkeypatch):
    """A foreign host is accepted only when the caller allow-lists it."""
    _webfinger_answer(monkeypatch, 'https://sts.itlusions.com/realms/itlusions')
    assert oidc.webfinger_discover_issuer('alice@itlusions.com', allowed_hosts=['sts.itlusions.com']) == \
        'https://sts.itlusions.com/realms/itlusions'
    with pytest.raises(RuntimeError):
        oidc.webfinger_discover_issuer('alice@itlusions.com')


def _expired_session():
    return {'id': 'session-1', 'issuer': 'https://sts.example.com/realms/itlusions', 'client_id': 'itl-cli',
            'issuer_ca': None, 'subject': 'alice', 'scope': 'git.push', 'access_expires_at': 0,
            'tokens': {'access_token': 'old-access', 'token_type': 'Bearer', 'refresh_token': 'refresh-1'}}


def _refresh_setup(monkeypatch, stored, userinfo_sub, refreshed_id_token=None):
    from contextlib import nullcontext

    from itl_controlplane_sdk.auth import session

    refreshed = {'access_token': 'new-access', 'token_type': 'Bearer', 'expires_in': 300,
                 'refresh_token': 'refresh-2'}
    if refreshed_id_token is not None:
        refreshed['id_token'] = refreshed_id_token

    class FakeOAuth2Session:
        def __init__(self, *args, **kwargs):
            pass

        def refresh_token(self, url, **kwargs):
            return dict(refreshed)

    stores = []
    monkeypatch.setattr(session, 'session_lock', lambda name, scope=None: nullcontext())
    monkeypatch.setattr(session, 'load', lambda name, scope=None: stored)
    monkeypatch.setattr(session, 'store', lambda name, value, scope=None: stores.append(value))
    monkeypatch.setattr(session, 'OAuth2Session', FakeOAuth2Session)
    monkeypatch.setattr(oidc, 'discover', lambda issuer, issuer_ca=None: {
        'issuer': issuer, 'token_endpoint': 'https://sts.example.com/token',
        'userinfo_endpoint': 'https://sts.example.com/userinfo'})
    monkeypatch.setattr(oidc.requests, 'get', lambda url, **kwargs: _FakeResponse(200, {'sub': userinfo_sub}))
    return session, stores


def test_refresh_without_id_token_accepts_the_same_subject(monkeypatch):
    """A refresh with no ID token keeps the session, drops the expired ID token and checks the subject."""
    import jwt

    stored = _expired_session()
    stored['tokens']['id_token'] = 'expired-id-token'

    def expired(*args, **kwargs):
        raise RuntimeError('ID token verification failed') from jwt.ExpiredSignatureError()

    monkeypatch.setattr(oidc, 'verify_tokens', expired)
    session, stores = _refresh_setup(monkeypatch, stored, userinfo_sub='alice')
    _, claims = session._verified_session('itlc', scope='git.push')
    assert claims == {'sub': 'alice'}
    assert 'id_token' not in stores[-1]['tokens']
    assert stores[-1]['tokens']['access_token'] == 'new-access'


def test_refresh_without_id_token_rejects_a_different_subject(monkeypatch):
    """A refresh with no ID token is refused when the new access token belongs to another subject."""
    session, stores = _refresh_setup(monkeypatch, _expired_session(), userinfo_sub='mallory')
    with pytest.raises(RuntimeError, match='subject does not match'):
        session._verified_session('itlc', scope='git.push')
    assert stores == []


def test_refresh_with_id_token_stays_strictly_verified(monkeypatch):
    """A refresh that returns an ID token still goes through full ID token verification."""
    def rejected(*args, **kwargs):
        raise RuntimeError('ID token verification failed')

    monkeypatch.setattr(oidc, 'verify_tokens', rejected)
    session, stores = _refresh_setup(monkeypatch, _expired_session(), userinfo_sub='alice',
                                     refreshed_id_token='new-id-token')
    with pytest.raises(RuntimeError, match='ID token verification failed'):
        session._verified_session('itlc', scope='git.push')
    assert stores == []


def _logout_setup(monkeypatch, tmp_path, revoke_status, metadata):
    from contextlib import nullcontext

    from itl_controlplane_sdk.auth import session

    deleted = []
    posts = []

    def fake_post(url, data=None, **kwargs):
        posts.append((url, data))
        return _FakeResponse(revoke_status, {})

    monkeypatch.setattr(session, 'require_keyring', lambda: None)
    monkeypatch.setattr(session, 'session_lock', lambda name, scope=None: nullcontext())
    monkeypatch.setattr(session.keyring, 'get_password', lambda service, name: 'key')
    monkeypatch.setattr(session.keyring, 'delete_password', lambda service, name: deleted.append(name))
    monkeypatch.setattr(session, 'load', lambda name, scope=None: {
        'issuer': 'https://sts.example.com/realms/itlusions', 'client_id': 'itl-cli', 'issuer_ca': None,
        'tokens': {'refresh_token': 'refresh-secret'}})
    monkeypatch.setattr(oidc, 'discover', lambda issuer, issuer_ca=None: metadata)
    monkeypatch.setattr(oidc.requests, 'post', fake_post)
    monkeypatch.setattr(session.Path, 'home', lambda: tmp_path)
    path = session.session_path('itlc', 'git.push')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'encrypted')
    return session, deleted, posts, path


def test_logout_deletes_the_local_session_when_revocation_fails(monkeypatch, tmp_path, caplog):
    """A failed revocation logs a warning without the token value and still removes the session."""
    session, deleted, posts, path = _logout_setup(
        monkeypatch, tmp_path, 503, {'revocation_endpoint': 'https://sts.example.com/revoke'})
    session.logout('itlc', 'git.push')
    assert posts == [('https://sts.example.com/revoke',
                      {'token': 'refresh-secret', 'token_type_hint': 'refresh_token', 'client_id': 'itl-cli'})]
    assert deleted == ['itlc']
    assert not path.exists()
    assert 'Could not revoke' in caplog.text
    assert 'refresh-secret' not in caplog.text


def test_logout_skips_revocation_without_a_revocation_endpoint(monkeypatch, tmp_path):
    """Without a revocation_endpoint in discovery nothing is posted, and the session is still removed."""
    session, deleted, posts, path = _logout_setup(monkeypatch, tmp_path, 200, {})
    session.logout('itlc', 'git.push')
    assert posts == []
    assert deleted == ['itlc']
    assert not path.exists()


def test_webfinger_rejects_suffix_and_prefix_lookalikes(monkeypatch):
    """The issuer host must equal the identifier domain, not merely end with it or contain it."""
    for href in ('https://evil-itlusions.com/realms/itlusions',
                 'https://itlusions.com.evil.example/realms/itlusions',
                 'https://sub.itlusions.com/realms/itlusions'):
        _webfinger_answer(monkeypatch, href)
        with pytest.raises(RuntimeError, match='not the identifier domain'):
            oidc.webfinger_discover_issuer('alice@itlusions.com')


def test_webfinger_allow_list_matches_hosts_exactly(monkeypatch):
    """An allow-listed host does not admit a lookalike of it."""
    _webfinger_answer(monkeypatch, 'https://evil-sts.itlusions.com/realms/itlusions')
    with pytest.raises(RuntimeError, match='not the identifier domain'):
        oidc.webfinger_discover_issuer('alice@itlusions.com', allowed_hosts=['sts.itlusions.com'])


def test_webfinger_allowed_hosts_defaults_to_empty():
    """Without an explicit allow-list only the identifier's own domain is accepted."""
    import inspect

    assert inspect.signature(oidc.webfinger_discover_issuer).parameters['allowed_hosts'].default == ()


def _discovery_answer(monkeypatch, calls, status=200):
    def fake_get(url, **kwargs):
        calls.append(kwargs.get('verify'))
        issuer = url.removesuffix('/.well-known/openid-configuration')
        return _FakeResponse(status, {'issuer': issuer, 'authorization_endpoint': issuer + '/auth',
                                      'token_endpoint': issuer + '/token', 'jwks_uri': issuer + '/jwks'})

    monkeypatch.setattr(oidc.requests, 'get', fake_get)


def test_discovery_is_cached_per_issuer_and_ca(monkeypatch):
    """A repeat discovery in the same process reuses the result; a different CA is fetched again."""
    calls = []
    _discovery_answer(monkeypatch, calls)
    oidc.discover(ISSUER)
    oidc.discover(ISSUER)
    assert len(calls) == 1
    oidc.discover(ISSUER, '/etc/issuer-ca.pem')
    assert len(calls) == 2
    assert calls[-1] == '/etc/issuer-ca.pem'


def test_failed_discovery_is_not_cached(monkeypatch):
    """Errors are never cached, so the next call fetches again."""
    calls = []
    _discovery_answer(monkeypatch, calls, status=503)
    for _ in range(2):
        with pytest.raises(RuntimeError, match='OIDC discovery failed'):
            oidc.discover(ISSUER)
    assert len(calls) == 2


def test_discovery_cache_expires_and_stays_bounded(monkeypatch):
    """Cached metadata expires after DISCOVERY_TTL, and the cache never holds more than its bound."""
    import types

    calls = []
    _discovery_answer(monkeypatch, calls)
    now = [1000.0]
    monkeypatch.setattr(oidc, 'time', types.SimpleNamespace(monotonic=lambda: now[0]))
    oidc.discover(ISSUER)
    now[0] += oidc.DISCOVERY_TTL + 1
    oidc.discover(ISSUER)
    assert len(calls) == 2
    for index in range(oidc.DISCOVERY_CACHE_SIZE + 5):
        oidc.discover(f'https://sts{index}.example.com/realms/itlusions')
    assert len(oidc._discovery_cache) == oidc.DISCOVERY_CACHE_SIZE


def test_refresh_without_id_token_needs_a_userinfo_endpoint(monkeypatch):
    """Without a userinfo endpoint the refreshed access token cannot be checked, so the refresh is refused."""
    session, stores = _refresh_setup(monkeypatch, _expired_session(), userinfo_sub='alice')
    monkeypatch.setattr(oidc, 'discover', lambda issuer, issuer_ca=None: {
        'issuer': issuer, 'token_endpoint': 'https://sts.example.com/token'})
    with pytest.raises(RuntimeError, match='no userinfo endpoint'):
        session._verified_session('itlc', scope='git.push')
    assert stores == []


def _store_setup(monkeypatch, tmp_path):
    from itl_controlplane_sdk.auth import session

    values = {}
    monkeypatch.setattr(session, 'require_keyring', lambda: None)
    monkeypatch.setattr(session.keyring, 'get_password', lambda service, name: values.get((service, name)))
    monkeypatch.setattr(session.keyring, 'set_password',
                        lambda service, name, value: values.__setitem__((service, name), value))
    monkeypatch.setattr(session.Path, 'home', lambda: tmp_path)
    return session


@pytest.mark.skipif(os.name == 'nt', reason='POSIX file modes do not apply on Windows')
def test_session_directories_are_private_on_posix(monkeypatch, tmp_path):
    """The session and lock directories are created with mode 0700."""
    session = _store_setup(monkeypatch, tmp_path)
    session.store('itlc', {'access_token': 'value'}, 'git.push')
    with session.session_lock('itlc', 'git.push'):
        pass
    assert stat.S_IMODE(session.session_path('itlc', 'git.push').parent.stat().st_mode) == 0o700
    assert stat.S_IMODE((tmp_path / '.itl' / 'locks').stat().st_mode) == 0o700


@pytest.mark.skipif(os.name != 'nt', reason='Windows only')
def test_session_directory_is_created_without_a_posix_mode_check_on_windows(monkeypatch, tmp_path):
    """On Windows the directory is created; the POSIX mode assertion above is skipped."""
    session = _store_setup(monkeypatch, tmp_path)
    session.store('itlc', {'access_token': 'value'}, 'git.push')
    assert session.session_path('itlc', 'git.push').parent.is_dir()
