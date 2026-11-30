"""Registry of which Keycloak client backs each itlc login resource/action.

Pure data only - no CLI dependencies (click, the device/browser interactive-auth flow, local
token-cache/context files) - those stay in `itlc` itself (`src/itlc/login_scopes.py`, which
layers its own CLI-specific fields on top of `RESOURCE_CLIENTS` below). This is what lets
something other than `itlc` (a future web dashboard, a standalone script, code in another
language) look up "which Keycloak client serves packages-read access" without pulling in
itlc's own CLI stack.

Scope names are `resource.action` (e.g. "git.push", "packages.read") - a bare resource name is
shorthand for that resource's `default_action`. Every resource has exactly one action today;
the shape supports adding more later without a breaking rename.
"""

from typing import Dict, TypedDict


class ScopeAction(TypedDict):
    """One resource.action pair's Keycloak client_id."""

    client_id: str


class ScopeResource(TypedDict):
    """One resource's default action name and its available actions."""

    default_action: str
    actions: Dict[str, ScopeAction]


RESOURCE_CLIENTS: Dict[str, ScopeResource] = {
    "controlplane": {
        "default_action": "admin",
        "actions": {
            "admin": {"client_id": "itl-cli"},
        },
    },
    "git": {
        "default_action": "push",
        "actions": {
            "push": {"client_id": "forgejo"},
        },
    },
    "packages": {
        "default_action": "read",
        "actions": {
            "read": {"client_id": "forgejo-packages-read"},
        },
    },
}


def resolve_client_id(name: str) -> str:
    """Resolve a bare resource ("git") or dotted resource.action ("git.push") name to its
    Keycloak client_id. Raises KeyError (stdlib-only, no itlc-specific exception type) with a
    message listing valid choices on an unknown resource or action.
    """
    if "." in name:
        resource, _, action = name.partition(".")
        if resource not in RESOURCE_CLIENTS:
            raise KeyError(f"Unknown resource '{resource}'. Choices: {', '.join(RESOURCE_CLIENTS)}")
        actions = RESOURCE_CLIENTS[resource]["actions"]
        if action not in actions:
            raise KeyError(f"'{resource}' has no action '{action}'. Choices: {', '.join(actions)}")
        return actions[action]["client_id"]

    if name not in RESOURCE_CLIENTS:
        raise KeyError(f"Unknown resource '{name}'. Choices: {', '.join(RESOURCE_CLIENTS)}")
    resource = RESOURCE_CLIENTS[name]
    return resource["actions"][resource["default_action"]]["client_id"]
