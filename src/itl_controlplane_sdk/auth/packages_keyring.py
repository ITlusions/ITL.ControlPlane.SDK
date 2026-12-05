"""
A keyring backend so `pip install` against git.itlusions.com's package registry needs no
`--index-url`/embedded-token boilerplate, once `itlc login --scope packages` has been run once
(that login/scope itself lives in itlc core - `itlc/login_scopes.py` - since auth scopes are
core itlc functionality; this module is just the glue pip/keyring actually calls into).

pip calls into whatever keyring backend is installed (https://pypi.org/project/keyring/,
entry-point group `keyring.backends`) per-request, not a static stored value - so unlike a
pasted `PIP_INDEX_URL`, this mints a fresh short-lived Keycloak token on every `pip install`,
transparently refreshing via the cached refresh_token from `itlc login --scope packages` the
same way itlc's own `itlc git credential` already does for `git push` (mirrors itlc's
`git_credential.py` `_get_fresh_access_token` logic exactly - same client/context-file caching
pattern, different Keycloak client/scope).

Formerly a standalone itlc plugin (`itlc-packages-auth`, importable as `itlc_packages_auth`) -
folded into the SDK's own `auth` extra so it's a built-in feature of `itl-controlplane-sdk[auth]`
rather than something that needs a separate `itlc plugins install packages-auth` step. The
`keyring.backends` entry point (see this package's `pyproject.toml`) still registers under the
same name, `itlc-packages`, so nothing downstream (existing installs, docs referencing the
backend name) breaks.

Setup, once:
    itlc login --scope packages
Then `pip install <package> --index-url https://git.itlusions.com/api/packages/ITlusions/pypi/simple/`
needs no credentials in the URL at all - keyring supplies them live.
"""
from typing import Optional

from itl_controlplane_sdk.auth import client as auth_client

PACKAGE_HOST = "git.itlusions.com"


def _get_fresh_access_token() -> Optional[str]:
    return auth_client.access_token("packages.read")


class ItlcPackagesKeyring:
    """
    keyring.backend.KeyringBackend subclass, registered via the `keyring.backends` entry point
    (see pyproject.toml) - keyring discovers and instantiates it automatically once
    `itl-controlplane-sdk[auth]` is installed, no manual `keyring.set_keyring()` call needed.

    Only handles the one host this is for (git.itlusions.com's package API) - returns None for
    every other `service`, so keyring falls through to its normal OS-keychain backend for
    anything else rather than this one claiming every credential lookup in the environment.
    """

    # Higher than keyring's own OS-backend priorities (typically 5-9) - deliberate, since this
    # is the only backend that can ever actually answer for this one specific host, and should
    # win outright when it can.
    priority = 9.9

    def get_credential(self, service, username):
        if PACKAGE_HOST not in service:
            return None
        token = _get_fresh_access_token()
        if not token:
            return None
        # Forgejo's package-download auth path accepts a Keycloak JWT as the Basic-auth
        # password with any username (confirmed live against the real instance - different
        # from the upload path, which only accepts a Bearer header) - the literal username
        # value is irrelevant, same as itlc's own git_credential.py "itlc-git-login".
        from keyring.credentials import SimpleCredential

        return SimpleCredential("itlc-packages-login", token)

    def get_password(self, service, username):
        cred = self.get_credential(service, username)
        return cred.password if cred else None

    def set_password(self, service, username, password):
        raise NotImplementedError("read-only: use 'itlc login --scope packages' to authenticate")

    def delete_password(self, service, username):
        raise NotImplementedError("read-only: use 'itlc logout --scope packages' to clear it")


def status_summary() -> Optional[dict]:
    """Issuer/subject for the 'packages' login, or None if not logged in.

    Importable replacement for the removed `itlc packages-auth status` plugin command - lets a
    human (or script) check whether `itlc login --scope packages` has been run and the cached
    session still looks usable, without having to inspect the keyring/context file by hand.
    No dedicated itlc core CLI command was added for this (see the SDK's auth package notes):
    `itlc whoami --scope packages` already surfaces the same issuer/subject/username for this
    scope, so a second, near-duplicate command would just be noise on itlc's command surface.
    """
    info = auth_client.identity("packages.read")
    if info is None:
        return None
    return {
        "issuer": info["issuer"],
        "subject": info["subject"],
        "session": "stored in the system keyring",
    }
