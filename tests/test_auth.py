from app.auth import hash_password, verify_password

def test_password_hash_round_trip():
    encoded = hash_password("a-long-local-test-password")
    assert verify_password("a-long-local-test-password", encoded)
    assert not verify_password("incorrect-password", encoded)

def test_password_policy():
    try:
        hash_password("short")
    except ValueError as exc:
        assert "12 characters" in str(exc)
    else:
        raise AssertionError("Short passwords must be rejected")
