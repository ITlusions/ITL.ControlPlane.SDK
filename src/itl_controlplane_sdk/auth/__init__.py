"""Pure data: which Keycloak client backs each itlc login resource/action.

Deliberately lightweight (stdlib only) so that depending on this submodule specifically, e.g.
`from itl_controlplane_sdk.auth import RESOURCE_CLIENTS`, never pulls in the rest of this SDK's
heavier optional extras - same reasoning as `itl_controlplane_sdk.plugin`.
"""

from itl_controlplane_sdk.auth.scopes import RESOURCE_CLIENTS, resolve_client_id

__all__ = ["RESOURCE_CLIENTS", "resolve_client_id"]
