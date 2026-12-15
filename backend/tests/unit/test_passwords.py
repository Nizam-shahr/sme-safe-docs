from app.auth.passwords import hash_password, verify_password


def test_hash_is_argon2id_and_never_the_plain_password() -> None:
    hashed = hash_password("correct horse battery staple")
    assert hashed.startswith("$argon2id$")
    assert "correct horse" not in hashed


def test_same_password_hashes_differently_each_time() -> None:
    assert hash_password("pw-123456") != hash_password("pw-123456")


def test_verify_accepts_the_right_password() -> None:
    assert verify_password(hash_password("pw-123456"), "pw-123456")


def test_verify_rejects_a_wrong_password() -> None:
    assert not verify_password(hash_password("pw-123456"), "pw-654321")


def test_verify_rejects_a_malformed_hash() -> None:
    assert not verify_password("not-a-hash", "pw-123456")
