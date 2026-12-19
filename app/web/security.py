"""CSRF + blobs signés pour l'interface web (aucun état serveur).

- csrf_token: dérivé du cookie de session (change à chaque connexion), vérifié sur
  TOUT formulaire POST connecté. Le cookie est déjà SameSite=Lax: c'est la 2e barrière.
- sign_blob / read_blob: données (ex. factures validées à l'écran de revue) signées,
  liées à un tenant et à un usage, avec expiration. Une personne ne peut ni les
  modifier ni les rejouer dans un autre compte."""
import hashlib
import hmac
import json
import time
from uuid import UUID

from app.auth.session import _b64, _key, _unb64


def _mac(label: bytes, data: bytes) -> str:
    return _b64(hmac.new(_key(), label + b"|" + data, hashlib.sha256).digest())


def csrf_token(session_cookie: str) -> str:
    return _mac(b"csrf", session_cookie.encode())


def csrf_ok(session_cookie: str, submitted: str | None) -> bool:
    return bool(submitted) and hmac.compare_digest(csrf_token(session_cookie), submitted)


def sign_blob(purpose: str, tenant_id: UUID, data, ttl_seconds: int = 3600,
              now: float | None = None) -> str:
    now = time.time() if now is None else now
    body = {"p": purpose, "t": str(tenant_id), "exp": int(now + ttl_seconds), "d": data}
    raw = _b64(json.dumps(body, separators=(",", ":")).encode())
    return f"{raw}.{_mac(b'blob', raw.encode())}"


def read_blob(purpose: str, tenant_id: UUID, token: str | None, now: float | None = None):
    """Retourne les données, ou None si signature, usage, tenant ou date ne vont pas."""
    if not token or token.count(".") != 1:
        return None
    raw, sig = token.split(".")
    if not hmac.compare_digest(sig, _mac(b"blob", raw.encode())):
        return None
    try:
        body = json.loads(_unb64(raw))
    except Exception:
        return None
    now = time.time() if now is None else now
    if (not isinstance(body, dict) or body.get("p") != purpose
            or body.get("t") != str(tenant_id) or body.get("exp", 0) < now):
        return None
    return body.get("d")
