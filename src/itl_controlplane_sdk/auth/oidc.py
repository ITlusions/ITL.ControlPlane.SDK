"""OIDC discovery and token verification for login sessions."""

import base64
import hmac
import time
from collections import OrderedDict
from urllib.parse import urlsplit

import jwt
import requests

from itl_controlplane_sdk.auth.device import wait_for_token


SIGNING_ALGORITHMS = {'RS256', 'RS384', 'RS512', 'PS256', 'PS384', 'PS512',
                      'ES256', 'ES384', 'ES512'}
TIMEOUT = 15
DISCOVERY_TTL = 300
DISCOVERY_CACHE_SIZE = 16
_discovery_cache = OrderedDict()  # (issuer, issuer_ca) -> (expires_at, metadata)


class SecureJWKClient(jwt.PyJWKClient):
    def __init__(self, uri, issuer_ca):
        super().__init__(require_https(uri, 'JWKS URI'), timeout=TIMEOUT)
        self.issuer_ca = issuer_ca

    def fetch_data(self):
        response = requests.get(self.uri, verify=self.issuer_ca or True, timeout=TIMEOUT,
                                allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f'JWKS request failed (HTTP {response.status_code})')
        try:
            return response.json()
        except ValueError as error:
            raise RuntimeError('Invalid JWKS response') from error


def require_https(value, label):
    try:
        parts = urlsplit(value)
        valid = (parts.scheme == 'https' and parts.hostname and not parts.username and
                 not parts.password and not parts.fragment and
                 all(character.isprintable() and not character.isspace() for character in value))
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise RuntimeError(f'{label} must be an HTTPS URL without credentials or a fragment')
    return value


def discover(issuer, issuer_ca=None):
    """Discovery metadata for an issuer, cached in memory for DISCOVERY_TTL seconds.

    Only validated results are cached, and every fetch still goes through _fetch_discovery's
    HTTPS, TLS and issuer checks. The cache is per process and holds at most DISCOVERY_CACHE_SIZE.
    """
    key = (issuer, issuer_ca)
    now = time.monotonic()
    cached = _discovery_cache.get(key)
    if cached is not None and cached[0] > now:
        return cached[1]
    metadata = _fetch_discovery(issuer, issuer_ca)
    _discovery_cache[key] = (now + DISCOVERY_TTL, metadata)
    _discovery_cache.move_to_end(key)
    while len(_discovery_cache) > DISCOVERY_CACHE_SIZE:
        _discovery_cache.popitem(last=False)
    return metadata


def _fetch_discovery(issuer, issuer_ca=None):
    require_https(issuer, 'Issuer')
    if urlsplit(issuer).query:
        raise RuntimeError('Issuer must not contain a query')
    response = requests.get(issuer.rstrip('/') + '/.well-known/openid-configuration',
                            verify=issuer_ca or True, timeout=TIMEOUT, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f'OIDC discovery failed (HTTP {response.status_code})')
    try:
        metadata = response.json()
        if not isinstance(metadata, dict) or metadata.get('issuer') != issuer:
            raise RuntimeError('OIDC discovery issuer does not match the requested issuer')
        for field in ('authorization_endpoint', 'token_endpoint', 'jwks_uri'):
            require_https(metadata.get(field), field)
    except (ValueError, TypeError) as error:
        raise RuntimeError('Invalid OIDC discovery response') from error
    return metadata


def supported_scopes(metadata):
    """The issuer's advertised `scopes_supported`, or None if it doesn't publish that (optional
    per the OIDC discovery spec - its absence is not itself an error).
    """
    supported = metadata.get('scopes_supported')
    if supported is None:
        return None
    if not isinstance(supported, list) or not all(isinstance(value, str) for value in supported):
        raise RuntimeError('OIDC discovery scopes_supported is not a list of strings')
    return frozenset(supported)


def ensure_scope_supported(request_scope, metadata):
    """Raise a clear RuntimeError before ever starting the login flow if the issuer advertises
    `scopes_supported` and some part of request_scope isn't in it - rather than letting a
    mismatch surface later as an opaque rejection from the issuer's own authorization/token
    endpoint. Silently passes when the issuer doesn't advertise the field at all.
    """
    supported = supported_scopes(metadata)
    if supported is None:
        return
    missing = [scope for scope in request_scope.split() if scope not in supported]
    if missing:
        raise RuntimeError(
            f"Issuer does not advertise requested scope(s): {', '.join(missing)}; "
            f"advertised scopes: {', '.join(sorted(supported)) or '(none)'}")


