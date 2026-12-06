from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum


class Intent(str, Enum):
    PROMISE = "promise"
    PAYMENT_CLAIM = "payment_claim"
    DISPUTE = "dispute"
    QUESTION = "question"
    STOP_CONTACT = "stop_contact"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Extraction:
    """Sortie structurée du LLM. Le LLM comprend; il ne décide jamais."""
    intent: Intent
    language: str            # fr | ar | darija | en
    confidence: float        # 0..1
    amount: Decimal | None = None
    promised_date: date | None = None
    source_text: str = ""


class Decision(str, Enum):
    AUTO = "auto"            # réponse automatique autorisée
    APPROVAL = "approval"    # validation humaine requise
    ESCALATE = "escalate"    # transfert humain, aucune réponse auto
    BLOCK_CHANNEL = "block"  # arrêt du contact


@dataclass(frozen=True)
class PolicyResult:
    decision: Decision
    reasons: tuple[str, ...]
