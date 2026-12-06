from datetime import date
from decimal import Decimal

from app.agent.llm import FakeLLM
from app.agent.policy import Mandate, evaluate
from app.agent.schemas import Decision, Extraction, Intent

TODAY = date(2026, 12, 5)
M = Mandate()
BAL = Decimal("10000.00")


def promise(amount="10000", d=date(2026, 12, 12), conf=0.95):
    return Extraction(Intent.PROMISE, "fr", conf,
                      Decimal(amount) if amount else None, d, "x")


def test_clear_promise_in_mandate_is_auto():
    assert evaluate(promise(), BAL, TODAY, M).decision == Decision.AUTO


def test_missing_date_needs_approval():
    r = evaluate(promise(d=None), BAL, TODAY, M)
    assert r.decision == Decision.APPROVAL


def test_date_too_far_needs_approval():
    r = evaluate(promise(d=date(2027, 3, 1)), BAL, TODAY, M)
    assert r.decision == Decision.APPROVAL


def test_amount_above_balance_needs_approval():
    assert evaluate(promise("12000"), BAL, TODAY, M).decision == Decision.APPROVAL


def test_partial_below_minimum_needs_approval():
    assert evaluate(promise("1000"), BAL, TODAY, M).decision == Decision.APPROVAL


def test_low_confidence_needs_approval():
    assert evaluate(promise(conf=0.5), BAL, TODAY, M).decision == Decision.APPROVAL


def test_dispute_escalates_even_with_high_confidence():
    ex = Extraction(Intent.DISPUTE, "fr", 0.99)
    assert evaluate(ex, BAL, TODAY, M).decision == Decision.ESCALATE


def test_stop_contact_blocks_channel():
    ex = Extraction(Intent.STOP_CONTACT, "fr", 0.5)
    assert evaluate(ex, BAL, TODAY, M).decision == Decision.BLOCK_CHANNEL


def test_payment_claim_never_auto():
    ex = Extraction(Intent.PAYMENT_CLAIM, "fr", 0.99)
    assert evaluate(ex, BAL, TODAY, M).decision == Decision.APPROVAL


def test_fake_llm_stop_and_dispute():
    llm = FakeLLM()
    assert llm.extract("Arrêtez de m'écrire", TODAY).intent == Intent.STOP_CONTACT
    assert llm.extract("Je conteste cette facture", TODAY).intent == Intent.DISPUTE
