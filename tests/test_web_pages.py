"""Pages web de bout en bout (base réelle, RLS réelle)."""
import re
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api import auth_routes
from app.api.main import app
from app.auth.password import hash_password
from app.core.config import settings

PASSWORD = "correct-horse-battery"
PDFS = Path(__file__).parent / "fixtures" / "pdf"


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "k" * 48)
    monkeypatch.setattr(settings, "cookie_secure", False)  # TestClient = http
    auth_routes._FAILS.clear()


def make_user(admin_engine, tenant_id, email):
    with admin_engine.begin() as c:
        c.execute(
            text("""INSERT INTO users (id, tenant_id, email, password_hash, role, active)
                    VALUES (:i, :t, :e, :h, 'admin', true)"""),
            {"i": uuid.uuid4(), "t": tenant_id, "e": email, "h": hash_password(PASSWORD)})


def client():
    return TestClient(app, follow_redirects=False)


def login(c, email):
    return c.post("/app/login", data={"email": email, "password": PASSWORD})


def logged_in(admin_engine, tenant, email="ana@exemple.ma"):
    make_user(admin_engine, tenant["tenant_id"], email)
    c = client()
    assert login(c, email).status_code == 303
    return c


def csrf_of(c, path="/app/import"):
    return re.search(r'name="csrf" value="([^"]+)"', c.get(path).text).group(1)


def pdf(n):
    return ("files", (f"INV-00{n}.pdf", (PDFS / f"INV-00{n}.pdf").read_bytes(), "application/pdf"))


def count_invoices(admin_engine, number):
    with admin_engine.connect() as c:
        return c.execute(text("SELECT count(*) FROM invoices WHERE invoice_number = :n"),
                         {"n": number}).scalar_one()


def test_anonymous_visitors_are_sent_to_login():
    c = client()
    for path in ("/app", "/app/invoices", "/app/import"):
        r = c.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/app/login"
    assert c.post("/app/import/confirm", data={"csrf": "x", "blob": "y"}).status_code == 303


def test_login_page_and_bad_credentials(admin_engine, tenant_a):
    make_user(admin_engine, tenant_a["tenant_id"], "ana@exemple.ma")
    c = client()
    assert c.get("/app/login").status_code == 200
    bad = c.post("/app/login", data={"email": "ana@exemple.ma", "password": "mauvais-mot-de-passe"})
    unknown = c.post("/app/login", data={"email": "x@exemple.ma", "password": "mauvais-mot-de-passe"})
    assert bad.status_code == unknown.status_code == 401
    assert "incorrect" in bad.text and "incorrect" in unknown.text


def test_pages_carry_a_strict_csp_and_no_script(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    r = c.get("/app")
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "script-src" not in csp and "unsafe-inline" not in csp
    assert "<script" not in r.text


def test_each_tenant_sees_only_its_own_data(admin_engine, tenant_a, tenant_b):
    ca = logged_in(admin_engine, tenant_a, "a@exemple.ma")
    cb = logged_in(admin_engine, tenant_b, "b@exemple.ma")
    page_a, page_b = ca.get("/app").text, cb.get("/app").text
    assert "Client A" in page_a and "Client B" not in page_a
    assert "Client B" in page_b and "Client A" not in page_b
    inv_a = ca.get("/app/invoices?f=toutes").text
    assert "F-A-001" in inv_a and "F-B-001" not in inv_a


def test_invoice_on_hold_is_not_in_the_chase_list(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    assert "Client A" in c.get("/app").text
    with admin_engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO invoice_holds (id, tenant_id, invoice_id, kind, event, reason, actor)
                    VALUES (gen_random_uuid(), :t, :i, 'dispute', 'placed', 'litige', 'test')"""),
            {"t": tenant_a["tenant_id"], "i": tenant_a["invoice_id"]})
    page = c.get("/app").text
    assert "Rien à relancer" in page
    assert "En pause" in c.get("/app/invoices?f=toutes").text


def test_logout_needs_csrf_then_ends_the_session(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    assert c.post("/app/logout", data={"csrf": "faux"}).status_code == 403
    assert c.get("/app").status_code == 200          # toujours connecté
    r = c.post("/app/logout", data={"csrf": csrf_of(c, "/app")})
    assert r.status_code == 303
    assert c.get("/app").status_code == 303


def test_import_requires_csrf(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    r = c.post("/app/import", data={"csrf": "faux"}, files=[pdf(1)])
    assert r.status_code == 403
    assert count_invoices(admin_engine, "INV-001") == 0


def test_review_saves_nothing_then_confirm_saves_only_clean_invoices(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    r = c.post("/app/import", data={"csrf": csrf_of(c)}, files=[pdf(1), pdf(2), pdf(4)])
    assert r.status_code == 200
    assert "INV-001" in r.text and "tva_incoherente" in r.text and "echeance_avant_emission" in r.text
    assert count_invoices(admin_engine, "INV-001") == 0          # revue = aucune écriture

    blob = re.search(r'name="blob" value="([^"]+)"', r.text).group(1)
    ok = c.post("/app/import/confirm", data={"csrf": csrf_of(c), "blob": blob})
    assert ok.status_code == 303 and ok.headers["location"] == "/app?created=1&updated=0"
    assert count_invoices(admin_engine, "INV-001") == 1
    assert count_invoices(admin_engine, "INV-002") == 0           # signalées: jamais enregistrées
    assert count_invoices(admin_engine, "INV-004") == 0
    assert "Import terminé" in c.get(ok.headers["location"]).text

    # même facture renvoyée: la revue annonce une mise à jour, pas un doublon
    again = c.post("/app/import", data={"csrf": csrf_of(c)}, files=[pdf(1)])
    assert "mise à jour" in again.text
    assert count_invoices(admin_engine, "INV-001") == 1


def test_confirm_refuses_a_tampered_or_foreign_review(admin_engine, tenant_a, tenant_b):
    ca = logged_in(admin_engine, tenant_a, "a@exemple.ma")
    cb = logged_in(admin_engine, tenant_b, "b@exemple.ma")
    r = ca.post("/app/import", data={"csrf": csrf_of(ca)}, files=[pdf(1)])
    blob = re.search(r'name="blob" value="([^"]+)"', r.text).group(1)

    assert ca.post("/app/import/confirm",
                   data={"csrf": csrf_of(ca), "blob": blob[:-3] + "AAA"}).status_code == 400
    # la revue du tenant A rejouée depuis le compte du tenant B: refusée
    assert cb.post("/app/import/confirm",
                   data={"csrf": csrf_of(cb), "blob": blob}).status_code == 400
    assert count_invoices(admin_engine, "INV-001") == 0


def test_bad_uploads_do_not_crash_the_page(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    r = c.post("/app/import", data={"csrf": csrf_of(c)},
               files=[("files", ("faux.pdf", b"pas un pdf", "application/pdf")),
                      ("files", ("note.txt", b"salut", "text/plain"))])
    assert r.status_code == 200 and "Fichiers refusés" in r.text
    assert "Confirmer" not in r.text


def test_empty_submission_is_a_clean_error(admin_engine, tenant_a):
    c = logged_in(admin_engine, tenant_a)
    r = c.post("/app/import", data={"csrf": csrf_of(c)})
    assert r.status_code in (400, 422)
