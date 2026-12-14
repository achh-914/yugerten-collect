from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.agent.schemas import Decision, Extraction, Intent, PolicyResult


@dataclass(frozen=True)
class Mandate:
    min_confidence: float = 0.85
    max_days_ahead: int = 30
    min_partial_ratio: Decimal = Decimal("0.30")
    allow_discount: bool = False
    version: str = "v1"  # tracée dans chaque ligne d'audit


def evaluate(
    ex: Extraction, open_balance: Decimal, today: date, mandate: Mandate
) -> PolicyResult:
    # Règles d'arrêt: prioritaires, jamais contournables
    if ex.intent == Intent.STOP_CONTACT:
        return PolicyResult(Decision.BLOCK_CHANNEL, ("demande d'arrêt du contact",))
    if ex.intent == Intent.DISPUTE:
        return PolicyResult(Decision.ESCALATE, ("contestation: relances suspendues",))
    if ex.intent == Intent.UNKNOWN:
        return PolicyResult(Decision.ESCALATE, ("intention non reconnue",))

    reasons: list[str] = []
    if ex.confidence < mandate.min_confidence:
        reasons.append(f"confiance faible ({ex.confidence:.2f})")

    if ex.intent == Intent.PAYMENT_CLAIM:
        reasons.append("paiement déclaré: preuve à vérifier")
        return PolicyResult(Decision.APPROVAL, tuple(reasons))

    if ex.intent == Intent.PROMISE:
        if ex.promised_date is None:
            reasons.append("date de promesse absente ou ambiguë")
        else:
            if ex.promised_date < today:
                reasons.append("date de promesse dans le passé")
            elif (ex.promised_date - today).days > mandate.max_days_ahead:
                reasons.append(f"échéance > {mandate.max_days_ahead} jours")
        if ex.amount is None:
            reasons.append("montant absent")
        else:
            if ex.amount <= 0:
                reasons.append("montant invalide")
            elif ex.amount > open_balance:
                reasons.append("montant supérieur au solde")
            elif ex.amount < open_balance * mandate.min_partial_ratio:
                reasons.append("paiement partiel sous le minimum")

    if ex.intent == Intent.QUESTION and not reasons:
        return PolicyResult(Decision.AUTO, ("question simple",))

    if reasons:
        return PolicyResult(Decision.APPROVAL, tuple(reasons))
    return PolicyResult(Decision.AUTO, ("dans le mandat",))
