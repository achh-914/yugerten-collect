"""Pages de l'application (connexion, tableau de bord, factures, import).

Tout est rendu côté serveur, sans JavaScript. Le tenant vient UNIQUEMENT de la
session (cookie signé, relu en base à chaque requête), jamais d'un champ de formulaire.
Chaque POST connecté exige un jeton CSRF."""
import logging
import time
from uuid import UUID

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse

from app.api import auth_routes
from app.auth import session as sess
from app.auth.password import verify_dummy, verify_password
from app.auth.users import SessionUser, current_user, find_for_login
from app.core.config import settings
from app.core.tenant_context import tenant_scope
from app.invoices.aging import BUCKETS, build_aging
from app.invoices.importer import import_parsed
from app.web import imports, queries
from app.web.priorities import BUCKET_LABELS, chase_list, invoice_status
from app.web.render import render
from app.web.security import csrf_ok, csrf_token, read_blob, sign_blob

log = logging.getLogger("yugerten.web")
router = APIRouter(prefix="/app", tags=["web"], include_in_schema=False)

FILTERS = {"retard": "En retard", "ouvertes": "Non soldées", "toutes": "Toutes"}
IMPORT_PURPOSE = "import-review"


def _redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def _session(request: Request) -> tuple[SessionUser, str] | None:
    cookie = request.cookies.get(sess.COOKIE_NAME)
    data = sess.read_session(cookie)
    if data is None:
        return None
    try:
        user = current_user(UUID(data["u"]), UUID(data["t"]), int(data["v"]))
    except (KeyError, ValueError):
        return None
    return (user, cookie) if user else None


def _page(template: str, user: SessionUser, cookie: str, active: str, **ctx):
    return render(template, user=user, csrf=csrf_token(cookie), active=active, **ctx)


# ---------- connexion ----------

@router.get("/login")
def login_form(request: Request):
    if _session(request):
        return _redirect("/app")
    return render("login.html", error=None)


@router.post("/login")
def login_submit(request: Request, email: str = Form(""), password: str = Form("")):
    email = email.strip().lower()
    key = (email, request.client.host if request.client else "?")
    if auth_routes._throttled(key):
        return render("login.html", status_code=429,
                      error="Trop de tentatives. Réessayez dans quelques minutes.", email=email)
    row = find_for_login(email) if email else None
    ok = False
    if row is None:
        verify_dummy(password)
    else:
        ok = verify_password(password, row.password_hash) and row.active
    if not ok:
        auth_routes._FAILS[key].append(time.time())
        return render("login.html", status_code=401,
                      error="Email ou mot de passe incorrect.", email=email)
    auth_routes._FAILS.pop(key, None)
    token = sess.sign_session(row.id, row.tenant_id, row.session_version)
    resp = _redirect("/app")
    resp.set_cookie(sess.COOKIE_NAME, token, max_age=settings.session_hours * 3600,
                    httponly=True, secure=settings.cookie_secure, samesite="lax", path="/")
    return resp


@router.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    s = _session(request)
    if s is None:
        return _redirect("/app/login")
    if not csrf_ok(s[1], csrf):
        return render("message.html", status_code=403, user=s[0], csrf=csrf_token(s[1]),
                      active="", title="Action refusée",
                      text="Le formulaire a expiré. Rechargez la page et réessayez.")
    resp = _redirect("/app/login")
    resp.delete_cookie(sess.COOKIE_NAME, path="/")
    return resp


# ---------- tableau de bord ----------

@router.get("")
def dashboard(request: Request, created: int = 0, updated: int = 0):
    s = _session(request)
    if s is None:
        return _redirect("/app/login")
    user, cookie = s
    today = queries.today_local()
    with tenant_scope(user.tenant_id):
        rows = queries.load_invoices()
    report = build_aging(rows, today)
    chases = chase_list(rows, today)
    open_rows = [r for r in rows if r.open_balance > 0]
    overdue = [r for r in open_rows if r.due_date < today]
    return _page(
        "dashboard.html", user, cookie, "dashboard",
        today=today, buckets=BUCKETS, labels=BUCKET_LABELS, report=report,
        chases=chases[:10], more_chases=max(0, len(chases) - 10),
        open_count=len(open_rows), overdue_count=len(overdue),
        held_count=sum(1 for r in open_rows if r.on_hold),
        empty=not rows, flash_created=max(0, min(created, 100000)),
        flash_updated=max(0, min(updated, 100000)),
    )


