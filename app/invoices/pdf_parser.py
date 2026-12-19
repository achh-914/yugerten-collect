"""Lecture d'une facture PDF (texte natif) vers des champs structurés.

Règles:
- Aucune valeur n'est inventée: un champ introuvable reste None et est listé
  dans `missing`.
- Les montants sont des Decimal, jamais des float.
- Un PDF scanné (image, sans texte) n'est PAS lu: il est signalé.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.invoices.csv_parser import parse_amount, parse_date

_AMT = r"-?(?:\d{1,3}(?:\s\d{3})+|\d+),\d{2}"
_CUR = r"([A-Z]{3})(?:\s*/\s*([A-Z]{3}))?"
_ITEM = re.compile(
    rf"^(\d+)\s+(.+?)\s+(\d+,\d{{2}})\s+({_AMT})\s+([A-Z]{{3}})\s+"
    rf"(\d+(?:,\d+)?)\s*%\s+({_AMT})\s+([A-Z]{{3}})$"
)
# 2e modèle: "description  qté [h]  prix MAD  total MAD" (sans TVA par ligne)
_ITEM_SIMPLE = re.compile(
    rf"^(.+?)\s+(\d+(?:,\d+)?)(?:\s*h)?\s+({_AMT})\s+([A-Z]{{3}})\s+({_AMT})\s+([A-Z]{{3}})$"
)


@dataclass(frozen=True)
class Item:
    description: str
    qty: Decimal
    ht: Decimal
    currency: str


@dataclass
class ExtractedInvoice:
    source: str
    number: str | None = None
    issue_date: date | None = None
    due_date: date | None = None
    seller_name: str | None = None
    seller_ice: str | None = None
    seller_if: str | None = None
    client_name: str | None = None
    client_ice: str | None = None
    client_if: str | None = None
    items: list[Item] = field(default_factory=list)
    currencies: set[str] = field(default_factory=set)
    total_ht: Decimal | None = None
    vat_rate: Decimal | None = None
    vat: Decimal | None = None
    ttc: Decimal | None = None
    paid: Decimal | None = None
    balance: Decimal | None = None
    missing: list[str] = field(default_factory=list)
    no_text: bool = False


def _clean(text: str) -> str:
    return text.replace(" ", " ").replace(" ", " ")


def _after_label(lines: list[str], label: str) -> tuple[Decimal, set[str]] | None:
    """Montant + devises de la première ligne qui commence par `label`."""
    pat = re.compile(rf"^{label}\s*(?:\([^)]*\))?\s+({_AMT})\s+{_CUR}")
    for ln in lines:
        m = pat.match(ln)
        if m:
            cur = {c for c in m.groups()[1:] if c}
            return parse_amount(m.group(1)), cur
    return None


def _field(pattern: str, text: str) -> str | None:
    m = re.search(pattern, text)
    return m.group(1).strip() if m else None


def _digits_or_none(value: str | None) -> str | None:
    return value if value and re.fullmatch(r"\d+", value) else None


def _fragments(page) -> list[tuple[float, float, str]]:
    """(x, y, texte) de chaque morceau de texte de la page (pypdf, sans binaire)."""
    out: list[tuple[float, float, str]] = []

    def visitor(text, cm, tm, font_dict, font_size):
        t = text.strip()
        if t:
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
            y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
            out.append((x, y, t))

    page.extract_text(visitor_text=visitor)
    return out


def _lines(frags: list[tuple[float, float, str]], tol: float = 2.0) -> list[str]:
    """Regroupe les morceaux en lignes (même hauteur), de haut en bas."""
    rows: list[list[tuple[float, float, str]]] = []
    for f in sorted(frags, key=lambda f: -f[1]):
        if rows and abs(rows[-1][0][1] - f[1]) <= tol:
            rows[-1].append(f)
        else:
            rows.append([f])
    return [" ".join(t for _, _, t in sorted(r, key=lambda f: f[0])) for r in rows]


def _party_blocks(frags: list[tuple[float, float, str]]) -> tuple[str, str] | None:
    """Texte des colonnes VENDEUR (gauche) et CLIENT (droite)."""
    vend = next((f for f in frags if f[2] in ("VENDEUR", "FOURNISSEUR")), None)
    cli = next((f for f in frags if f[2] in ("CLIENT", "FACTURÉ À") and vend
                and abs(f[1] - vend[1]) < 3), None)
    objet = next((f for f in frags if vend and f[1] < vend[1]
                  and f[2].startswith(("Objet", "Détail des prestations"))), None)
    if not (vend and cli and objet):
        return None
    split = cli[0] - 3
    zone = [f for f in frags if objet[1] + 2 < f[1] <= vend[1] + 1]
    left = "\n".join(_lines([f for f in zone if f[0] < split]))
    right = "\n".join(_lines([f for f in zone if f[0] >= split]))
    return left, right


def _name_from_block(block: str, header: str) -> str | None:
    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
    if lines and lines[0] in header:
        lines = lines[1:]
    return lines[0] if lines else None


def parse_invoice_text(text: str, source: str = "") -> ExtractedInvoice:
    """Partie sans PDF: testable avec une simple chaîne."""
    text = _clean(text)
    lines = [ln.strip() for ln in text.splitlines()]
    inv = ExtractedInvoice(source=source)

    inv.number = _field(r"[Nn]°\s*:?\s*([A-Z0-9][A-Z0-9\-/]*\d[A-Z0-9\-/]*)", text)
    for attr, label in (("issue_date", "émission"), ("due_date", "échéance")):
        raw = _field(rf"Date d[’']{label}\s*:\s*(\d{{2}}/\d{{2}}/\d{{4}})", text)
        if raw:
            setattr(inv, attr, parse_date(raw))

    # lignes d'articles: entre l'en-tête du tableau et "Total HT"
    start = next((i for i, ln in enumerate(lines) if "désignation" in ln.lower()), None)
    end = next((i for i, ln in enumerate(lines) if ln.startswith(("Total HT", "Sous-total HT"))), None)
    if start is not None and end is not None:
        for ln in lines[start + 1:end]:
            m = _ITEM.match(ln)
            if m:
                inv.items.append(Item(m.group(2), parse_amount(m.group(3)),
                                      parse_amount(m.group(7)), m.group(8)))
                inv.currencies.update({m.group(5), m.group(8)})
            elif m := _ITEM_SIMPLE.match(ln):
                inv.items.append(Item(m.group(1), parse_amount(m.group(2)),
                                      parse_amount(m.group(5)), m.group(6)))
                inv.currencies.update({m.group(4), m.group(6)})

    for attr, label in (("total_ht", "Total HT"), ("vat", "TVA"),
                        ("ttc", "Total TTC"), ("paid", "Montant payé"),
                        ("balance", "Solde restant dû")):
        got = _after_label(lines, label)
        if got:
            setattr(inv, attr, got[0])
            inv.currencies |= got[1]

    # autres libellés, seulement si le libellé principal est absent
    for attr, label in (("total_ht", "Sous-total HT"), ("ttc", "TOTAL TTC"),
                        ("balance", "SOLDE RESTANT À PAYER")):
        if getattr(inv, attr) is None and (got := _after_label(lines, label)):
            setattr(inv, attr, got[0])
            inv.currencies |= got[1]
    if inv.paid is None:
        pat = re.compile(rf"^Paiement reçu le \d{{2}}/\d{{2}}/\d{{4}}\s+({_AMT})\s+([A-Z]{{3}})$")
        found = [m for ln in lines if (m := pat.match(ln))]
        if found:
            inv.paid = sum((parse_amount(m.group(1)) for m in found), Decimal("0"))
            inv.currencies |= {m.group(2) for m in found}
    rate = _field(r"TVA\s*\((\d+(?:,\d+)?)\s*%\)", text)
    if rate:
        inv.vat_rate = Decimal(rate.replace(",", "."))
    return inv


def _finish(inv: ExtractedInvoice) -> ExtractedInvoice:
    required = {
        "numéro": inv.number, "date d'émission": inv.issue_date,
        "date d'échéance": inv.due_date, "client": inv.client_name,
        "total HT": inv.total_ht, "TVA": inv.vat, "total TTC": inv.ttc,
        "montant payé": inv.paid, "solde": inv.balance,
    }
    inv.missing = [k for k, v in required.items() if v is None]
    if not inv.items:
        inv.missing.append("lignes d'articles")
    return inv


def extract_invoice(path: str | Path) -> ExtractedInvoice:
    from pypdf import PdfReader  # import tardif: les autres commandes n'en ont pas besoin

    path = Path(path)
    reader = PdfReader(str(path))
    pages = [_fragments(p) for p in reader.pages]
    if not any(pages):
        return ExtractedInvoice(source=path.name, no_text=True)
    text = "\n".join("\n".join(_lines(f)) for f in pages)
    inv = parse_invoice_text(text, source=path.name)
    blocks = _party_blocks(pages[0])

    if blocks:
        seller, client = blocks
        inv.seller_name = _name_from_block(seller, ("VENDEUR", "FOURNISSEUR"))
        inv.client_name = _name_from_block(client, ("CLIENT", "FACTURÉ À"))
        inv.seller_ice = _digits_or_none(_field(r"ICE\s*:\s*(\S+)", seller))
        inv.seller_if = _digits_or_none(_field(r"\bIF\s*:\s*(\S+)", seller))
        inv.client_ice = _digits_or_none(_field(r"ICE\s*:\s*(\S+)", client))
        inv.client_if = _digits_or_none(_field(r"\bIF\s*:\s*(\S+)", client))
    return _finish(inv)
