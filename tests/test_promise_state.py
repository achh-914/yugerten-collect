from datetime import date

import pytest

from app.promises.state import InvalidTransition, can_transition, ensure_transition, is_overdue


@pytest.mark.parametrize(
    "a,b,ok",
    [
        ("declared", "confirmed", True),
        ("declared", "kept", False),     # jamais "tenue" sans confirmation
        ("declared", "broken", False),
        ("confirmed", "kept", True),
        ("confirmed", "broken", True),
        ("kept", "broken", False),       # état final
        ("broken", "confirmed", False),  # état final
        ("cancelled", "confirmed", False),
    ],
)
def test_transitions(a, b, ok):
    assert can_transition(a, b) is ok


def test_ensure_raises():
    with pytest.raises(InvalidTransition):
        ensure_transition("declared", "kept")


def test_overdue():
    today = date(2026, 12, 5)
    assert is_overdue("confirmed", date(2026, 12, 4), today)
    assert not is_overdue("confirmed", date(2026, 12, 5), today)  # le jour même: pas encore rompue
    assert not is_overdue("declared", date(2026, 12, 1), today)   # non confirmée: pas de "rupture"
    assert not is_overdue("kept", date(2026, 12, 1), today)
