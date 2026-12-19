"""Sign and verify files: Ed25519 envelopes for packaged files, and cosign bundles checked against a signer identity."""

import base64
import json
import subprocess  # nosec B404 - subprocess module used with fixed commands, no user input
import tempfile
from pathlib import Path

import yaml
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

SIGNATURE_SUFFIX = '.sigstore.json'


def canonical_yaml(data, exclude=()):
    """Return a mapping as YAML with sorted keys, leaving out the excluded top-level keys."""
    body = {key: value for key, value in data.items() if key not in exclude}
    return yaml.safe_dump(body, sort_keys=True).encode('utf-8')


def bundle_path(path):
    """Return the sigstore bundle path that sits next to a file."""
    path = Path(path)
    return path.with_name(path.name + SIGNATURE_SUFFIX)


def b64encode(data):
    """Return URL-safe base64 text of bytes, without padding."""
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def b64decode(text):
    """Return the bytes of URL-safe base64 text without padding."""
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


class Ed25519Envelope:
    """Sign bytes with an Ed25519 private key; the envelope is <prefix>.<kid>.<signature>."""

    def __init__(self, prefix, key_folder='keys'):
        """Store the envelope prefix and the folder, below a package, that holds the public keys.

        Args:
            prefix: Text that starts every envelope, such as CFG1.
            key_folder: Folder of public keys, named <kid>.pub, relative to the package.
        """
        self.prefix = prefix
        self.key_folder = key_folder

    def sign(self, data, private_key_path, kid):
        """Return the envelope of the bytes, signed with the PEM private key of the key id."""
        key = serialization.load_pem_private_key(Path(private_key_path).read_bytes(), password=None)
        if not isinstance(key, Ed25519PrivateKey):
            raise ValueError(f'{private_key_path} is not an Ed25519 private key')
        return f'{self.prefix}.{kid}.{b64encode(key.sign(data))}\n'

    def verify(self, package, data, envelope_text):
        """Raise ValueError unless the envelope names a public key in the package that verifies the bytes."""
        parts = envelope_text.strip().split('.')
        if len(parts) != 3 or parts[0] != self.prefix:
            raise ValueError('malformed signature envelope')
        _, kid, encoded = parts
        key_path = Path(package) / self.key_folder / f'{kid}.pub'
        if not key_path.is_file():
            raise ValueError(f'unknown signing key {kid}')
        public_key = serialization.load_pem_public_key(key_path.read_bytes())
        try:
            public_key.verify(b64decode(encoded), data)
        except InvalidSignature:
            raise ValueError('signature does not match; the content changed after signing') from None

    @staticmethod
    def generate(kid, private_dir, public_dir):
        """Create an Ed25519 keypair; the private key goes to private_dir and the public key to public_dir."""
        private_path = Path(private_dir) / f'{kid}.key'
        public_path = Path(public_dir) / f'{kid}.pub'
        if private_path.exists() or public_path.exists():
            raise ValueError(f'refusing to overwrite the existing key {kid}')
        private_path.parent.mkdir(parents=True, exist_ok=True)
        public_path.parent.mkdir(parents=True, exist_ok=True)
        key = Ed25519PrivateKey.generate()
        private_path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        public_path.write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
        return private_path, public_path


class CosignVerifier:
    """Verify files and mappings with cosign against one signer identity pattern and OIDC issuer."""

    def __init__(self, identity, issuer, runner=subprocess.run):
        """Store the identity pattern, the OIDC issuer and the process runner used to call cosign.

        Args:
            identity: Regular expression that the signing certificate identity must match.
            issuer: OIDC issuer URL of the signing certificate.
            runner: Callable that runs processes; subprocess.run when omitted.
        """
        self.identity = identity
        self.issuer = issuer
        self.runner = runner

    def verify_blob(self, content, bundle, label):
        """Raise RuntimeError when cosign rejects the content file with the bundle file."""
        result = self.runner(
            ['cosign', 'verify-blob',
             '--bundle', str(bundle),
             '--certificate-identity-regexp', self.identity,
             '--certificate-oidc-issuer', self.issuer,
             str(content)],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f'{label}: signature verification failed: {result.stderr.strip()}')

    def verify_mapping(self, data, bundle, label, exclude=()):
        """Raise RuntimeError when the mapping, without the excluded keys, does not verify against the bundle mapping."""
        with tempfile.TemporaryDirectory() as directory:
            content = Path(directory) / 'content.yaml'
            content.write_bytes(canonical_yaml(data, exclude))
            bundle_file = Path(directory) / 'content.sigstore.json'
            bundle_file.write_text(json.dumps(bundle), encoding='utf-8')
            self.verify_blob(content, bundle_file, label)
