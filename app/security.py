import os
import base64
import hashlib
from cryptography.fernet import Fernet, InvalidToken


def _get_fernet() -> Fernet:
    """Return a Fernet instance derived from APP_SECRET_KEY env variable.

    The secret is hashed with SHA-256 and base64-urlsafe encoded to obtain
    a 32-byte key compatible with Fernet. Raises RuntimeError if the
    environment variable is missing.
    """
    secret = os.getenv("APP_SECRET_KEY")
    if not secret:
        raise RuntimeError(
            "APP_SECRET_KEY environment variable must be set for encryption/decryption"
        )
    key_material = hashlib.sha256(secret.encode(), usedforsecurity=True).digest()
    key = base64.urlsafe_b64encode(key_material)
    return Fernet(key)


def encrypt_value(plaintext: str) -> str:
    """Encrypt and return base64-encoded ciphertext string."""
    if plaintext is None:
        raise ValueError("Cannot encrypt None value")
    f = _get_fernet()
    return f.encrypt(plaintext.encode()).decode()


def decrypt_value(ciphertext: str) -> str:
    """Decrypt previously encrypted value. Raises ValueError on failure."""
    if ciphertext is None:
        raise ValueError("Cannot decrypt None value")
    f = _get_fernet()
    try:
        return f.decrypt(ciphertext.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("Decryption failed – invalid token or key") from exc
