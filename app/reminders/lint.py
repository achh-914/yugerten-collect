"""Contrôles DÉTERMINISTES d'un brouillon avant approbation.

Ce n'est pas le Risk & QA Agent du blueprint (qui viendra plus tard): c'est un
filet minimal, sans IA, qui bloque les cas évidents. Une liste de mots ne
remplace pas la relecture de la personne qui approuve.
"""
import re

SMS_MAX = 480
BODY_MAX = 4000
SUBJECT_MAX = 200

# Menaces / démarches juridiques: niveau C du blueprint (interdit à l'agent).
# Mots latins avec frontières de mots; mots arabes en sous-chaîne.
_LATIN = re.compile(
    r"\b(huissier|tribunal|avocat|poursuites?|action en justice|proc[ée]dure judiciaire|"
    r"mise en demeure|saisir la justice|contentieux|"
    r"lawyer|attorney|legal action|lawsuit|sue you|bailiff|court|solicitor)\b",
    re.IGNORECASE,
)
_ARABIC = ("محكمة", "المحكمة", "محامي", "المحامي", "مفوض قضائي", "دعوى", "قضائية", "قضائي")


def lint(subject: str | None, body: str | None, channel: str, invoice_number: str) -> list[str]:
    issues: list[str] = []
    subject = (subject or "").strip()
    body = (body or "").strip()

    if not body:
        issues.append("empty_body")
    if channel == "email" and not subject:
        issues.append("missing_subject")

    limit = SMS_MAX if channel == "sms" else BODY_MAX
    if len(body) > limit or len(subject) > SUBJECT_MAX:
        issues.append("too_long")

    if body and invoice_number.lower() not in f"{subject} {body}".lower():
        issues.append("missing_invoice_ref")

    text = f"{subject} {body}"
    if _LATIN.search(text) or any(w in text for w in _ARABIC):
        issues.append("legal_threat")
    return issues
