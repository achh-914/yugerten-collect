from datetime import date

ALLOWED = {
    "declared": {"confirmed", "cancelled"},
    "confirmed": {"kept", "broken", "cancelled"},
    "kept": set(),
    "broken": set(),
    "cancelled": set(),
}


class InvalidTransition(Exception):
    pass


def can_transition(current: str, new: str) -> bool:
    return new in ALLOWED.get(current, set())


def ensure_transition(current: str, new: str) -> None:
    if not can_transition(current, new):
        raise InvalidTransition(f"{current} -> {new} interdit")


def is_overdue(status: str, promised_date: date | None, today: date) -> bool:
    """Une promesse confirmée dont la date est dépassée doit passer en 'broken'
    (sauf si un paiement confirmé l'a déjà marquée 'kept')."""
    return status == "confirmed" and promised_date is not None and today > promised_date
