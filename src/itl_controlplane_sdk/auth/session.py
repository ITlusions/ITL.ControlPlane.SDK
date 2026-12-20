"""Named OIDC sessions backed by the configured system keyring."""

import hashlib
import json
import logging
import os
import re
import secrets
import tempfile
import time
import uuid
import webbrowser
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import keyring
import keyring.core
import jwt
from authlib.integrations.requests_client import OAuth2Session
from cryptography.fernet import Fernet, InvalidToken
from filelock import FileLock

from itl_controlplane_sdk.auth import oidc as auth
from itl_controlplane_sdk.auth.scopes import REGISTRY

logger = logging.getLogger(__name__)

# Also keys the keyring entry of default-scope sessions; changing it orphans stored sessions.
DEFAULT_LOGIN_SCOPE = 'controlplane.admin'


def _request_scope(scope):
    # Actions without an optional client-scope request the default OIDC scopes.
    action = REGISTRY.resolve(scope)[2]
    return action.request_scope or 'openid profile email'


SERVICE = 'itl-controlplane-sdk.oidc.sessions'

NAME_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')


def _identity(name, scope):
    # One CLI session name can be logged in under several scopes at once (e.g. the default
    # 'identity' scope for Kubernetes access and a separate one for a different API) without
    # one clobbering another's cached tokens - each (name, scope) pair gets its own keyring
    # entry and session file, hashed together rather than as a delimited string so no separator
    # choice could ever let one of the two fields bleed into the other.
    if not NAME_PATTERN.fullmatch(name):
        raise RuntimeError('Session name must contain only letters, numbers, dots, underscores or hyphens')
    if not NAME_PATTERN.fullmatch(scope):
        raise RuntimeError('Scope name must contain only letters, numbers, dots, underscores or hyphens')
    return hashlib.sha256(f'{name}\x00{scope}'.encode('utf-8')).hexdigest()


def service_name(name, scope=DEFAULT_LOGIN_SCOPE):
    return SERVICE + '.' + _identity(name, scope)


def session_path(name, scope=DEFAULT_LOGIN_SCOPE):
    return Path.home() / '.itl' / 'sessions' / _identity(name, scope)


def require_keyring():
    if not keyring.core.recommended(keyring.get_keyring()):
        raise RuntimeError('A usable system keyring is required; on Linux configure and unlock a Secret Service keyring')


@contextmanager
def session_lock(name, scope=DEFAULT_LOGIN_SCOPE):
    directory = Path.home() / '.itl' / 'locks'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_name = _identity(name, scope) + '.lock'
    with FileLock(str(directory / lock_name), timeout=10):
        yield


def load(name, scope=DEFAULT_LOGIN_SCOPE):
    require_keyring()
    key = keyring.get_password(service_name(name, scope), name)
    if key is None:
        raise RuntimeError(f'No CLI session named {name!r} for scope {scope!r}; log in first')
    try:
        value = Fernet(key.encode('ascii')).decrypt(session_path(name, scope).read_bytes())
        session = json.loads(value)
        if not isinstance(session, dict):
            raise ValueError
    except (ValueError, UnicodeError, InvalidToken, OSError) as error:
        raise RuntimeError('Stored CLI session is invalid') from error
    return session


def store(name, session, scope=DEFAULT_LOGIN_SCOPE):
    require_keyring()
    service = service_name(name, scope)
    key = keyring.get_password(service, name)
    new_key = key is None
    if new_key:
        key = Fernet.generate_key().decode('ascii')
        keyring.set_password(service, name, key)
        if keyring.get_password(service, name) != key:
            raise RuntimeError('The configured keyring did not persist the session key')
    temporary = None
    try:
        encrypted = Fernet(key.encode('ascii')).encrypt(json.dumps(session, separators=(',', ':')).encode('utf-8'))
        path = session_path(name, scope)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
            temporary = Path(file.name)
            file.write(encrypted)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except Exception:
        if new_key:
            keyring.delete_password(service, name)
        raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


# Each port must be registered as a redirect URI on the client in Keycloak
# (http://localhost:<port>/callback), because OAuth2 compares redirect_uri literally.
BROWSER_LOGIN_PORTS = (8765, 8766, 8767, 8768)


def _bind_callback_server(handler, ports):
    """Binds the loopback callback server on the first free port in ports.

    Raises a clear error when every port is busy, instead of waiting for a
    redirect that another process on the port would answer with a 404."""
    for candidate in ports:
        try:
            return candidate, HTTPServer(('127.0.0.1', candidate), handler)
        except OSError:
            continue
    raise RuntimeError(
        f'Browser login needs a free local callback port, but all of {list(ports)} are in use. '
        'Close the process listening on one of them and retry.')