OIDC_ISSUER_REL = 'http://openid.net/specs/connect/1.0/issuer'


def webfinger_discover_issuer(identifier, rel=OIDC_ISSUER_REL, issuer_ca=None, allowed_hosts=()):
    """Resolve an OIDC issuer from an account-style identifier (e.g. "alice@example.com") via
    WebFinger (RFC 7033), instead of the caller having to already know/type the exact issuer
    URL. Opt-in only - nothing calls this unless a caller explicitly does, so it changes no
    existing behavior by itself.

    Looks up `https://<domain>/.well-known/webfinger?resource=acct:<identifier>&rel=<rel>` and
    returns the `href` of the link whose `rel` matches. The request always goes to the
    identifier's own domain (over HTTPS). The returned issuer must be HTTPS, and its host must be
    the identifier domain or one of `allowed_hosts`, an explicit allow-list the caller passes.
    """
    try:
        local, domain = identifier.split('@', 1)
    except ValueError:
        raise RuntimeError('Identifier must be "user@domain"') from None
    if not local or not domain or not domain.isascii() or not all(
            character.isprintable() and not character.isspace() for character in identifier):
        raise RuntimeError('Identifier must be "user@domain"')
    require_https(f'https://{domain}', 'Identifier domain')

    response = requests.get(
        f'https://{domain}/.well-known/webfinger',
        params={'resource': f'acct:{identifier}', 'rel': rel},
        verify=issuer_ca or True, timeout=TIMEOUT, allow_redirects=False)
    if response.status_code != 200:
        raise RuntimeError(f'WebFinger lookup failed (HTTP {response.status_code})')
    try:
        document = response.json()
        if not isinstance(document, dict):
            raise ValueError
        links = document.get('links')
        if not isinstance(links, list):
            raise ValueError
    except ValueError as error:
        raise RuntimeError('Invalid WebFinger response') from error
    allowed = {domain.lower(), *(host.lower() for host in allowed_hosts)}
    for link in links:
        if isinstance(link, dict) and link.get('rel') == rel:
            href = require_https(link.get('href'), 'WebFinger issuer')
            host = (urlsplit(href).hostname or '').lower()
            if host not in allowed:
                raise RuntimeError(f'WebFinger issuer host {host!r} is not the identifier domain or an allowed host')
            return href
    raise RuntimeError(f'WebFinger response has no link for rel={rel!r}')


def discover_and_validate(issuer, request_scope, issuer_ca=None):
    """Cascade: discover(), then ensure_scope_supported() against the result in one call -
    the sequence every login path (and the `oidc scopes`-style listing commands) needs before
    it can safely start an authorization/device flow. Returns the discovery metadata, so the
    caller still has it for the endpoints it needs next (authorization_endpoint,
    device_authorization_endpoint, token_endpoint, jwks_uri).
    """
    metadata = discover(issuer, issuer_ca)
    ensure_scope_supported(request_scope, metadata)
    return metadata