# ---------- factures ----------

@router.get("/invoices")
def invoices(request: Request, f: str = "retard"):
    s = _session(request)
    if s is None:
        return _redirect("/app/login")
    user, cookie = s
    f = f if f in FILTERS else "retard"
    today = queries.today_local()
    with tenant_scope(user.tenant_id):
        rows = queries.load_invoices()
    if f == "retard":
        rows = [r for r in rows if r.open_balance > 0 and r.due_date < today]
    elif f == "ouvertes":
        rows = [r for r in rows if r.open_balance > 0]
    rows.sort(key=lambda r: (r.due_date, r.invoice_number))
    shown = rows[:500]
    items = [(r, *invoice_status(r, today)) for r in shown]
    return _page("invoices.html", user, cookie, "invoices", items=items, filters=FILTERS,
                 current=f, total=len(rows), truncated=len(rows) > len(shown), today=today)


# ---------- import ----------

@router.get("/import")
def import_form(request: Request):
    s = _session(request)
    if s is None:
        return _redirect("/app/login")
    return _page("import.html", *s, "import", max_files=imports.MAX_FILES,
                 max_mb=imports.MAX_BYTES // 1024 // 1024)


@router.post("/import")
def import_review(request: Request, csrf: str = Form(""),
                  files: list[UploadFile] = File(default=[])):
    s = _session(request)
    if s is None:
        return _redirect("/app/login")
    user, cookie = s
    if not csrf_ok(cookie, csrf):
        return _page("message.html", user, cookie, "import", status_code=403,
                     title="Action refusée",
                     text="Le formulaire a expiré. Rechargez la page et réessayez.")
    files = [f for f in files if f.filename]
    if not files:
        return _page("message.html", user, cookie, "import", status_code=400,
                     title="Aucun fichier", text="Choisissez au moins un fichier PDF ou CSV.")
    if len(files) > imports.MAX_FILES:
        return _page("message.html", user, cookie, "import", status_code=400,
                     title="Trop de fichiers",
                     text=f"Maximum {imports.MAX_FILES} fichiers par envoi.")

    uploads = [(f.filename, f.file.read(imports.MAX_BYTES + 1)) for f in files]
    analysis = imports.analyse_uploads(uploads)

    with tenant_scope(user.tenant_id):
        existing = queries.existing_balances([r.row.invoice_number for r in analysis.rows])
    ok_rows = []
    for sr in analysis.rows:
        prev = existing.get(sr.row.invoice_number)
        ok_rows.append((sr, prev))
    blob = (sign_blob(IMPORT_PURPOSE, user.tenant_id, imports.encode_rows(analysis.rows))
            if analysis.rows else None)
    log.info("import analysé tenant=%s ok=%d signalées=%d", user.tenant_id,
             len(analysis.rows), len(analysis.flagged))
    return _page("review.html", user, cookie, "import", analysis=analysis,
                 ok_rows=ok_rows, blob=blob,
                 new_count=sum(1 for _, p in ok_rows if p is None),
                 update_count=sum(1 for _, p in ok_rows if p is not None))


@router.post("/import/confirm")
def import_confirm(request: Request, csrf: str = Form(""), blob: str = Form("")):
    s = _session(request)
    if s is None:
        return _redirect("/app/login")
    user, cookie = s
    if not csrf_ok(cookie, csrf):
        return _page("message.html", user, cookie, "import", status_code=403,
                     title="Action refusée",
                     text="Le formulaire a expiré. Rechargez la page et réessayez.")
    result = imports.decode_rows(read_blob(IMPORT_PURPOSE, user.tenant_id, blob))
    if result is None:
        return _page("message.html", user, cookie, "import", status_code=400,
                     title="Revue expirée",
                     text="Cette revue n'est plus valable (expirée ou modifiée). "
                          "Renvoyez vos fichiers pour la refaire.")
    with tenant_scope(user.tenant_id):
        summary = import_parsed(result)
    log.info("import confirmé tenant=%s créées=%d mises_à_jour=%d user=%s",
             user.tenant_id, summary.created, summary.updated, user.email)
    return _redirect(f"/app?created={summary.created}&updated={summary.updated}")
