"""Login, token and logout for ITL scopes, stored in the system keyring via `auth.session`.

A scope is a name from `auth.scopes.REGISTRY` (e.g. "git.push", "packages.read"). Each scope
gets its own keyring-backed session, so logging in for one purpose never overwrites another.
"""

from itl_controlplane_sdk.auth import session
from itl_controlplane_sdk.auth.scopes import REGISTRY

DEFAULT_KEYCLOAK_URL = "https://sts.itlusions.com"
DEFAULT_REALM = "itlusions"


def issuer_for(keycloak_url: str = DEFAULT_KEYCLOAK_URL, realm: str = DEFAULT_REALM) -> str:
    """The OIDC issuer URL of a Keycloak realm."""
    return f"{keycloak_url.rstrip('/')}/realms/{realm}"


def resolve(scope: str):
    """Return (full_name, client_id, request_scope) for a registered scope identifier."""
    full_name, _, action = REGISTRY.resolve(scope)
    return full_name, action.client_id, action.request_scope or "openid profile email"


def login(scope: str, keycloak_url: str = DEFAULT_KEYCLOAK_URL, realm: str = DEFAULT_REALM,
          mode: str = "browser", port: int | None = None) -> dict:
    """Log in for a scope, replacing any existing session for it. Returns the verified claims."""
    full_name, client_id, _ = resolve(scope)
    if is_logged_in(full_name):
        logout(full_name)
    return session.login(full_name, issuer_for(keycloak_url, realm), client_id, mode,
                         port=port, scope=full_name)


def is_logged_in(scope: str) -> bool:
    """True if a session is stored for the scope."""
    full_name, _, _ = resolve(scope)
    try:
        session.load(full_name, full_name)
    except RuntimeError:
        return False
    return True


def logout(scope: str) -> bool:
    """Remove the stored session for a scope. Returns False if there was none."""
    full_name, _, _ = resolve(scope)
    if not is_logged_in(full_name):
        return False
    session.logout(full_name, full_name)
    return True


def token_with_expiry(scope: str, token_type: str = "access") -> tuple[str, float] | None:  # nosec B107 - false positive: empty or public default, not a credential
    """A (token, expiry_epoch) pair for a logged-in scope, refreshed when needed, or None if not logged in.

    token_type is "access" or "id"; kubectl's OIDC authenticator needs the id token.
    """
    full_name, _, _ = resolve(scope)
    if not is_logged_in(full_name):
        return None
    return session.get_token(full_name, token_type=token_type, scope=full_name)


def access_token(scope: str) -> str | None:
    """A valid access token for a logged-in scope, refreshed when needed, or None if not logged in.

    The SDK does not validate this token locally; the resource server must check its audience and signature.
    """
    found = token_with_expiry(scope, "access")
    return found[0] if found else None

def identity(scope: str) -> dict | None:
    """Issuer, client, subject and username for a logged-in scope, or None if not logged in."""
    full_name, _, _ = resolve(scope)
    if not is_logged_in(full_name):
        return None
    return session.get_identity(full_name, full_name)
