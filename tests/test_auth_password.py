import pytest

from app.auth.password import WeakPassword, check_strength, hash_password, verify_password


def test_hash_is_salted_and_verifiable():
    h1, h2 = hash_password("un-mot-de-passe-long"), hash_password("un-mot-de-passe-long")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert verify_password("un-mot-de-passe-long", h1)
    assert not verify_password("un-mot-de-passe-lonG", h1)


@pytest.mark.parametrize("stored", ["", "x", "bcrypt$a$b", "scrypt$1$2$3$!!$!!", "scrypt$a$b$c$d$e"])
def test_malformed_hash_is_just_false(stored):
    assert verify_password("nimporte", stored) is False


def test_password_is_not_stored_in_clear():
    assert "secret-tres-long" not in hash_password("secret-tres-long")


def test_strength_rules():
    check_strength("long-enough-123")
    with pytest.raises(WeakPassword):
        check_strength("court")
    with pytest.raises(WeakPassword):
        check_strength("ana@exemple.ma", "ANA@exemple.ma")
