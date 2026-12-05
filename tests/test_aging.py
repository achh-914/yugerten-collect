from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.invoices.aging import bucket_for, build_aging

TODAY = date(2026, 12, 5)


@pytest.mark.parametrize(
    "due,expected",
    [
        (date(2026, 12, 6), "not_due"),   # demain
        (date(2026, 12, 5), "not_due"),   # échue aujourd'hui = pas encore en retard
        (date(2026, 12, 4), "0-30"),      # 1 jour
        (date(2026, 11, 5), "0-30"),      # 30 jours
        (date(2026, 11, 4), "31-60"),     # 31 jours
        (date(2026, 10, 6), "31-60"),     # 60 jours
        (date(2026, 10, 5), "61-90"),     # 61 jours
        (date(2026, 9, 6), "61-90"),      # 90 jours
        (date(2026, 9, 5), "90+"),        # 91 jours
    ],
)
def test_bucket_boundaries(due, expected):
    assert bucket_for(due, TODAY) == expected


def inv(due, amount, cur="MAD"):
    return SimpleNamespace(due_date=due, open_balance=Decimal(amount), currency=cur)


def test_report_sums_by_currency_and_bucket():
    invoices = [
        inv(date(2026, 11, 20), "1000.00"),
        inv(date(2026, 11, 25), "500.50"),
        inv(date(2026, 8, 1), "2000.00"),
        inv(date(2026, 11, 20), "300.00", "EUR"),
    ]
    r = build_aging(invoices, TODAY)
    assert r.totals["MAD"]["0-30"] == Decimal("1500.50")
    assert r.totals["MAD"]["90+"] == Decimal("2000.00")
    assert r.totals["EUR"]["0-30"] == Decimal("300.00")
    assert r.counts["0-30"] == 3


def test_paid_invoices_are_ignored():
    r = build_aging([inv(date(2026, 1, 1), "0.00")], TODAY)
    assert r.totals == {}
