from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

BUCKETS = ["not_due", "0-30", "31-60", "61-90", "90+"]


def days_overdue(due_date: date, as_of: date) -> int:
    """Nombre de jours de retard (négatif ou 0 si non échue)."""
    return (as_of - due_date).days


def bucket_for(due_date: date, as_of: date) -> str:
    d = days_overdue(due_date, as_of)
    if d <= 0:
        return "not_due"
    if d <= 30:
        return "0-30"
    if d <= 60:
        return "31-60"
    if d <= 90:
        return "61-90"
    return "90+"


@dataclass
class AgingReport:
    as_of: date
    # montants par devise puis par tranche (jamais de somme entre devises)
    totals: dict[str, dict[str, Decimal]] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=lambda: {b: 0 for b in BUCKETS})


def build_aging(invoices, as_of: date) -> AgingReport:
    """invoices: itérable d'objets/rows avec due_date, open_balance, currency."""
    report = AgingReport(as_of=as_of)
    for inv in invoices:
        if inv.open_balance <= 0:
            continue
        b = bucket_for(inv.due_date, as_of)
        per_currency = report.totals.setdefault(
            inv.currency, {k: Decimal("0.00") for k in BUCKETS}
        )
        per_currency[b] += inv.open_balance
        report.counts[b] += 1
    return report
