"""AES-256-GCM encryption of PII originals: round trip, tamper and row binding."""

import base64
import os
from dataclasses import replace

import pytest

from app.privacy.vault import (
    KEY_BYTES,
    NONCE_BYTES,
    EncryptedValue,
    VaultCipher,
    VaultDecryptionError,
    VaultKeyError,
    parse_vault_key,
)

ORIGINAL = "AB 12 34 56 C"
PLACEHOLDER = "<UK_NI_NUMBER_1>"
CHUNK_ID = 7


@pytest.fixture
def cipher() -> VaultCipher:
    return VaultCipher(os.urandom(KEY_BYTES))


def _flip_first_bit(data: bytes) -> bytes:
    return bytes([data[0] ^ 1]) + data[1:]


def test_round_trip(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    assert cipher.decrypt(encrypted, CHUNK_ID, PLACEHOLDER) == ORIGINAL


def test_ciphertext_does_not_contain_the_original(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    assert ORIGINAL.encode() not in encrypted.ciphertext


def test_each_encryption_uses_a_fresh_nonce(cipher: VaultCipher) -> None:
    first = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    second = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    assert len(first.nonce) == len(second.nonce) == NONCE_BYTES
    assert first.nonce != second.nonce
    assert first.ciphertext != second.ciphertext


def test_tampered_ciphertext_fails(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    tampered = replace(encrypted, ciphertext=_flip_first_bit(encrypted.ciphertext))
    with pytest.raises(VaultDecryptionError):
        cipher.decrypt(tampered, CHUNK_ID, PLACEHOLDER)


def test_tampered_nonce_fails(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    tampered = replace(encrypted, nonce=_flip_first_bit(encrypted.nonce))
    with pytest.raises(VaultDecryptionError):
        cipher.decrypt(tampered, CHUNK_ID, PLACEHOLDER)


def test_value_copied_to_another_chunk_fails(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    with pytest.raises(VaultDecryptionError):
        cipher.decrypt(encrypted, CHUNK_ID + 1, PLACEHOLDER)


def test_value_copied_to_another_placeholder_fails(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    with pytest.raises(VaultDecryptionError):
        cipher.decrypt(encrypted, CHUNK_ID, "<PERSON_1>")


def test_wrong_key_fails(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    with pytest.raises(VaultDecryptionError):
        VaultCipher(os.urandom(KEY_BYTES)).decrypt(encrypted, CHUNK_ID, PLACEHOLDER)


def test_unknown_key_version_fails(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    with pytest.raises(VaultDecryptionError, match="key version"):
        cipher.decrypt(replace(encrypted, key_version=2), CHUNK_ID, PLACEHOLDER)


def test_encrypted_value_records_the_key_version() -> None:
    cipher = VaultCipher(os.urandom(KEY_BYTES), key_version=3)
    assert cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER).key_version == 3


def test_decryption_error_does_not_reveal_data(cipher: VaultCipher) -> None:
    encrypted = cipher.encrypt(ORIGINAL, CHUNK_ID, PLACEHOLDER)
    tampered = EncryptedValue(encrypted.nonce, b"\x00" + encrypted.ciphertext[1:], 1)
    with pytest.raises(VaultDecryptionError) as error:
        cipher.decrypt(tampered, CHUNK_ID, PLACEHOLDER)
    assert ORIGINAL not in str(error.value)
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_cipher_refuses_a_key_of_the_wrong_length() -> None:
    with pytest.raises(VaultKeyError):
        VaultCipher(os.urandom(16))


def test_parse_vault_key_accepts_32_base64_bytes() -> None:
    key = os.urandom(KEY_BYTES)
    assert parse_vault_key(base64.b64encode(key).decode()) == key


@pytest.mark.parametrize(
    "encoded",
    [
        "",
        "change-me",
        "not base64 at all!!",
        base64.b64encode(os.urandom(16)).decode(),
        base64.b64encode(os.urandom(33)).decode(),
    ],
)
def test_parse_vault_key_rejects_bad_keys(encoded: str) -> None:
    with pytest.raises(VaultKeyError) as error:
        parse_vault_key(encoded)
    assert error.value.__cause__ is None
    if encoded:
        assert encoded not in str(error.value)
