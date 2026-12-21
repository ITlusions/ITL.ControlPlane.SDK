"""Shared secretref resolution: env:/file:/keyring: indirection for credentials, so a plugin
never has to store or print a secret value directly. Extracted from itlc_iac's original,
plugin-local implementation (the first consumer of this pattern) so other plugins can reuse it
instead of writing their own copy.
"""

import os
from pathlib import Path

from itl_controlplane_sdk.plugin.base import cli_name


class SecretRefError(RuntimeError):
    pass


def resolve_secret(ref: str) -> str:
    """Turn a secretref into its actual value. Raises SecretRefError with a message safe to
    print (names the ref's source, never any secret material) when it can't be resolved."""
    if ref.startswith('env:'):
        var = ref.removeprefix('env:')
        value = os.environ.get(var)
        if value is None:
            raise SecretRefError(f'env var {var!r} (from secretref {ref!r}) is not set')
        return value
    if ref.startswith('file:'):
        file_path = ref.removeprefix('file:')
        try:
            return Path(file_path).read_text(encoding='utf-8').strip()
        except OSError as error:
            raise SecretRefError(f'cannot read {file_path!r} (from secretref {ref!r}): {error}') from error
    if ref.startswith('keyring:'):
        try:
            service, username = ref.removeprefix('keyring:').split(':', 1)
        except ValueError as error:
            raise SecretRefError(f'malformed secretref {ref!r}; expected keyring:<service>:<username>') from error
        import keyring
        import keyring.errors
        try:
            value = keyring.get_password(service, username)
        except keyring.errors.KeyringError as error:
            raise SecretRefError(
                f'keyring backend unavailable for secretref {ref!r}: {error}. On Linux this needs a running '
                'Secret Service (gnome-keyring) or KWallet; a headless WSL instance usually has neither - use an '
                'env: or file: secretref there instead.') from error
        if value is None:
            raise SecretRefError(f'no secret stored for {ref!r} (service={service!r}, username={username!r})')
        return value
    raise SecretRefError(f"secretref {ref!r} has no recognised prefix (expected env:/file:/keyring:)")


def store_in_keyring(service: str, username: str, secret: str) -> str:
    """Store `secret` and return the keyring: secretref pointing at it. Raises SecretRefError
    (see resolve_secret) with the same WSL-friendly hint if no backend is available - the caller
    (CLI prompt or web UI form) should catch this and fall back to asking for an env:/file:
    secretref instead."""
    import keyring
    import keyring.errors
    try:
        keyring.set_password(service, username, secret)
    except keyring.errors.KeyringError as error:
        raise SecretRefError(
            f'cannot store a secret in the OS keyring: {error}. On Linux this needs a running Secret Service '
            '(gnome-keyring) or KWallet; a headless WSL instance usually has neither - use an env: or file: '
            'secretref instead.') from error
    return f'keyring:{service}:{username}'


def _secrets_dir(namespace: str | None = None) -> Path:
    """Where the file-vault fallback keeps secrets: ~/.config/<namespace>/secrets, with
    `namespace` defaulting to this CLI's own name (see itl_controlplane_sdk.plugin.cli_name) -
    not hardcoded to any one plugin/CLI's brand."""
    return Path.home() / '.config' / (namespace or cli_name()) / 'secrets'


def _file_vault_path(service: str, username: str, namespace: str | None = None) -> Path:
    # service/username can hold ':' (see resolve_secret's split) and '/' (a provider name could,
    # in principle); neither is a safe filename character, so both become '_' here. Collisions
    # from that are academic for a plugin's own small, fixed set of service/username pairs.
    safe = f'{service}__{username}'.replace('/', '_').replace(':', '_')
    return _secrets_dir(namespace) / safe


def store_in_file_vault(service: str, username: str, secret: str, namespace: str | None = None) -> str:
    """Fallback for store_secret when no OS keyring backend is available (the common case on a
    headless WSL instance with no Secret Service/KWallet running). Plain text on disk, not an
    OS-protected secret store - weaker than keyring, but still: 0600 permissions, not inside the
    git-tracked repo, and reached only through the same file: secretref every other credential
    source already uses, so there's no second code path to audit. Always prefer keyring when
    it's available; this exists so "store a credential so I don't have to re-type it" still
    works somewhere even when it isn't."""
    path = _file_vault_path(service, username, namespace)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.parent.chmod(0o700)
    except OSError:
        pass  # best-effort on platforms where chmod doesn't apply (plain NTFS, no WSL metadata)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(secret)
    except Exception:
        os.close(fd)
        raise
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return f'file:{path}'


def store_secret(service: str, username: str, secret: str, namespace: str | None = None) -> tuple[str, str | None]:
    """Store a credential entered interactively (CLI prompt or web UI form) so it doesn't have
    to be re-typed next time. Returns (secretref, warning) - warning is None when the OS keyring
    took it, or a user-facing (secret-free) explanation when it fell back to the on-disk vault.
    Never raises for "no keyring backend"; only a genuine write failure (disk full, permissions)
    still propagates."""
    try:
        return store_in_keyring(service, username, secret), None
    except SecretRefError as error:
        ref = store_in_file_vault(service, username, secret, namespace)
        return ref, (
            f'No OS keyring backend was available, so this was saved to a permissions-restricted file instead of '
            f'your OS credential store ({error}).')