def verify_tokens(tokens, metadata, client_id, issuer_ca=None, nonce=None):
    if not isinstance(tokens, dict) or not isinstance(tokens.get('access_token'), str) or not tokens['access_token']:
        raise RuntimeError('Token response does not contain an access token')
    if str(tokens.get('token_type', '')).lower() != 'bearer':
        raise RuntimeError('Token response does not contain a Bearer token')
    id_token = tokens.get('id_token')
    if not isinstance(id_token, str) or not id_token:
        raise RuntimeError('Token response does not contain an ID token')
    algorithms = SIGNING_ALGORITHMS.intersection(metadata.get('id_token_signing_alg_values_supported', []))
    if not algorithms:
        raise RuntimeError('Issuer does not advertise a supported ID token signing algorithm')
    try:
        key = SecureJWKClient(metadata['jwks_uri'], issuer_ca).get_signing_key_from_jwt(id_token)
        decoded = jwt.decode_complete(id_token, key=key.key, algorithms=sorted(algorithms),
                                      audience=client_id, issuer=metadata['issuer'],
                                      options={'require': ['iss', 'sub', 'aud', 'exp', 'iat']})
        claims = decoded['payload']
        audience = claims['aud']
        if isinstance(audience, list) and len(audience) > 1 and claims.get('azp') != client_id:
            raise RuntimeError('ID token authorized party does not match the client')
        if claims.get('azp') is not None and claims['azp'] != client_id:
            raise RuntimeError('ID token authorized party does not match the client')
        if nonce is not None and not hmac.compare_digest(str(claims.get('nonce', '')), nonce):
            raise RuntimeError('ID token nonce does not match the login request')
        if 'at_hash' in claims:
            algorithm = jwt.get_algorithm_by_name(decoded['header']['alg'])
            digest = algorithm.compute_hash_digest(tokens['access_token'].encode('utf-8'))
            expected = base64.urlsafe_b64encode(digest[:len(digest) // 2]).rstrip(b'=').decode('ascii')
            if not isinstance(claims['at_hash'], str) or not hmac.compare_digest(expected, claims['at_hash']):
                raise RuntimeError('ID token access token hash does not match')
    except jwt.PyJWTError as error:
        raise RuntimeError('ID token verification failed') from error
    return claims


def revoke_token(metadata, token, client_id, issuer_ca=None):
    """Revoke a refresh token (RFC 7009) when discovery advertises a revocation endpoint.

    Returns False if the issuer advertises none. Raises RuntimeError if the request fails.
    """
    endpoint = metadata.get('revocation_endpoint')
    if not endpoint:
        return False
    require_https(endpoint, 'Revocation endpoint')
    data = {'token': token, 'token_type_hint': 'refresh_token', 'client_id': client_id}  # nosec B105 - false positive: string literal is not a credential
    try:
        response = requests.post(endpoint, data=data, verify=issuer_ca or True,
                                 timeout=TIMEOUT, allow_redirects=False)
    except requests.RequestException as error:
        raise RuntimeError('Token revocation request failed') from error
    if response.status_code != 200:
        raise RuntimeError(f'Token revocation failed (HTTP {response.status_code})')
    return True


def access_token_subject(access_token, metadata, issuer_ca=None):
    """The subject of an access token, asked from the issuer's userinfo endpoint.

    Used after a refresh that returns no ID token. Raises if the issuer offers no userinfo.
    """
    endpoint = metadata.get('userinfo_endpoint')
    if not endpoint:
        raise RuntimeError('Issuer has no userinfo endpoint; cannot verify the refreshed token')
    require_https(endpoint, 'Userinfo endpoint')
    try:
        response = requests.get(endpoint, headers={'Authorization': f'Bearer {access_token}'},
                                verify=issuer_ca or True, timeout=TIMEOUT, allow_redirects=False)
        body = response.json()
    except (requests.RequestException, ValueError) as error:
        raise RuntimeError('Userinfo request failed') from error
    if response.status_code != 200 or not isinstance(body, dict):
        raise RuntimeError(f'Userinfo request failed (HTTP {response.status_code})')
    if not isinstance(body.get('sub'), str) or not body['sub']:
        raise RuntimeError('Userinfo response has no subject')
    return body['sub']


def device_login(metadata, client_id, issuer_ca=None, request_scope='openid profile email'):
    """Device flow (RFC 8628) has no nonce: there is no browser redirect that a code could be
    swapped into, and only this client polls the device code. The caller still verifies the ID
    token's signature, iss, aud, azp, exp and at_hash.
    """
    endpoint = metadata.get('device_authorization_endpoint')
    if not endpoint:
        raise RuntimeError('Issuer does not advertise device authorization')
    require_https(endpoint, 'Device authorization endpoint')

    def post(url, data):
        try:
            response = requests.post(url, data=data, verify=issuer_ca or True,
                                     timeout=TIMEOUT, allow_redirects=False)
        except requests.Timeout as error:
            raise TimeoutError('STS request timed out') from error
        try:
            body = response.json()
        except ValueError as error:
            raise RuntimeError(f'STS returned an invalid response (HTTP {response.status_code})') from error
        if not isinstance(body, dict) or (response.status_code != 200 and not body.get('error')):
            raise RuntimeError(f'STS request failed (HTTP {response.status_code})')
        return body

    device = post(endpoint, {'client_id': client_id, 'scope': request_scope})
    if device.get('error'):
        raise RuntimeError(f"Device authorization failed: {device['error']}")
    uri = require_https(device.get('verification_uri'), 'Verification URI')
    user_code = device.get('user_code')
    if not isinstance(user_code, str) or not user_code or not all('!' <= character <= '~' for character in user_code):
        raise RuntimeError('Device authorization response has no user code')
    print(f'Open {uri} on another device and enter code: {user_code}', flush=True)
    return wait_for_token(device, client_id, lambda data: post(metadata['token_endpoint'], data))
