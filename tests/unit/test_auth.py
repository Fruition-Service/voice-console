from voice_orchestrator.auth import (
    SESSION_TTL_SECS,
    hash_password,
    make_session_token,
    read_session_token,
    verify_password,
)


def test_password_hash_roundtrip() -> None:
    h = hash_password("correct horse battery")
    assert h.startswith("scrypt$")
    assert verify_password("correct horse battery", h)
    assert not verify_password("wrong password!!", h)
    assert not verify_password("x", "garbage")
    assert hash_password("same") != hash_password("same")  # salted


def test_session_token_valid_tampered_expired() -> None:
    tok = make_session_token("user-1", "secret", now=1000)
    s = read_session_token(tok, "secret", now=1001)
    assert s is not None and s.user_id == "user-1"
    assert read_session_token(tok, "other-secret", now=1001) is None
    body, sig = tok.split(".")
    assert read_session_token(body + "x." + sig, "secret", now=1001) is None
    assert read_session_token(tok, "secret", now=1000 + SESSION_TTL_SECS + 1) is None
    assert read_session_token("not-a-token", "secret") is None
