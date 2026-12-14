"""Hachage des mots de passe: scrypt (bibliothèque standard, aucune dépendance).

Format stocké: scrypt$N$r$p$sel_b64$hash_b64 — les paramètres sont dans la
valeur, on peut donc les durcir plus tard sans casser les anciens comptes."""
import base64
import hashlib
import hmac
import os

N, R, P = 2**15, 8, 1
MAXMEM = 128 * 1024 * 1024
MIN_LENGTH = 10


class WeakPassword(ValueError):
    pass


def check_strength(password: str, email: str = "") -> None:
    if len(password) < MIN_LENGTH:
        raise WeakPassword(f"mot de passe trop court (minimum {MIN_LENGTH} caractères)")
    if email and password.lower() == email.lower():
        raise WeakPassword("le mot de passe ne doit pas être l'email")


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, maxmem=MAXMEM, dklen=32)
    return f"scrypt${N}${R}${P}${_b64(salt)}${_b64(h)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        got = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64),
                             n=int(n), r=int(r), p=int(p), maxmem=MAXMEM, dklen=len(expected))
    except Exception:
        return False
    return hmac.compare_digest(got, expected)


_dummy: str | None = None


def verify_dummy(password: str) -> None:
    """Même coût de calcul quand l'email n'existe pas (pas de fuite par le temps)."""
    global _dummy
    if _dummy is None:
        _dummy = hash_password("dummy-password-not-used")
    verify_password(password, _dummy)
