"""Class-based registry: which Keycloak client backs each itlc login resource/action.

Deliberately lightweight (stdlib only) so that depending on this submodule specifically, e.g.
`from itl_controlplane_sdk.auth import REGISTRY`, never pulls in the rest of this SDK's
heavier optional extras - same reasoning as `itl_controlplane_sdk.plugin`.
"""

from itl_controlplane_sdk.auth.backend_credentials import (
    BackendCredentials,
    CredentialProvider,
    SecretRefCredentialProvider,
    StsCredentialProvider,
    TokenExchangeCredentialProvider,
)
from itl_controlplane_sdk.auth.scopes import Action, Resource, ResourceRegistry, REGISTRY

__all__ = [
    "Action", "Resource", "ResourceRegistry", "REGISTRY",
    "BackendCredentials", "CredentialProvider", "SecretRefCredentialProvider",
    "StsCredentialProvider", "TokenExchangeCredentialProvider",
]