def browser_login(metadata, client_id, issuer_ca=None, port=None, trailing_slash=False,
                   request_scope='openid profile email'):
    verifier = secrets.token_urlsafe(64)
    nonce = secrets.token_urlsafe(32)
    # Matches itl-cli's actual registered Keycloak redirect URI exactly -
    # OAuth2 redirect_uri matching is a literal string compare, so host
    # Two registered shapes exist. An explicit port keeps the shape that port's
    # client was registered with (127.0.0.1, root path). The default uses the
    # itl-cli client's shape: localhost with /callback, on a fixed port list.
    if port is None:
        ports = BROWSER_LOGIN_PORTS
        redirect_host = 'localhost'
        accepted_path = '/callback' + ('/' if trailing_slash else '')
        redirect_path = accepted_path
    else:
        ports = (port,)
        redirect_host = '127.0.0.1'
        accepted_path = '/'
        redirect_path = '/' if trailing_slash else ''
    callback = {}
    expected = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            request = urlsplit(self.path)
            if request.path != accepted_path:
                self.send_error(404)
                return
            values = parse_qs(request.query)
            if values.get('state') != [expected['state']]:
                self.send_error(400, 'Invalid login state')
                return
            callback.update(values)
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.end_headers()
            self.wfile.write(b'Login response received. You can close this window.')

        def log_message(self, format, *args):
            return

    chosen_port, server = _bind_callback_server(CallbackHandler, ports)
    redirect_uri = f'http://{redirect_host}:{chosen_port}{redirect_path}'
    oauth = OAuth2Session(client_id, token_endpoint_auth_method='none', redirect_uri=redirect_uri,  # nosec B106 - false positive: string literal is not a credential
                          scope=request_scope, code_challenge_method='S256')
    url, state = oauth.create_authorization_url(metadata['authorization_endpoint'],
                                                 code_verifier=verifier, nonce=nonce)
    expected['state'] = state
    with server:
        print(f'Open this URL to sign in: {url}', flush=True)
        webbrowser.open(url)
        # 10 minutes, not 180s - a first-ever login through a broker (GitHub,
        # Azure) that needs "verify your email to link this account" sends
        # the user away to check their inbox before the redirect ever comes
        # back. A short deadline here means the local callback server has
        # already given up by the time they click that email's link,
        # surfacing as a broken-looking redirect with nothing listening on
        # it - confirmed live, not hypothetical.
        deadline = time.monotonic() + 600
        while not callback:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError('Browser login timed out')
            server.timeout = remaining
            server.handle_request()
    if callback.get('error'):
        raise RuntimeError('The identity provider rejected the login request')
    if len(callback.get('code', [])) != 1 or not callback['code'][0]:
        raise RuntimeError('Browser login response has no authorization code')
    tokens = oauth.fetch_token(metadata['token_endpoint'], code=callback['code'][0],
                               code_verifier=verifier, verify=issuer_ca or True,
                               allow_redirects=False, timeout=auth.TIMEOUT)
    return dict(tokens), nonce


def login(name, issuer, client_id, mode, issuer_ca=None, port=None, trailing_slash=False,
          scope=DEFAULT_LOGIN_SCOPE):
    if not client_id.strip():
        raise RuntimeError('Client ID must not be empty')
    if issuer_ca:
        issuer_ca = str(Path(issuer_ca).resolve())
        if not Path(issuer_ca).is_file():
            raise RuntimeError('Issuer CA file does not exist')
    request_scope = _request_scope(scope)
    with session_lock(name, scope):
        require_keyring()
        if keyring.get_password(service_name(name, scope), name) is not None:
            raise RuntimeError(f'Session {name!r} already exists for scope {scope!r}; choose another name/scope or log out first')
        metadata = auth.discover_and_validate(issuer, request_scope, issuer_ca)
        if mode == 'device':
            tokens = auth.device_login(metadata, client_id, issuer_ca, request_scope)
            nonce = None
        else:
            tokens, nonce = browser_login(metadata, client_id, issuer_ca, port, trailing_slash,
                                          request_scope)
        claims = auth.verify_tokens(tokens, metadata, client_id, issuer_ca, nonce)
        try:
            expires_in = int(tokens['expires_in'])
            if expires_in <= 0:
                raise ValueError
        except (KeyError, TypeError, ValueError) as error:
            raise RuntimeError('Token response has no valid expiry') from error
        session = {'id': str(uuid.uuid4()), 'issuer': issuer, 'client_id': client_id,
                   'issuer_ca': issuer_ca, 'tokens': dict(tokens), 'subject': claims['sub'],
                   'access_expires_at': time.time() + expires_in, 'scope': scope}
        store(name, session, scope)
    return claims


