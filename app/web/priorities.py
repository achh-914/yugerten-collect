"""Qui relancer aujourd'hui, et statut lisible d'une facture. Fonctions pures.

Règles (volontairement simples et explicables à un comptable):
- on ne relance que ce qui est échu et non soldé;
- on exclut ce qui est en pause (litige, opposition au contact...) ou couvert par une
  promesse CONFIRMÉE dont la date n'est pas dépassée;
- classement: tranche d'ancienneté la plus vieille d'abord, puis montant dû;
- un client est regroupé par devise (jamais d'addition entre devises)."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.invoices.aging import BUCKETS, bucket_for, days_overdue

BUCKET_LABELS = {
    "not_due": "Non échues", "0-30": "1 à 30 j", "31-60": "31 à 60 j",
    "61-90": "61 à 90 j", "90+": "Plus de 90 j",
}


@dataclass(frozen=True)
class Chase:
    customer_id: object
    customer_name: str
    currency: str
    count: int
    total: Decimal
    oldest_days: int
    bucket: str
    numbers: tuple[str, ...]
    promise_to_confirm: bool


def _covered_by_promise(row, today: date) -> bool:
    return (row.promise_status == "confirmed" and row.promise_date is not None
            and row.promise_date >= today)


def chase_list(rows, today: date) -> list[Chase]:
    groups: dict[tuple, list] = {}
    for r in rows:
        if r.open_balance <= 0 or days_overdue(r.due_date, today) <= 0:
            continue
        if r.on_hold or _covered_by_promise(r, today):
            continue
        groups.setdefault((r.customer_id, r.currency), []).append(r)

    out = []
    for (cid, cur), items in groups.items():
        oldest_due = min(i.due_date for i in items)
        oldest = days_overdue(oldest_due, today)
        out.append(Chase(
            customer_id=cid, customer_name=items[0].customer_name, currency=cur,
            count=len(items), total=sum((i.open_balance for i in items), Decimal("0.00")),
            oldest_days=oldest, bucket=bucket_for(oldest_due, today),
            numbers=tuple(sorted(i.invoice_number for i in items)),
            promise_to_confirm=any(i.promise_status == "declared" for i in items),
        ))
    out.sort(key=lambda c: (-BUCKETS.index(c.bucket), -c.total, c.customer_name.lower()))
    return out


def invoice_status(row, today: date) -> tuple[str, str]:
    """(libellé, classe CSS) d'une facture."""
    if row.open_balance <= 0:
        return "Soldée", "ok"
    if row.on_hold:
        return "En pause", "hold"
    if _covered_by_promise(row, today):
        return f"Promesse du {row.promise_date.strftime('%d/%m/%Y')}", "promise"
    d = days_overdue(row.due_date, today)
    extra = " · promesse à confirmer" if row.promise_status == "declared" else ""
    if d > 0:
        return f"En retard de {d} j{extra}", "late"
    if d == 0:
        return f"Échoit aujourd'hui{extra}", "warn"
    return f"Échoit dans {-d} j{extra}", "neutral"
