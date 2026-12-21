"""Backend credential providers - resolve what a plugin needs to talk to a session-state
storage backend (e.g. the S3-compatible bucket a Pulumi stack's state lives in), starting from
the caller's own `itlc login --scope <x>` token instead of a long-lived static secret.

`CredentialProvider` is the extension point: a plugin picks a concrete provider per configured
backend (see `itlc_iac.config.StateProvider.auth_mode`) instead of hardcoding how credentials
are obtained inside the plugin itself. Three concrete providers exist today:

- `SecretRefCredentialProvider` - today's long-standing default, a static secretref pair.
- `StsCredentialProvider` - MinIO (or any AWS STS-compatible) `AssumeRoleWithWebIdentity`.
- `TokenExchangeCredentialProvider` - RFC 8693 Token Exchange via an API/reconciler broker, for
  a backend with no STS of its own (DigitalOcean Spaces today).

A fourth is designed but deliberately not built yet: using the ITL ControlPlane itself as the
session-state storage backend (so a stack's state lives behind the ControlPlane API rather than
an external S3-compatible bucket at all). That needs its own resolution - not just new
credentials, but a different backend URL scheme/transport than `s3://` - which is why it isn't
one of the three above; see ITL.ControlPlane.SDK docs 6.5 for what's still open. Add it as
another `CredentialProvider` subclass here once that shape is decided, not by bending one of
the three above to fit.

Deliberately stdlib-only (same reasoning as `itl_controlplane_sdk.auth.scopes`): depending on
this module never pulls in the rest of this SDK's heavier optional extras.
"""

import json
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree  # nosec B405 - STS responses are parsed with no DTD or entity expansion needed
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class BackendCredentials:
    """What a plugin needs to set AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY/AWS_SESSION_TOKEN
    (or that backend's own equivalent env vars) for an S3-compatible Pulumi backend.
    `session_token`/`expiration` are None for a provider whose credentials don't expire (e.g.
    `SecretRefCredentialProvider`) - the caller is responsible for rotating those itself.
    """

    access_key: str
    secret_key: str
    session_token: str | None = None
    expiration: datetime | None = None


class TokenSource(Protocol):
    """What a `CredentialProvider` needs from its caller to get the caller's own identity -
    both `Plugin` base classes in this SDK (`plugin.base.Plugin`, `plugin.command.Plugin`)
    satisfy this already; nothing here depends on either directly, so a caller never needs to
    subclass a specific `Plugin` base just to use a `CredentialProvider`.
    """

    def token(self, scope: str, name: str | None = None) -> str: ...


class CredentialProvider(ABC):
    """Resolves `BackendCredentials` for one state-storage backend."""

    @abstractmethod
    def resolve(self, scope: str, tokens: TokenSource) -> BackendCredentials:
        """`tokens` is used to get the caller's own identity when a provider needs it
        (`StsCredentialProvider`, `TokenExchangeCredentialProvider`) -
        `SecretRefCredentialProvider` ignores it entirely, since it never needs the caller's
        own identity at all.
        """


class SecretRefCredentialProvider(CredentialProvider):
    """Today's long-standing default: a static credential pair resolved from two secretrefs
    (`env:`/`file:`/`keyring:`, see `itl_controlplane_sdk.secrets`). Carries no expiration -
    this is exactly the shape every existing `itlc-iac` state provider already uses.
    """

    def __init__(self, access_key_secretref: str, secret_key_secretref: str) -> None:
        self._access_key_secretref = access_key_secretref
        self._secret_key_secretref = secret_key_secretref

    def resolve(self, scope: str, tokens: TokenSource) -> BackendCredentials:
        from itl_controlplane_sdk.secrets import resolve_secret

        return BackendCredentials(
            access_key=resolve_secret(self._access_key_secretref),
            secret_key=resolve_secret(self._secret_key_secretref),
        )


_STS_XMLNS = {"sts": "https://sts.amazonaws.com/doc/2011-06-15/"}


