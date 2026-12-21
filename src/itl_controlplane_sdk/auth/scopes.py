"""Class-based registry of which Keycloak client backs each itlc login resource/action.

Pure data + no CLI dependencies. Login, token and session handling live in `auth.session` and
`auth.client`; the CLI in `itlc` (`src/itlc/login_scopes.py`) only wires commands to them,
composing this module's own `Action`/`Resource`/`ResourceRegistry` with its own CLI-specific
fields (a per-scope context file path, a human-readable description) rather than redefining
them. This is what lets something other than `itlc` (a future web dashboard, a standalone
script, code in another language) look up "which Keycloak client serves packages-read access"
without pulling in itlc's own CLI stack.

Scope names are `resource.action` (e.g. "git.push", "packages.read") - a bare resource name is
shorthand for that resource's `default_action`.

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
actions (e.g. `packages.write` next to `packages.read` - splitting it out means a compromised
read-only credential can't also write). This is a per-action judgment call, weighing that
action's own shared-secret blast radius against the extra client/CR/secret overhead of
splitting it out - not an automatic rule or an exception list to maintain.

Every resource has a stable `resource_id` (UUID), independent of its human-readable name -
mirrors Azure DevOps' own fixed app ID in Entra ID (`499b84ac-...`), which `az account
get-access-token --resource <id>` targets instead of a name. Generated once with
`uuid.uuid4()`, never regenerated - the whole point is that it survives a future rename of the
resource the human-readable name would not. Also written as a `resource-id` custom attribute
on each resource's Keycloak client(s) (same direct-Admin-REST-API pattern as the existing
`source-creator` attribute, since the `KeycloakOIDCClient` CRD has no `attributes` field) - see
`ITL.K8s`'s `docs/3-authentication/3.5-keycloak-governance-model.md` for where these are
catalogued.
"""

from dataclasses import dataclass
from typing import Dict, Optional
from uuid import UUID


@dataclass(frozen=True)
class Action:
    """One resource.action pair's Keycloak client_id, and optionally which Keycloak optional
    client-scope to request at token time (`&scope=<name>`) - `None` means "request nothing
    extra" (today's behavior for `git.push`/`controlplane.admin`, which haven't been migrated
    to the single-client/optional-client-scope pattern - the legacy, azp-matched shape).

    `resource_indicator`, when set, is the RFC 8707 "resource" value an API/reconciler must
    send on a Keycloak Token Exchange (RFC 8693) request for this action, to get back a token
    whose `aud` claim is restricted to that one backend resource server instead of being valid
    against anything the exchanging client could reach. `None` means this action never needs a
    token exchanged further downstream - it's consumed directly (e.g. `git.push`'s token goes
    straight to Forgejo, nothing stands between). This is deliberately a *logical* identifier,
    not a literal https:// URL - exactly like `client_id` is a logical Keycloak client name,
    not an environment's actual issuer URL - because the real resource-server registration
    (which backend, which environment) is Keycloak realm configuration, not something this
    static, environment-agnostic registry should hardcode.
    """

    name: str
    client_id: str
    request_scope: Optional[str] = None
    resource_indicator: Optional[str] = None


@dataclass(frozen=True)
class Resource:
    """One resource's stable ID, default action name, and every action it has. Validates its
    own shape at construction - a typo'd `default_action` or an invalid `resource_id` fails
    immediately here, not wherever happens to read it first."""

    name: str
    resource_id: str
    default_action: str
    actions: Dict[str, Action]

    def __post_init__(self) -> None:
        UUID(self.resource_id)  # raises ValueError on anything that isn't a real UUID
        if self.default_action not in self.actions:
            raise ValueError(
                f"Resource {self.name!r}: default_action {self.default_action!r} is not one of "
                f"its own actions {list(self.actions)!r}"
            )
        for action_name, action in self.actions.items():
            if action.name != action_name:
                raise ValueError(
                    f"Resource {self.name!r}: action key {action_name!r} doesn't match its own "
                    f"Action.name {action.name!r}"
                )

    def action(self, name: Optional[str] = None) -> Action:
        """The named action, or this resource's default action if `name` is None/empty."""
        return self.actions[name or self.default_action]


