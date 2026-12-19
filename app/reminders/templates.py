"""Modèles par défaut, SANS IA: texte fixe, factuel, sans pression.

Seuls fr et en existent. L'arabe et la darija demandent une relecture par des
locuteurs natifs (blueprint §7): tant qu'elle n'est pas faite, on refuse de
générer et on laisse l'humain écrire le texte.
"""
from datetime import date
from decimal import Decimal


class UnsupportedLanguage(Exception):
    pass


def _amount(a: Decimal) -> str:
    return f"{a:,.2f}".replace(",", " ")


def render_default(language: str, channel: str, company: str, invoice_number: str,
                   amount: Decimal, currency: str, due: date, today: date) -> tuple[str | None, str]:
    amt, d, overdue = _amount(amount), due.strftime("%d/%m/%Y"), due < today

    if language == "fr":
        when = f"échue le {d}" if overdue else f"arrive à échéance le {d}"
        if channel == "sms":
            return None, (f"{company}: la facture {invoice_number} ({amt} {currency}) {when}. "
                          "Déjà réglée ? Ignorez ce message. Une question ? Répondez ici.")
        subject = f"Rappel — facture {invoice_number}"
        body = (
            f"Bonjour,\n\n"
            f"Nous vous rappelons que la facture {invoice_number}, d'un solde de {amt} {currency}, {when}.\n\n"
            f"Si le règlement a déjà été effectué, merci de nous en transmettre la preuve. "
            f"Pour toute question ou erreur concernant cette facture, répondez simplement à ce message.\n\n"
            f"Cordialement,\n{company}"
        )
        return (subject if channel == "email" else None), body

    if language == "en":
        when = f"was due on {d}" if overdue else f"is due on {d}"
        if channel == "sms":
            return None, (f"{company}: invoice {invoice_number} ({amt} {currency}) {when}. "
                          "Already paid? Please ignore this message. Questions? Reply here.")
        subject = f"Reminder — invoice {invoice_number}"
        body = (
            f"Hello,\n\n"
            f"This is a reminder that invoice {invoice_number}, with an open balance of {amt} {currency}, {when}.\n\n"
            f"If payment has already been made, please send us the proof of payment. "
            f"If you have a question or believe there is an error on this invoice, simply reply to this message.\n\n"
            f"Kind regards,\n{company}"
        )
        return (subject if channel == "email" else None), body

    raise UnsupportedLanguage(language)