def _revoke_refresh_token(name, scope):
    """Best-effort revocation of the stored refresh token. Never raises and never logs the token."""
    try:
        stored = load(name, scope)
        refresh_token = stored['tokens'].get('refresh_token')
        if not refresh_token:
            return
        metadata = auth.discover(stored['issuer'], stored.get('issuer_ca'))
        auth.revoke_token(metadata, refresh_token, stored['client_id'], stored.get('issuer_ca'))
    except Exception as error:
        logger.warning('Could not revoke the refresh token at the identity provider (%s); '
                       'the local session is removed anyway', type(error).__name__)


def logout(name, scope=DEFAULT_LOGIN_SCOPE):
    require_keyring()
    with session_lock(name, scope):
        if keyring.get_password(service_name(name, scope), name) is None:
            raise RuntimeError(f'No CLI session named {name!r} for scope {scope!r}; log in first')
        _revoke_refresh_token(name, scope)
        keyring.delete_password(service_name(name, scope), name)
        session_path(name, scope).unlink(missing_ok=True)


def _verified_session(name, session_id=None, scope=DEFAULT_LOGIN_SCOPE):
    with session_lock(name, scope):
        session = load(name, scope)
        if session_id is not None and session['id'] != session_id:
            raise RuntimeError('The named session no longer matches this Kubernetes context; configure it again')
        metadata = auth.discover(session['issuer'], session.get('issuer_ca'))
        tokens = session['tokens']
        claims = None
        if tokens.get('id_token'):
            try:
                claims = auth.verify_tokens(tokens, metadata, session['client_id'], session.get('issuer_ca'))
            except RuntimeError as error:
                if not isinstance(error.__cause__, jwt.ExpiredSignatureError):
                    raise
        has_id_token = bool(tokens.get('id_token'))
        needs_refresh = session['access_expires_at'] <= time.time() + 30 or (has_id_token and claims is None)
        if needs_refresh:
            refresh_token = tokens.get('refresh_token')
            if not refresh_token:
                raise RuntimeError('Session expired and has no refresh token; log in again')
            oauth = OAuth2Session(session['client_id'], token_endpoint_auth_method='none')  # nosec B106 - false positive: string literal is not a credential
            refreshed = oauth.refresh_token(metadata['token_endpoint'], refresh_token=refresh_token,
                                            verify=session.get('issuer_ca') or True,
                                            allow_redirects=False, timeout=auth.TIMEOUT)
            if not isinstance(refreshed, dict) or not refreshed.get('access_token') or not refreshed.get('token_type'):
                raise RuntimeError('Refresh response does not contain a valid access token')
            updated = dict(tokens)
            updated.update(refreshed)
            if refreshed.get('id_token'):
                new_claims = auth.verify_tokens(updated, metadata, session['client_id'], session.get('issuer_ca'))
            else:
                # No new ID token: drop the expired one and check the access token's subject instead.
                updated.pop('id_token', None)
                new_claims = {'sub': auth.access_token_subject(updated['access_token'], metadata,
                                                               session.get('issuer_ca'))}
            if new_claims['sub'] != session['subject']:
                raise RuntimeError('Refreshed token subject does not match the session')
            try:
                expires_in = int(refreshed['expires_in'])
                if expires_in <= 0:
                    raise ValueError
            except (KeyError, TypeError, ValueError) as error:
                raise RuntimeError('Refresh response has no valid expiry') from error
            session['tokens'] = updated
            session['access_expires_at'] = time.time() + expires_in
            store(name, session, scope)
            claims = new_claims
        if claims is None:
            # Access token still valid and no ID token stored: its subject was checked at refresh.
            claims = {'sub': session['subject']}
        if claims['sub'] != session['subject']:
            raise RuntimeError('ID token subject does not match the session')
        return session, claims


def get_token(name, token_type='access', session_id=None, scope=DEFAULT_LOGIN_SCOPE):  # nosec B107 - false positive: empty or public default, not a credential
    """The access token by default. Use token_type='id' only for the Kubernetes OIDC path,
    since an ID token's audience is the client, not an API.
    The SDK does not validate the access token locally: the resource server must check its
    audience and signature.
    """
    if token_type not in ('access', 'id'):
        raise ValueError("token_type must be 'access' or 'id'")
    session, claims = _verified_session(name, session_id, scope)
    if token_type == 'id':  # nosec B105 - false positive: string literal is not a credential
        if not session['tokens'].get('id_token'):
            raise RuntimeError('Session has no ID token; log in again')
        return session['tokens']['id_token'], claims['exp']
    return session['tokens']['access_token'], session['access_expires_at']


def get_identity(name, scope=DEFAULT_LOGIN_SCOPE):
    session, claims = _verified_session(name, scope=scope)
    return {
        'issuer': session['issuer'],
        'client_id': session['client_id'],
        'subject': claims['sub'],
        'username': claims.get('preferred_username') or claims.get('name') or claims['sub'],
    }