class ResourceRegistry:
    """The single entry point for every lookup this module offers - resolving a scope name
    (bare, dotted, or by `resource_id`), enumerating every resource, or finding one resource by
    its stable ID. An instance, not a bare module-level dict + free functions, so a second
    registry (e.g. for a different realm/environment) can exist side by side if that's ever
    needed, without any lookup function implicitly depending on shared global state.
    """

    def __init__(self, resources: Dict[str, Resource]):
        self._resources = resources

    def __iter__(self):
        return iter(self._resources.values())

    def resource(self, name: str) -> Resource:
        if name not in self._resources:
            raise KeyError(f"Unknown resource {name!r}. Choices: {', '.join(self._resources)}")
        return self._resources[name]

    def resource_by_id(self, resource_id: str) -> Resource:
        for resource in self._resources.values():
            if resource.resource_id == resource_id:
                return resource
        raise KeyError(f"No resource has resource_id {resource_id!r}")

    def resolve(self, identifier: str) -> "tuple[str, str, Action]":
        """Resolve a scope identifier - a bare resource name ("git"), a dotted
        "resource.action" name ("git.push"), a resource_id UUID, or that same UUID as an
        RFC 4122 "urn:uuid:<uuid>" URN - to (full_dotted_name, resource_name, Action). A UUID
        (bare or URN) identifies the resource only (no separate per-action UUID exists), so it
        resolves to that resource's default action, the same as the bare-name form already
        does.
        """
        if identifier.startswith("urn:uuid:"):
            identifier = identifier[len("urn:uuid:"):]

        try:
            resource = self.resource_by_id(identifier)
            action = resource.action()
            return f"{resource.name}.{action.name}", resource.name, action
        except KeyError:
            pass

        resource_name, _, action_name = identifier.partition(".")
        resource = self.resource(resource_name)
        action = resource.action(action_name or None)
        return f"{resource.name}.{action.name}", resource.name, action

    def all_scopes(self) -> "list[tuple[str, str, Action]]":
        """Every (full_name, resource_name, Action) across every resource and action - what
        `--scope all` expands to."""
        return [
            (f"{resource.name}.{action.name}", resource.name, action)
            for resource in self
            for action in resource.actions.values()
        ]

    def list_resources(self) -> "list[Resource]":
        """Every resource - the enumeration companion to `resource()`/`resource_by_id()`'s
        single-item lookups, for a caller who wants to discover what's available at all rather
        than already knowing a name or ID."""
        return list(self._resources.values())


REGISTRY = ResourceRegistry(
    {
        "controlplane": Resource(
            name="controlplane",
            resource_id="da8e0c31-2ffe-4ddb-9fb7-b6f44f6b4c80",
            default_action="admin",
            # No optional client-scope for itl-cli is defined in the local repos, so login asks for
            # every default scope of the client. Keycloak change: add optional client-scopes per
            # capability on itl-cli and set request_scope here (SDK issue #14).
            actions={"admin": Action(name="admin", client_id="itl-cli")},
        ),
        "git": Resource(
            name="git",
            resource_id="b9950286-9655-4e03-8e0a-1148868f5ed8",
            default_action="push",
            actions={
                "push": Action(name="push", client_id="forgejo"),
                # Shares the "push" action's client deliberately - read access is lower-risk
                # than write, so this doesn't warrant the same isolation packages.read/write
                # gets below. See this module's own docstring on this being a per-action
                # judgment call, not an automatic split.
                "pull": Action(name="pull", client_id="forgejo", request_scope="forgejo-git-pull"),
            },
        ),
        "kubernetes": Resource(
            name="kubernetes",
            resource_id="d0de4e96-45dc-4573-b410-18bf863edeff",
            default_action="access",
            actions={"access": Action(name="access", client_id="kubernetes-oidc")},
        ),
        "packages": Resource(
            name="packages",
            resource_id="a1e69f03-b485-477f-9134-34abb358f427",
            default_action="read",
            actions={
                "read": Action(name="read", client_id="forgejo-packages-read", request_scope="forgejo-packages-read"),
                # Deliberately its OWN client, not sharing packages.read's - a compromised
                # read-only credential shouldn't also grant write, per this module's own
                # default-not-absolute rule (the exact example it gives).
                "write": Action(name="write", client_id="forgejo-packages-write", request_scope="forgejo-packages-write"),
            },
        ),
        "pulumi": Resource(
            name="pulumi",
            resource_id="e3779049-aadd-4909-8679-09e5da907d94",
            default_action="read",
            actions={
                # All three actions share one resource_indicator: RFC 8707 identifies the
                # *resource server* being targeted (the Pulumi state backend), not the
                # permission level within it - read/write/admin differ by role/scope claims on
                # the exchanged token, not by which resource server it's restricted to.
                "read": Action(name="read", client_id="pulumi",
                                resource_indicator="urn:itlc:resource-server:pulumi-state"),
                # Shares "read"'s client via an optional client-scope, same shape as
                # git.push/git.pull - write is a normal operational action (preview/up on
                # non-prod stacks), not yet the isolated-blast-radius case admin is below.
                "write": Action(name="write", client_id="pulumi", request_scope="pulumi-write",
                                 resource_indicator="urn:itlc:resource-server:pulumi-state"),
                # Deliberately its OWN, confidential client - admin covers destroy, backend/
                # credential administration and prod-stack writes, a different risk tier than
                # read/write. This client is never requested directly by an end-user session;
                # only the API/reconciler holds its secret (see ITL.ControlPlane.CLI.Plugins'
                # iac plugin and the pulumi-portal design docs for the token-exchange/approval
                # flow that actually issues a short-lived admin-scoped token).
                "admin": Action(name="admin", client_id="pulumi-admin",
                                 resource_indicator="urn:itlc:resource-server:pulumi-state"),
            },
        ),
        # One client per permission level, same isolation reasoning as packages.read/write:
        # a read-only credential must not also grant sync or admin. The clients are defined in
        # ITL.Keycloak.Tenants (argocd-read, argocd-write, argocd-admin).
        "argocd": Resource(
            name="argocd",
            resource_id="db8938bf-9d63-43dc-aa81-a38ea7044ec7",
            default_action="read",
            actions={
                "read": Action(name="read", client_id="argocd-read"),
                "write": Action(name="write", client_id="argocd-write"),
                "admin": Action(name="admin", client_id="argocd-admin"),
            },
        ),
    }
)
