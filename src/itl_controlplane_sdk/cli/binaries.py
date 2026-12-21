"""Install pinned command-line binaries into a managed folder, checking each download against its SHA-256 digest."""

import hashlib
import os
import platform
import urllib.request
from pathlib import Path

from itl_controlplane_sdk.plugin.base import cli_name

FETCH_TIMEOUT_SECONDS = 60


def install_dir():
    """Return the managed binary folder: %LOCALAPPDATA%\\<cli_name>\\bin on Windows, ~/.local/bin
    elsewhere - <cli_name> is this CLI's own name (see itl_controlplane_sdk.plugin.cli_name),
    "itlc" by default."""
    if platform.system().lower() == 'windows':
        return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / cli_name() / 'bin'
    return Path.home() / '.local' / 'bin'


def fetch(url):
    """Return the bytes at a fixed HTTPS URL, with a timeout."""
    if not url.startswith('https://'):
        raise ValueError('fetch only accepts https URLs')
    with urllib.request.urlopen(url, timeout=FETCH_TIMEOUT_SECONDS) as response:  # noqa: S310 - https enforced above  # nosec B310
        return response.read()


def sha256_hex(data):
    """Return the lowercase SHA-256 hex digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def digest_from_checksums(checksums, asset):
    """Return the digest that a `<digest>  <name>` checksum file lists for an asset, or None when it is absent."""
    for line in checksums.splitlines():
        fields = line.split()
        if fields and fields[-1] == asset:
            return fields[0]
    return None


class ManagedBinary:
    """One binary in the managed folder, with the version it was installed at kept in a sidecar file."""

    def __init__(self, name, directory=None):
        """Store the binary name and the folder to install into; the default folder is install_dir().

        Args:
            name: Binary name without an extension, such as argocd.
            directory: Folder that holds the binary; install_dir() when omitted.
        """
        self.name = name
        self.directory = Path(directory) if directory else install_dir()

    @property
    def file_name(self):
        """Return the binary file name, with .exe on Windows."""
        return f'{self.name}.exe' if platform.system().lower() == 'windows' else self.name

    @property
    def path(self):
        """Return the full path of the binary."""
        return self.directory / self.file_name

    @property
    def version_path(self):
        """Return the path of the file that records the installed version."""
        return self.directory / f'{self.name}.version'

    def installed_version(self):
        """Return the installed version, or None when the binary or its version file is missing."""
        if not (self.path.exists() and self.version_path.exists()):
            return None
        return self.version_path.read_text(encoding='utf-8').strip()

    def install(self, data, expected_sha256, version):
        """Write the downloaded bytes as the binary and record its version; return the binary path.

        Args:
            data: Downloaded bytes of the binary.
            expected_sha256: Digest the bytes must have.
            version: Version to record next to the binary.

        Raises:
            RuntimeError: When the digest does not match; nothing is written then.
        """
        if sha256_hex(data) != expected_sha256:
            raise RuntimeError(f'checksum mismatch for {self.file_name}; not installing')
        return self._write(data, version)

    def install_from_archive(self, archive_data, expected_sha256, version, extract):
        """Verify a downloaded archive's checksum, extract the binary payload from it, and
        install that payload exactly like install() does - for a release distributed as a
        .zip/.tgz rather than a bare binary (e.g. Tailscale's CLI).

        Args:
            archive_data: Downloaded bytes of the archive (not the binary itself).
            expected_sha256: Digest the *archive* bytes must have.
            version: Version to record next to the binary.
            extract: Callable taking the archive bytes and returning the binary's own bytes
                (e.g. reading one named member out of a zipfile/tarfile).

        Raises:
            RuntimeError: When the archive's digest does not match; nothing is written then.
        """
        if sha256_hex(archive_data) != expected_sha256:
            raise RuntimeError(f'checksum mismatch for {self.file_name} archive; not installing')
        return self._write(extract(archive_data), version)

    def _write(self, data, version):
        """Atomically write `data` as this binary (chmod +x outside Windows) and record
        `version` next to it; shared by install() and install_from_archive() once each has
        already verified whatever checksum applies to its own input."""
        self.directory.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_name(self.file_name + '.part')
        partial.write_bytes(data)
        if platform.system().lower() != 'windows':
            partial.chmod(0o755)
        partial.replace(self.path)
        self.version_path.write_text(version, encoding='utf-8')
        return self.path
