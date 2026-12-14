from datetime import date
from decimal import Decimal

import pytest

from app.invoices.csv_parser import normalize_name, parse_amount, parse_csv, parse_date

HEADER = "invoice_number,customer_name,issue_date,due_date,currency,gross_amount,open_balance\n"


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("1500.50", "1500.50"),
        ("1 500,50", "1500.50"),
        ("1,500.50", "1500.50"),
        ("1.500,50", "1500.50"),
        ("6500", "6500.00"),
        ("0", "0.00"),
        ("1,234,567", "1234567.00"),
        ("1.234.567", "1234567.00"),
        ("12,5", "12.50"),
        ("12.50", "12.50"),
        ("1\u202f500,50", "1500.50"),
    ],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["", "abc", "NaN", "Infinity", "12,", "1,23,456", "12.505", "12,5049"])
def test_parse_amount_invalid(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_parse_date_formats():
    assert parse_date("2026-11-28") == date(2026, 11, 28)
    assert parse_date("28/11/2026") == date(2026, 11, 28)
    with pytest.raises(ValueError):
        parse_date("31/02/2026")


def test_valid_row():
    r = parse_csv(HEADER + "F-1,Client A,2026-10-01,28/11/2026,mad,\"6 500,00\",6500\n")
    assert r.errors == []
    row = r.rows[0]
    assert row.currency == "MAD"
    assert row.gross_amount == Decimal("6500.00")
    assert row.due_date == date(2026, 11, 28)


def test_bad_rows_rejected_good_rows_kept():
    content = (
        HEADER
        + "F-1,Client A,2026-10-01,2026-11-01,MAD,100,100\n"
        + "F-2,Client B,2026-10-01,2026-09-01,MAD,100,100\n"   # due < issue
        + "F-3,Client C,2026-10-01,2026-11-01,MAD,100,200\n"   # balance > gross
        + "F-1,Client A,2026-10-01,2026-11-01,MAD,100,100\n"   # doublon
        + "F-5,Client E,2026-10-01,2026-11-01,DH,100,100\n"    # devise invalide
    )
    r = parse_csv(content)
    assert [x.invoice_number for x in r.rows] == ["F-1"]
    assert [e.line for e in r.errors] == [3, 4, 5, 6]


def test_missing_columns():
    r = parse_csv("invoice_number,customer_name\nF-1,A\n")
    assert r.rows == []
    assert "colonnes manquantes" in r.errors[0].reason


def test_semicolon_delimiter():
    r = parse_csv(
        "invoice_number;customer_name;issue_date;due_date;currency;gross_amount;open_balance\n"
        "F-1;Client A;2026-10-01;2026-11-01;MAD;100,50;100,50\n"
    )
    assert r.errors == []
    assert r.rows[0].gross_amount == Decimal("100.50")


def test_normalize_name():
    assert normalize_name("  Société   ALPHA ") == "société alpha"


@pytest.mark.parametrize("raw", ["12,500", "12.500", "1,500", "999.999"])
def test_ambiguous_thousand_or_decimal_is_rejected(raw):
    # avant: "12,500" était lu 12.50 (erreur silencieuse x1000)
    with pytest.raises(ValueError, match="ambigu"):
        parse_amount(raw)


def test_ambiguous_amount_rejects_the_row_with_its_line_number():
    r = parse_csv(HEADER + "F-1,Client A,2026-10-01,2026-11-28,MAD,\"12,500\",\"12,500\"\n")
    assert r.rows == []
    assert r.errors[0].line == 2 and "ambigu" in r.errors[0].reason
