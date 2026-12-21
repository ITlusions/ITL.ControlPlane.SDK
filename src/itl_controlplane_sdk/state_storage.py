"""Generic state-storage backend model and credential resolution.

Lifted out of the itlc `iac` plugin's own config (where it started as `StateProvider`, scoped
to one Pulumi stack's S3-compatible state bucket) so it's reusable: by another plugin, and
eventually by the ITL ControlPlane itself as a session-state storage backend - see
ITL.ControlPlane.SDK docs 6.5 - rather than each consumer re-inventing this shape.

A `StateBackend` is only configuration - where the state lives (`url`) and how to authenticate
to it (`auth_mode` plus whichever mode-specific fields that mode needs). It says nothing about
what a consumer actually does with that URL (the `iac` plugin passes it to `pulumi login`
as-is; the ControlPlane would do something else) - that stays the consumer's own concern.
Resolving a `StateBackend` to usable credentials is `credential_provider_for(backend).resolve(
scope, plugin)`, returning the same `BackendCredentials` shape `auth.backend_credentials`
already defines.

Depends only on this SDK's core dependencies (pydantic) plus `auth.backend_credentials`
(stdlib-only) - no heavier optional extra.
"""

from typing import Literal

from pydantic import BaseModel, Field

from itl_controlplane_sdk.auth.backend_credentials import (
    CredentialProvider,
    SecretRefCredentialProvider,
    StsCredentialProvider,
    TokenExchangeCredentialProvider,
)


class StateBackendCredentials(BaseModel):
    """Secretrefs only (`env:`/`file:`/`keyring:` - see `itl_controlplane_sdk.secrets`). Only
    used when `StateBackend.auth_mode == 'secretref'` (the default)."""

    access_key_secretref: str | None = None
    secret_key_secretref: str | None = None


class StateBackend(BaseModel):
    """One state-storage backend a consumer (a Pulumi stack's state today, the ITL
    ControlPlane itself later) can authenticate to. `url` is consumer-specific - e.g. the
    `iac` plugin passes it to `pulumi login` as-is (`file://...`, `s3://bucket?endpoint=...`)
    - this model only describes *how to authenticate*, never what the consumer does with the
    URL once resolved.

    `auth_mode` picks which `CredentialProvider` `credential_provider_for` returns:

    - `'secretref'` (default): a static credential pair, `credentials` below - today's
      long-standing behavior for every existing consumer.
    - `'sts'`: MinIO-style `AssumeRoleWithWebIdentity` - needs `sts_endpoint`/`role_arn`.
    - `'exchange'`: RFC 8693 Token Exchange via an API/reconciler broker, for a backend with no
      STS of its own (DigitalOcean Spaces today) - needs `exchange_endpoint` (the broker
      itself is not part of this SDK yet - see docs 6.5).

    Both `'sts'` and `'exchange'` exist side by side rather than picking one, because which
    mode applies is a property of the concrete backend (does it support STS or not), not a
    global, repo-wide choice.
    """

    type: Literal['local', 's3']
    url: str
    credentials: StateBackendCredentials = Field(default_factory=StateBackendCredentials)
    auth_mode: Literal['secretref', 'sts', 'exchange'] = 'secretref'
    sts_endpoint: str | None = None
    role_arn: str | None = None
    sts_duration_seconds: int = 3600
    exchange_endpoint: str | None = None
    exchange_resource_indicator: str | None = None


def credential_provider_for(backend: StateBackend, name: str = '') -> CredentialProvider | None:
    """Build the `CredentialProvider` `backend.auth_mode` selects, or `None` for a `'local'`
    backend (nothing to resolve - no credentials involved). Raises a clear, actionable
    `RuntimeError` when a non-default mode is missing the config it needs, rather than an
    `AttributeError`/`TypeError` deep inside the provider itself. `name` only labels that error
    message - pass whatever identifier the caller knows this backend by (a config key, for
    instance); it has no effect on resolution itself.
    """
    if backend.type != 's3':
        return None
    label = name or '<unnamed backend>'
    if backend.auth_mode == 'secretref':
        creds = backend.credentials
        if not creds.access_key_secretref or not creds.secret_key_secretref:
            raise RuntimeError(
                f"state backend {label!r} is type 's3' with auth_mode 'secretref' but is "
                f'missing access_key_secretref/secret_key_secretref')
        return SecretRefCredentialProvider(creds.access_key_secretref, creds.secret_key_secretref)
    if backend.auth_mode == 'sts':
        if not backend.sts_endpoint or not backend.role_arn:
            raise RuntimeError(f"state backend {label!r} has auth_mode 'sts' but is missing sts_endpoint/role_arn")
        return StsCredentialProvider(backend.sts_endpoint, backend.role_arn, backend.sts_duration_seconds)
    if backend.auth_mode == 'exchange':
        if not backend.exchange_endpoint:
            raise RuntimeError(f"state backend {label!r} has auth_mode 'exchange' but is missing exchange_endpoint")
        return TokenExchangeCredentialProvider(backend.exchange_endpoint, backend.exchange_resource_indicator)
    raise RuntimeError(f'state backend {label!r} has unknown auth_mode {backend.auth_mode!r}')
