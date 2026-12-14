from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.invoices.pdf_import import analyse, collect_pdfs, to_parse_result, write_review_csv
from app.invoices.pdf_parser import ExtractedInvoice, extract_invoice, parse_invoice_text
from app.invoices.validation import validate_invoice

FIX = Path(__file__).parent / "fixtures" / "pdf"


@pytest.fixture(scope="module")
def batch():
    return analyse(collect_pdfs(FIX))


def codes(batch, name):
    return [i.code for i in batch.issues.get(name, [])]


def test_healthy_invoice_is_read_exactly():
    inv = extract_invoice(FIX / "INV-001.pdf")
    assert inv.number == "INV-001"
    assert inv.client_name == "ORION BUREAUTIQUE SARL"
    assert inv.client_ice == "001122334455667" and inv.client_if == "11223344"
    assert inv.issue_date == date(2026, 12, 1) and inv.due_date == date(2026, 12, 31)
    assert (inv.total_ht, inv.vat, inv.ttc) == (Decimal("5000.00"), Decimal("1000.00"), Decimal("6000.00"))
    assert (inv.paid, inv.balance) == (Decimal("2000.00"), Decimal("4000.00"))
    assert inv.currencies == {"MAD"} and len(inv.items) == 2
    assert validate_invoice(inv) == []


def test_only_the_healthy_invoice_is_clean(batch):
    assert [i.number for i in batch.clean] == ["INV-001"]
    assert len(batch.flagged) == 7


@pytest.mark.parametrize("name,code", [
    ("INV-002.pdf", "tva_incoherente"),
    ("INV-003.pdf", "doublon_possible"),
    ("INV-004.pdf", "echeance_avant_emission"),
    ("INV-005.pdf", "solde_incoherent"),
    ("INV-006.pdf", "devises_melangees"),
    ("INV-007.pdf", "if_vendeur_manquant"),
    ("INV-008.pdf", "ice_nom_different"),
])
def test_each_anomaly_is_detected(batch, name, code):
    assert code in codes(batch, name)


def test_duplicate_flags_only_the_later_invoice(batch):
    assert "doublon_possible" not in codes(batch, "INV-001.pdf")


def test_flagged_invoices_never_reach_the_import(batch):
    rows = to_parse_result(batch.clean).rows
    assert [r.invoice_number for r in rows] == ["INV-001"]
    assert rows[0].gross_amount == Decimal("6000.00")
    assert rows[0].open_balance == Decimal("4000.00")
    assert rows[0].currency == "MAD"


def test_review_csv_lists_every_problem(batch, tmp_path):
    out = tmp_path / "revue.csv"
    n = write_review_csv(batch, out)
    text = out.read_text(encoding="utf-8-sig")
    assert n >= 7 and "INV-002.pdf" in text and "INV-001.pdf" not in text


def test_scanned_pdf_is_reported_not_guessed(tmp_path):
    pytest.importorskip("pypdf")
    from pypdf import PdfWriter
    p = tmp_path / "scan.pdf"
    w = PdfWriter()
    w.add_blank_page(595, 842)  # page sans texte = équivalent d'un scan
    with open(p, "wb") as f:
        w.write(f)
    b = analyse([p])
    assert codes(b, "scan.pdf") == ["pdf_sans_texte"]
    assert b.clean == []


def test_corrupted_file_does_not_crash(tmp_path):
    p = tmp_path / "casse.pdf"
    p.write_bytes(b"pas un pdf")
    b = analyse([p])
    assert codes(b, "casse.pdf")[0] == "lecture_impossible"


def test_missing_field_is_never_invented():
    inv = parse_invoice_text("FACTURE\nN° INV-9\n", "x.pdf")
    assert inv.total_ht is None and inv.ttc is None and inv.items == []


def test_narrow_nbsp_amounts_are_read():
    txt = ("N° INV-9\nTotal HT 1 000,00 MAD\nTVA (20 %) 200,00 MAD\n"
           "Total TTC 1 200,00 MAD\nMontant payé 0,00 MAD\nSolde restant dû 1 200,00 MAD\n")
    inv = parse_invoice_text(txt, "x.pdf")
    assert inv.total_ht == Decimal("1000.00") and inv.ttc == Decimal("1200.00")
