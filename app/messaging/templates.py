"""Rappels de paiement: modèles FIXES par langue. Le LLM n'écrit JAMAIS un message d'argent:
montant, dates et numéros sont remplis par le code, donc toujours exacts."""
import re
from datetime import date
from decimal import Decimal

LANG_ORDER = ("fr", "en", "darija", "ar")

_OPT_OUT = {
    "fr": "Si vous ne souhaitez plus recevoir de rappels, répondez « STOP ».",
    "en": "If you no longer wish to receive reminders, reply \"STOP\".",
    "darija": "وإلا ما بغيتوش توصلكم تذكيرات، جاوبونا بكلمة STOP.",
    "ar": "إذا كنتم لا ترغبون في تلقي تذكيرات أخرى، يرجى الرد بكلمة STOP.",
}

_TEMPLATES = {
    "fr": (
        "Rappel : facture {number} échue",
        "Bonjour {name},\n\n"
        "Sauf erreur de notre part, la facture {number} d'un montant de {amount} {cur}, "
        "échue le {due}, reste impayée.\n\n"
        "Pourriez-vous nous indiquer la date de paiement prévue ? Si vous pensez qu'il y a "
        "une erreur, ou si le paiement est déjà effectué, répondez simplement à cet email.\n\n"
        "{opt_out}\n\nCordialement,\n{sender}",
    ),
    "en": (
        "Reminder: invoice {number} is overdue",
        "Hello {name},\n\n"
        "According to our records, invoice {number} for {amount} {cur}, due on {due}, "
        "is still unpaid.\n\n"
        "Could you let us know when you plan to pay? If you believe there is an error, "
        "or if the payment has already been made, simply reply to this email.\n\n"
        "{opt_out}\n\nBest regards,\n{sender}",
    ),
    "darija": (
        "تذكير: الفاتورة {number} فات وقت أداءها",
        "السلام {name}،\n\n"
        "الفاتورة رقم {number} ديال {amount} {cur}، اللي كان خاصها تتخلص نهار {due}، "
        "مازال ما تخلصاتش حسب المعطيات اللي عندنا.\n\n"
        "عافاكم قولو لينا فوقاش غادي تخلصوها. وإلا كان شي غلط فالفاتورة ولا كنتو خلصتو "
        "ديجا، جاوبونا غير على هاد الإيميل.\n\n"
        "{opt_out}\n\nمع التحية،\n{sender}",
    ),
    "ar": (
        "تذكير: الفاتورة {number} مستحقة السداد",
        "السادة {name} المحترمون،\n\n"
        "تحية طيبة، نفيدكم بأن الفاتورة رقم {number} بمبلغ {amount} {cur}، "
        "المستحقة بتاريخ {due}، لا تزال غير مسددة حسب سجلاتنا.\n\n"
        "نرجو إفادتنا بتاريخ السداد المتوقع. وإذا كان هناك خطأ في الفاتورة أو تم السداد "
        "مسبقًا، يرجى الرد على هذه الرسالة.\n\n"
        "{opt_out}\n\nمع خالص التحية،\n{sender}",
    ),
}

_CTRL = re.compile(r"[\x00-\x1f\x7f]")


def _clean(value: str) -> str:
    """Retire retours à la ligne et caractères de contrôle (pas d'injection d'en-têtes)."""
    return _CTRL.sub(" ", str(value)).strip()


def render_reminder(
    language: str,
    customer_name: str,
    invoice_number: str,
    amount: Decimal,
    currency: str,
    due: date,
    sender_name: str,
) -> tuple[str, str, str]:
    """Retourne (langue_utilisée, sujet, corps). Langue inconnue => français."""
    lang = language if language in _TEMPLATES else "fr"
    subject_t, body_t = _TEMPLATES[lang]
    values = dict(
        name=_clean(customer_name),
        number=_clean(invoice_number),
        amount=f"{Decimal(amount):,.2f}",
        cur=_clean(currency),
        due=due.strftime("%d/%m/%Y"),
        sender=_clean(sender_name),
        opt_out=_OPT_OUT[lang],
    )
    return lang, subject_t.format(**values), body_t.format(**values)
