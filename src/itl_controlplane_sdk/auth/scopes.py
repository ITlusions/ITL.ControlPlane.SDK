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
    """One resource's default action name and its available actions.

    resource_id: a stable UUID for the resource itself, independent of its human-readable name
    - mirrors Azure DevOps' own fixed app ID (499b84ac-...) in Entra ID, which `az account
    get-access-token --resource <id>` targets instead of a name. Set once, generated with
    `uuid.uuid4()`, never regenerated - the whole point is that it survives a future rename of
    the resource (e.g. if "packages" were ever renamed) the way the human-readable key here
    would not. Also written as a `resource-id` custom attribute on each of the resource's
    Keycloak client(s) (same direct-Admin-REST-API pattern as the existing `source-creator`
    attribute, since the KeycloakOIDCClient CRD has no `attributes` field) - see
    `ITL.K8s`'s `docs/3-authentication/3.5-keycloak-governance-model.md` for where these are
    catalogued and why.
    """

    resource_id: str
    default_action: str
    actions: Dict[str, ScopeAction]


RESOURCE_CLIENTS: Dict[str, ScopeResource] = {
    "controlplane": {
        "resource_id": "da8e0c31-2ffe-4ddb-9fb7-b6f44f6b4c80",
        "default_action": "admin",
        "actions": {
            "admin": {"client_id": "itl-cli"},
        },
    },
    "git": {
        "resource_id": "b9950286-9655-4e03-8e0a-1148868f5ed8",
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
        "resource_id": "a1e69f03-b485-477f-9134-34abb358f427",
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


def resolve_resource_name(identifier: str) -> str:
    """Resolve a resource's stable UUID (`resource_id`) OR its human-readable name - bare
    (e.g. "packages") or dotted with an action (e.g. "packages.write") - to the full
    `resource.action` (or bare resource, if no action was given/resolvable) name to pass on to
    `resolve_scope()`. The az-cli-style "either an ID or a name both work" convenience `az
    account get-access-token --resource <id-or-name>` offers. Raises KeyError on no match.

    A UUID identifies the RESOURCE only (actions have no separate UUID of their own), so
    resolving one returns the bare resource name - resolve_scope()'s own default_action
    fallback applies from there, same as calling `--scope packages` without a dot already
    does. A name is returned unchanged if it already names a known resource (dotted or bare) -
    this function's only job for a name is validating it, not rewriting it.
    """
    resource_part = identifier.partition(".")[0]
    for name, resource in RESOURCE_CLIENTS.items():
        if resource["resource_id"] == identifier:
            return name
        if name == resource_part:
            return identifier
    raise KeyError(f"Unknown resource '{identifier}' (tried as both a resource_id and a name). Choices: {', '.join(RESOURCE_CLIENTS)}")


class ResourceInfo(TypedDict):
    """One row of `list_resources()`'s output - a resource's name, stable ID, default action,
    and every action it has."""

    name: str
    resource_id: str
    default_action: str
    actions: list


def list_resources() -> list:
    """Every resource with its stable `resource_id` and available actions - the az-cli-style
    enumeration companion to `resolve_resource_name()`'s single-item lookup (there is no single
    `az` equivalent command for this specifically, since Entra ID app IDs are usually already
    known/documented per-service; this exists because itlc's own resources are catalogued here,
    not in a directory a caller can browse another way).

    Returns a list of `ResourceInfo` dicts, in `RESOURCE_CLIENTS`' own definition order - stable
    across calls (plain dict iteration order, Python 3.7+ guarantee), not sorted, so a caller
    wanting a specific order sorts it themselves.
    """
    return [
        ResourceInfo(
            name=name,
            resource_id=resource["resource_id"],
            default_action=resource["default_action"],
            actions=list(resource["actions"]),
        )
        for name, resource in RESOURCE_CLIENTS.items()
    ]
