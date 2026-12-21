"""Minimal Keycloak Admin REST client: just enough to read clients and their client-scope
mappings. Not a general-purpose Keycloak SDK - add methods here as more callers need them,
rather than every plugin hand-rolling its own subset.
"""

from urllib.parse import quote

import requests


class KeycloakAdminClient(object):
    """Talks to one Keycloak realm's Admin REST API using an already-obtained access token."""

    def __init__(self, base_url: str, realm: str, token: str, session: requests.Session | None = None):
        """Store the realm's base URL and bearer token.

        Args:
            base_url: The Keycloak server's base URL, e.g. https://sts.itlusions.com.
            realm: The realm to operate against.
            token: A bearer access token with Admin REST access to that realm - obtaining one
                (client_credentials, device flow, etc.) is the caller's responsibility.
            session: Optional requests.Session to reuse; a new one is created when omitted.
        """
        self._base_url = base_url.rstrip('/')
        self._realm = realm
        self._session = session or requests.Session()
        self._session.headers['Authorization'] = f'Bearer {token}'

    def _get(self, path: str):
        url = f'{self._base_url}/admin/realms/{self._realm}{path}'
        response = self._session.get(url, timeout=30)
        response.raise_for_status()
        return response.json()

    def list_clients(self) -> list[dict]:
        """Return every client of the realm, with its full representation (includes fullScopeAllowed)."""
        clients = []
        first = 0
        page_size = 100
        while True:
            page = self._get(f'/clients?first={first}&max={page_size}')
            clients.extend(page)
            if len(page) < page_size:
                return clients
            first += page_size

    def default_client_scopes(self, client_uuid: str) -> list[str]:
        """Return the names of the client scopes always included in that client's tokens."""
        return [scope['name'] for scope in self._get(f'/clients/{client_uuid}/default-client-scopes')]

    def optional_client_scopes(self, client_uuid: str) -> list[str]:
        """Return the names of the client scopes that client may request via scope=."""
        return [scope['name'] for scope in self._get(f'/clients/{client_uuid}/optional-client-scopes')]

    def list_client_scopes(self) -> list[dict]:
        """Return every client scope of the realm (full representation, including id)."""
        return self._get('/client-scopes')

    def find_user(self, username: str) -> dict | None:
        """Return the user with exactly this username, or None when there is none."""
        users = self._get(f'/users?username={quote(username)}&exact=true')
        return users[0] if users else None

    def user_group_names(self, user_id: str) -> list[str]:
        """Return the names of the groups the user is a member of."""
        return [group['name'] for group in self._get(f'/users/{user_id}/groups')]

    def user_realm_role_names(self, user_id: str) -> list[str]:
        """Return the effective realm roles of the user, including composites and group roles."""
        return [role['name'] for role in self._get(f'/users/{user_id}/role-mappings/realm/composite')]

    def user_client_role_names(self, user_id: str, client_uuid: str) -> list[str]:
        """Return the effective roles the user holds on one client, including composites and group roles."""
        return [role['name'] for role in self._get(f'/users/{user_id}/role-mappings/clients/{client_uuid}/composite')]

    def client_own_mapped_role_names(self, client_uuid: str, owner_uuid: str) -> list[str]:
        """Return the roles of owner_uuid that the client's own scope mapping lets into its tokens."""
        return [role['name'] for role in self._get(f'/clients/{client_uuid}/scope-mappings/clients/{owner_uuid}')]

    def client_scope_mapped_role_names(self, scope_id: str, owner_uuid: str) -> list[str]:
        """Return the roles of owner_uuid that a client scope lets into the tokens that include it."""
        return [role['name'] for role in self._get(f'/client-scopes/{scope_id}/scope-mappings/clients/{owner_uuid}')]
