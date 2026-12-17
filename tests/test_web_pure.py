"""Logique de l'interface qui n'a pas besoin de navigateur."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS
from pathlib import Path
from uuid import uuid4

import pytest

from app.core.config import settings
from app.web import imports
from app.web.priorities import chase_list, invoice_status
from app.web.render import fr_date, money, render
from app.web.security import csrf_ok, csrf_token, read_blob, sign_blob

PDFS = Path(__file__).parent / "fixtures" / "pdf"
TODAY = date(2026, 12, 20)


@pytest.fixture(autouse=True)
def _key(monkeypatch):
    monkeypatch.setattr(settings, "secret_key", "k" * 48)


def row(num="F1", cust="c1", name="Client 1", cur="MAD", bal="1000", due=date(2026, 12, 1),
        hold=False, ps=None, pd=None):
    return NS(invoice_number=num, customer_id=cust, customer_name=name, currency=cur,
              open_balance=Decimal(bal), due_date=due, on_hold=hold, promise_status=ps,
              promise_date=pd, gross_amount=Decimal(bal), issue_date=date(2026, 11, 1))


# ---------- sécurité ----------

def test_csrf_depends_on_the_session_cookie():
    t = csrf_token("cookie-a")
    assert csrf_ok("cookie-a", t)
    assert not csrf_ok("cookie-b", t)
    assert not csrf_ok("cookie-a", None) and not csrf_ok("cookie-a", "")


def test_blob_roundtrip_and_every_binding():
    tenant, other = uuid4(), uuid4()
    b = sign_blob("import-review", tenant, [["F1"]], now=1000)
    assert read_blob("import-review", tenant, b, now=1001) == [["F1"]]
    assert read_blob("import-review", other, b, now=1001) is None      # autre tenant
    assert read_blob("autre-usage", tenant, b, now=1001) is None       # autre usage
    assert read_blob("import-review", tenant, b, now=1000 + 3601) is None  # expiré
    assert read_blob("import-review", tenant, b[:-2] + "xx", now=1001) is None  # modifié
    assert read_blob("import-review", tenant, None) is None
    assert read_blob("import-review", tenant, "n'importe quoi") is None


# ---------- qui relancer ----------

def test_only_overdue_open_invoices_are_chased():
    rows = [row("a", due=date(2026, 12, 25)), row("b", bal="0"), row("c")]
    assert [n for c in chase_list(rows, TODAY) for n in c.numbers] == ["c"]


def test_held_and_confirmed_promise_are_excluded_but_declared_is_not():
    rows = [
        row("held", hold=True),
        row("kept-promise", ps="confirmed", pd=date(2026, 12, 22)),
        row("broken-promise", ps="confirmed", pd=date(2026, 12, 10)),   # date dépassée
        row("declared", ps="declared"),
    ]
    got = {n for c in chase_list(rows, TODAY) for n in c.numbers}
    assert got == {"broken-promise", "declared"}
    assert chase_list(rows, TODAY)[0].promise_to_confirm


def test_grouping_per_customer_and_currency_never_mixes_currencies():
    rows = [row("a", bal="100"), row("b", bal="50"), row("c", cur="EUR", bal="70")]
    cs = chase_list(rows, TODAY)
    assert len(cs) == 2
    mad = next(c for c in cs if c.currency == "MAD")
    assert mad.count == 2 and mad.total == Decimal("150.00")


def test_oldest_bucket_first_then_amount():
    rows = [
        row("recent-big", cust="x", name="X", bal="90000", due=date(2026, 12, 15)),
        row("old-small", cust="y", name="Y", bal="10", due=date(2026, 8, 1)),
        row("recent-small", cust="z", name="Z", bal="5", due=date(2026, 12, 15)),
    ]
    assert [c.customer_name for c in chase_list(rows, TODAY)] == ["Y", "X", "Z"]


def test_invoice_status_labels():
    assert invoice_status(row(bal="0"), TODAY) == ("Soldée", "ok")
    assert invoice_status(row(hold=True), TODAY)[1] == "hold"
    assert invoice_status(row(ps="confirmed", pd=date(2026, 12, 22)), TODAY)[0] == "Promesse du 22/12/2026"
    assert invoice_status(row(due=date(2026, 12, 10)), TODAY) == ("En retard de 10 j", "late")
    assert invoice_status(row(due=TODAY), TODAY)[1] == "warn"
    assert invoice_status(row(due=date(2026, 12, 25)), TODAY) == ("Échoit dans 5 j", "neutral")


# ---------- formats ----------

def test_money_and_date_format():
    assert money(Decimal("12500.5")) == "12 500,50"
    assert money(None) == "" and fr_date(date(2026, 1, 5)) == "05/01/2026"


# ---------- analyse des fichiers envoyés ----------

def _pdf(n):
    return (f"INV-00{n}.pdf", (PDFS / f"INV-00{n}.pdf").read_bytes())


def test_pdf_upload_separates_clean_from_flagged():
    a = imports.analyse_uploads([_pdf(1), _pdf(2), _pdf(4)])
    assert [r.row.invoice_number for r in a.rows] == ["INV-001"]
    assert a.rows[0].source == "INV-001.pdf"
    assert {f.number: [c for c, _ in f.issues] for f in a.flagged} == {
        "INV-002": ["tva_incoherente"], "INV-004": ["echeance_avant_emission"]}


def test_bad_uploads_are_refused_with_a_reason():
    a = imports.analyse_uploads([
        ("vide.pdf", b""), ("faux.pdf", b"ceci n'est pas un pdf"),
        ("note.txt", b"hello"), ("gros.pdf", b"%PDF-" + b"x" * imports.MAX_BYTES)])
    assert {n for n, _ in a.refused} == {"vide.pdf", "faux.pdf", "note.txt", "gros.pdf"}
    assert not a.rows and not a.flagged


def test_path_in_filename_is_stripped():
    a = imports.analyse_uploads([("../../etc/INV-001.pdf", (PDFS / "INV-001.pdf").read_bytes())])
    assert a.rows[0].source == "INV-001.pdf"


def test_csv_upload_and_errors():
    csv = ("invoice_number,customer_name,currency,gross_amount,open_balance,issue_date,due_date\n"
           "F-1,Alpha,MAD,\"1 200,00\",1200.00,2026-11-01,2026-12-01\n"
           "F-2,Beta,MAD,12.500,12.500,2026-11-01,2026-12-01\n")
    a = imports.analyse_uploads([("x.csv", csv.encode())])
    assert [r.row.invoice_number for r in a.rows] == ["F-1"]
    assert a.csv_errors and "ambigu" in a.csv_errors[0][2]


def test_same_number_in_two_files_keeps_one_and_flags_the_other():
    csv = ("invoice_number,customer_name,currency,gross_amount,open_balance,issue_date,due_date\n"
           "INV-001,Orion,MAD,4000.00,4000.00,2026-12-01,2026-12-31\n")
    a = imports.analyse_uploads([_pdf(1), ("b.csv", csv.encode())])
    assert len(a.rows) == 1 and a.rows[0].row.invoice_number == "INV-001"
    assert len(a.flagged) == 1 and a.flagged[0].issues[0][0] == "numero_en_double_lot"
    assert {a.rows[0].source, a.flagged[0].source} == {"INV-001.pdf", "b.csv"}


def test_encode_decode_roundtrip_and_garbage():
    a = imports.analyse_uploads([_pdf(1)])
    back = imports.decode_rows(imports.encode_rows(a.rows))
    assert back.rows[0].invoice_number == "INV-001" and back.rows[0].open_balance == Decimal("4000.00")
    for bad in (None, [], "x", [["a"]], [["a", "b", "not-a-date", "2026-01-01", "MAD", "1", "1"]],
                [["a", "b", "2026-01-01", "2026-01-01", "MAD", "abc", "1"]]):
        assert imports.decode_rows(bad) is None


# ---------- gabarits ----------

def test_templates_escape_untrusted_text_and_set_strict_csp():
    a = imports.analyse_uploads([])
    r = render("review.html", user=NS(email="a@b.c"), csrf="t", active="import", analysis=a,
               ok_rows=[(imports.SourcedRow("<img src=x onerror=alert(1)>.pdf", NS(
                   invoice_number="<script>x</script>", customer_name="<b>Evil</b>",
                   due_date=date(2026, 12, 1), gross_amount=Decimal("1"),
                   open_balance=Decimal("1"), currency="MAD")), None)],
               blob="b", new_count=1, update_count=0)
    html = r.body.decode()
    assert "<script>" not in html and "<img src=x" not in html and "<b>Evil</b>" not in html
    assert "&lt;script&gt;" in html
    csp = r.headers["content-security-policy"]
    assert "script-src" not in csp and "default-src 'none'" in csp and "unsafe-inline" not in csp
    assert "<script" not in html.replace("&lt;script", "")