class StsCredentialProvider(CredentialProvider):
    """MinIO (or any AWS STS-compatible) `AssumeRoleWithWebIdentity`: exchanges the caller's
    own Keycloak access token directly for genuinely short-lived storage credentials - no
    intermediate broker needed, since MinIO verifies the token itself against the configured
    OIDC issuer. This only works when the backend is actually MinIO (or another STS-capable
    store) - DigitalOcean Spaces has no equivalent, which is what
    `TokenExchangeCredentialProvider` below is for instead.
    """

    def __init__(self, sts_endpoint: str, role_arn: str, duration_seconds: int = 3600) -> None:
        self._sts_endpoint = sts_endpoint
        self._role_arn = role_arn
        self._duration_seconds = duration_seconds

    def resolve(self, scope: str, tokens: TokenSource) -> BackendCredentials:
        token = tokens.token(scope)
        body = urllib.parse.urlencode({
            "Action": "AssumeRoleWithWebIdentity",
            "Version": "2011-06-15",
            "RoleArn": self._role_arn,
            "RoleSessionName": f"itlc-{scope}",
            "WebIdentityToken": token,
            "DurationSeconds": str(self._duration_seconds),
        }).encode()
        request = urllib.request.Request(self._sts_endpoint, data=body, method="POST")
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - fixed, operator-configured STS endpoint  # nosec B310
            xml = response.read()
        root = ElementTree.fromstring(xml)  # nosec B314 - response from the operator-configured STS endpoint over HTTPS
        credentials = root.find(".//sts:Credentials", _STS_XMLNS)
        if credentials is None:
            raise RuntimeError(
                f"STS AssumeRoleWithWebIdentity at {self._sts_endpoint!r} returned no <Credentials>")
        expiration_text = credentials.findtext("sts:Expiration", namespaces=_STS_XMLNS)
        return BackendCredentials(
            access_key=credentials.findtext("sts:AccessKeyId", namespaces=_STS_XMLNS),
            secret_key=credentials.findtext("sts:SecretAccessKey", namespaces=_STS_XMLNS),
            session_token=credentials.findtext("sts:SessionToken", namespaces=_STS_XMLNS),
            expiration=datetime.fromisoformat(expiration_text.replace("Z", "+00:00")) if expiration_text else None,
        )


class TokenExchangeCredentialProvider(CredentialProvider):
    """RFC 8693 Token Exchange via an API/reconciler broker - for a backend with no STS of its
    own (DigitalOcean Spaces today). POSTs the caller's own token to `exchange_endpoint`
    (expected to perform the actual Keycloak token-exchange server-side, using its own
    confidential client secret - see `Action.resource_indicator` in `auth.scopes`) and expects
    back JSON `{access_key, secret_key, session_token?, expiration?}`.

    The broker itself is not part of this SDK, and does not exist yet - see
    ITL.ControlPlane.SDK docs 6.5. This class is only the client side of that not-yet-built
    service, written now so a plugin can select this auth mode in config today and get a clear
    connection-refused error, rather than needing a code change later once the broker exists.
    """

    def __init__(self, exchange_endpoint: str, resource_indicator: str | None = None) -> None:
        self._exchange_endpoint = exchange_endpoint
        self._resource_indicator = resource_indicator

    def resolve(self, scope: str, tokens: TokenSource) -> BackendCredentials:
        token = tokens.token(scope)
        payload = json.dumps({
            "scope": scope,
            "subject_token": token,
            "resource": self._resource_indicator,
        }).encode()
        request = urllib.request.Request(
            self._exchange_endpoint, data=payload, method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - operator-configured broker endpoint  # nosec B310
            body = json.loads(response.read())
        expiration = body.get("expiration")
        return BackendCredentials(
            access_key=body["access_key"],
            secret_key=body["secret_key"],
            session_token=body.get("session_token"),
            expiration=datetime.fromisoformat(expiration) if expiration else None,
        )
