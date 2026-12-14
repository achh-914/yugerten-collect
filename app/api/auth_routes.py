"""Connexion par email + mot de passe, session par cookie HttpOnly signé."""
import json
import time
from collections import defaultdict, deque
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.auth import session as sess
from app.auth.password import verify_dummy, verify_password
from app.auth.users import SessionUser, current_user, find_for_login
from app.core.config import settings

router = APIRouter(prefix="/auth", tags=["auth"])

# Anti-force-brute, en mémoire (un seul processus). À remplacer par un store
# partagé (Redis/base) si l'API tourne en plusieurs processus.
_FAILS: dict[tuple[str, str], deque] = defaultdict(deque)
MAX_FAILS, WINDOW = 5, 600


def _throttled(key: tuple[str, str]) -> bool:
    q, now = _FAILS[key], time.time()
    while q and q[0] < now - WINDOW:
        q.popleft()
    return len(q) >= MAX_FAILS


async def _credentials(request: Request) -> tuple[str, str]:
    raw = await request.body()
    try:
        if "json" in request.headers.get("content-type", ""):
            data = json.loads(raw or b"{}")
        else:
            data = {k: v[0] for k, v in parse_qs(raw.decode()).items()}
        return str(data.get("email", "")), str(data.get("password", ""))
    except Exception:
        raise HTTPException(status_code=400, detail="requête invalide")


@router.post("/login")
async def login(request: Request, response: Response):
    email, password = await _credentials(request)
    email = email.strip().lower()
    key = (email, request.client.host if request.client else "?")
    if _throttled(key):
        raise HTTPException(status_code=429, detail="trop de tentatives, réessayez plus tard")

    row = find_for_login(email) if email else None
    ok = False
    if row is None:
        verify_dummy(password)
    else:
        ok = verify_password(password, row.password_hash) and row.active
    if not ok:
        _FAILS[key].append(time.time())
        raise HTTPException(status_code=401, detail="identifiants invalides")

    _FAILS.pop(key, None)
    token = sess.sign_session(row.id, row.tenant_id, row.session_version)
    response.set_cookie(
        sess.COOKIE_NAME, token, max_age=settings.session_hours * 3600,
        httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    return {"email": email, "role": row.role}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(sess.COOKIE_NAME, path="/")
    return {"status": "ok"}


def require_session_user(request: Request) -> SessionUser:
    """Dépendance pour les pages/API de l'interface: utilisateur connecté + son tenant."""
    data = sess.read_session(request.cookies.get(sess.COOKIE_NAME))
    if data is None:
        raise HTTPException(status_code=401, detail="non connecté")
    try:
        user = current_user(UUID(data["u"]), UUID(data["t"]), int(data["v"]))
    except (KeyError, ValueError):
        user = None
    if user is None:
        raise HTTPException(status_code=401, detail="session invalide")
    return user


@router.get("/me")
def me(user: SessionUser = Depends(require_session_user)):
    return {"email": user.email, "role": user.role}
