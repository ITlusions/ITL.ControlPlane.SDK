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

CONVENTION for adding a new ACTION under an EXISTING resource (e.g. a second `packages.*`
action): back it with the single-client + optional-client-scope + claim-matched Authorized
Integration pattern (see `ITL.Forgejo`'s `docs/1-ci-integrations/1.2-security.md`, "Going
forward: the default pattern for new access within a resource") - give it its own
`request_scope`/optional client-scope on that resource's *existing* client, not a new Keycloak
client of its own. That one-client-per-action shape (still used by `ciIntegrations`/the
`CIIntegration` CRD, deliberately not migrated) is the legacy shape being moved away from within
a resource.

This does NOT mean sharing one client ACROSS resources (git, packages, controlplane, or a future
one) just because the mechanism supports it - a genuinely new, unrelated resource still gets its
own client. Optional client-scopes are requestable by anyone holding the client's secret (no
consent gate unless `consentRequired` is set), so one shared client means one leaked secret
exposes every action on it and one rotation affects every consumer of it at once; consolidation
is bounded to actions within the same resource precisely to keep that blast radius scoped to
things that were already meant to share a credential and an identity.

Even within one resource, sharing is the DEFAULT, not an absolute rule: a specific action can
still get its own dedicated client when its risk profile warrants isolating it from sibling
actions (e.g. a hypothetical `packages.write` next to `packages.read` - splitting it out means a
compromised read-only credential can't also write). This is a per-action judgment call, weighing
that action's own shared-secret blast radius against the extra client/CR/secret overhead of
splitting it out - not an automatic rule or an exception list to maintain.
"""

from typing import Dict, Optional, TypedDict


class ScopeAction(TypedDict, total=False):
    """One resource.action pair's Keycloak client_id, and optionally which Keycloak optional
    client-scope to request at token time (`&scope=<name>`) - unset means "request nothing
    extra", today's behavior for every action that hasn't been migrated to the
    single-client/optional-client-scope pattern yet.
    """

    client_id: str
    request_scope: Optional[str]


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
            # Shares the "push" action's client deliberately - read access is lower-risk than
            # write, so this doesn't warrant the same isolation packages.read/write gets below.
            # See docs/1-ci-integrations/1.2-security.md's "Going forward" note on this being a
            # per-action judgment call, not an automatic split.
            "pull": {"client_id": "forgejo", "request_scope": "forgejo-git-pull"},
        },
    },
    "packages": {
        "default_action": "read",
        "actions": {
            "read": {"client_id": "forgejo-packages-read", "request_scope": "forgejo-packages-read"},
            # Deliberately its OWN client, not sharing packages.read's - a compromised
            # read-only credential shouldn't also grant write, per the same "Going forward"
            # note's default-not-absolute rule (the exact example it gives).
            "write": {"client_id": "forgejo-packages-write", "request_scope": "forgejo-packages-write"},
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
