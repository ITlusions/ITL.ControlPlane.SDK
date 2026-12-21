"""State persistence interfaces."""

from itl_controlplane_sdk.persistence.state.scope_registry import ScopeRegistry
from itl_controlplane_sdk.persistence.state.store import StateStore

__all__ = ['ScopeRegistry', 'StateStore']
