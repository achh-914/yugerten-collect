"""Cookie de session signé (HMAC-SHA256), sans table de sessions.

Le cookie contient user_id, tenant_id, version et expiration. À CHAQUE requête
l'utilisateur est relu en base (actif? même tenant? même session_version?):
désactiver un compte ou incrémenter session_version déconnecte immédiatement."""
import base64
import hashlib
import hmac
import json
import time

from app.core.config import settings

COOKIE_NAME = "yc_session"
MIN_SECRET_LENGTH = 32
# valeurs copiées telles quelles depuis .env.prod.example: refusées
PLACEHOLDER_PREFIXES = ("generer-", "changez-")


def _key() -> bytes:
    key = settings.secret_key
    if not key or len(key) < MIN_SECRET_LENGTH:
        raise RuntimeError(
            f"SECRET_KEY manquant ou trop court (minimum {MIN_SECRET_LENGTH} caractères)")
    if key.lower().startswith(PLACEHOLDER_PREFIXES):
        raise RuntimeError("SECRET_KEY est la valeur d'exemple: générez-en une vraie")
    return key.encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sign(payload_b64: str) -> str:
    return _b64(hmac.new(_key(), payload_b64.encode(), hashlib.sha256).digest())


def sign_session(user_id, tenant_id, version: int, now: float | None = None,
                 ttl_seconds: int | None = None) -> str:
    now = time.time() if now is None else now
    ttl = settings.session_hours * 3600 if ttl_seconds is None else ttl_seconds
    payload = {"u": str(user_id), "t": str(tenant_id), "v": version, "exp": int(now + ttl)}
    p = _b64(json.dumps(payload, separators=(",", ":")).encode())
    return f"{p}.{_sign(p)}"


def read_session(token: str | None, now: float | None = None) -> dict | None:
    """Retourne le contenu si la signature et la date sont valides, sinon None."""
    if not token or token.count(".") != 1:
        return None
    p, sig = token.split(".")
    if not hmac.compare_digest(sig, _sign(p)):
        return None
    try:
        data = json.loads(_unb64(p))
    except Exception:
        return None
    now = time.time() if now is None else now
    if not isinstance(data, dict) or data.get("exp", 0) < now:
        return None
    return data
