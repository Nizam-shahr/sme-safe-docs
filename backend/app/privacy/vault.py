"""Encrypted PII vault: store originals behind placeholders, restore them by role.

Each original is encrypted with AES-256-GCM under a fresh random 12-byte nonce. The
row's chunk ID, placeholder and key version are authenticated as associated data,
so a ciphertext copied onto another row fails to decrypt. Failures raise; they never
fall back to placeholders or partial text, and errors never include values or keys.

Who may unmask is decided by the database: RLS on pii_vault shows a row only when
its chunk is visible to the roles set for the transaction.
"""

import base64
import binascii
import os
from collections.abc import Sequence
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PiiVault
from app.privacy.masking import Replacement

KEY_BYTES = 32
NONCE_BYTES = 12
CURRENT_KEY_VERSION = 1


class VaultKeyError(RuntimeError):
    """The vault key is missing or malformed."""


class VaultDecryptionError(Exception):
    """A vault value could not be decrypted: wrong key, tampered or moved row."""


@dataclass(frozen=True)
class EncryptedValue:
    """Ciphertext of one original, with the nonce and key version it needs."""

    nonce: bytes
    ciphertext: bytes
    key_version: int


def parse_vault_key(encoded: str) -> bytes:
    """Decode PII_VAULT_KEY (base64) and require exactly 32 bytes."""
    message = f"PII_VAULT_KEY must be base64 of exactly {KEY_BYTES} random bytes."
    try:
        key = base64.b64decode(encoded, validate=True)
    except binascii.Error:
        raise VaultKeyError(message) from None
    if len(key) != KEY_BYTES:
        raise VaultKeyError(message)
    return key


def _associated_data(chunk_id: int, placeholder: str, key_version: int) -> bytes:
    """Bind a ciphertext to its row: chunk, placeholder and key version."""
    return f"{key_version}:{chunk_id}:{placeholder}".encode()


class VaultCipher:
    """AES-256-GCM for vault values under one key version."""

    def __init__(self, key: bytes, key_version: int = CURRENT_KEY_VERSION) -> None:
        if len(key) != KEY_BYTES:
            raise VaultKeyError(f"The vault key must be exactly {KEY_BYTES} bytes.")
        self._aead = AESGCM(key)
        self._key_version = key_version

    def encrypt(self, value: str, chunk_id: int, placeholder: str) -> EncryptedValue:
        """Encrypt one original for its row, with a fresh random nonce."""
        nonce = os.urandom(NONCE_BYTES)
        aad = _associated_data(chunk_id, placeholder, self._key_version)
        ciphertext = self._aead.encrypt(nonce, value.encode(), aad)
        return EncryptedValue(nonce, ciphertext, self._key_version)

    def decrypt(self, encrypted: EncryptedValue, chunk_id: int, placeholder: str) -> str:
        """Decrypt one original; raise VaultDecryptionError if anything does not match."""
        if encrypted.key_version != self._key_version:
            raise VaultDecryptionError("Vault value uses an unknown key version.")
        aad = _associated_data(chunk_id, placeholder, encrypted.key_version)
        try:
            plaintext = self._aead.decrypt(encrypted.nonce, encrypted.ciphertext, aad)
        except InvalidTag:
            raise VaultDecryptionError("Vault value failed authentication.") from None
        return plaintext.decode()


def store_originals(
    session: Session, cipher: VaultCipher, chunk_id: int, replacements: Sequence[Replacement]
) -> None:
    """Encrypt and add one vault row per placeholder of a chunk (caller commits)."""
    for replacement in replacements:
        encrypted = cipher.encrypt(replacement.original, chunk_id, replacement.placeholder)
        session.add(
            PiiVault(
                chunk_id=chunk_id,
                placeholder=replacement.placeholder,
                original_value_encrypted=encrypted.ciphertext,
                nonce=encrypted.nonce,
                key_version=encrypted.key_version,
            )
        )
    session.flush()


def unmask(session: Session, cipher: VaultCipher, chunk_id: int, text: str) -> str:
    """Restore the originals in a chunk's text that the session's roles may see.

    RLS returns no vault rows for chunks the roles cannot see, so their
    placeholders stay. A row that is visible but fails to decrypt raises.
    """
    rows = session.scalars(select(PiiVault).where(PiiVault.chunk_id == chunk_id))
    for row in rows:
        encrypted = EncryptedValue(row.nonce, row.original_value_encrypted, row.key_version)
        text = text.replace(row.placeholder, cipher.decrypt(encrypted, chunk_id, row.placeholder))
    return text
