from datetime import date
from typing import Protocol

from app.agent.schemas import Extraction, Intent


class LLM(Protocol):
    def extract(self, message: str, today: date) -> Extraction: ...


class FakeLLM:
    """Extraction par mots-clés, pour les tests. Aucun appel réseau."""

    def __init__(self, scripted: dict[str, Extraction] | None = None):
        self.scripted = scripted or {}

    def extract(self, message: str, today: date) -> Extraction:
        if message in self.scripted:
            return self.scripted[message]
        m = message.lower()
        if any(k in m for k in ("stop", "arrêtez", "ne me contactez")):
            return Extraction(Intent.STOP_CONTACT, "fr", 0.99, source_text=message)
        if any(k in m for k in ("conteste", "erreur", "dispute")):
            return Extraction(Intent.DISPUTE, "fr", 0.9, source_text=message)
        return Extraction(Intent.UNKNOWN, "fr", 0.3, source_text=message)
