import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

REQUIRED_COLUMNS = [
    "invoice_number",
    "customer_name",
    "issue_date",
    "due_date",
    "currency",
    "gross_amount",
    "open_balance",
]


@dataclass
class ParsedRow:
    line: int
    invoice_number: str
    customer_name: str
    issue_date: date
    due_date: date
    currency: str
    gross_amount: Decimal
    open_balance: Decimal


@dataclass
class RowError:
    line: int
    reason: str


@dataclass
class ParseResult:
    rows: list[ParsedRow] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)


def normalize_name(name: str) -> str:
    """Clé de comparaison pour éviter les doublons de clients."""
    return re.sub(r"\s+", " ", name).strip().lower()


def parse_date(value: str) -> date:
    value = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date invalide: '{value}'")


def parse_amount(value: str) -> Decimal:
    """Montant -> Decimal à 2 décimales. Refuse tout ce qui est ambigu:
    mieux vaut rejeter la ligne qu'enregistrer un montant faux.

    Acceptés: 1500.50 | 1 500,50 | 1,500.50 | 1.500,50 | 1,234,567 | 6500
    Refusés:  12,500 et 12.500 (millier ou décimale ?), 12.505 (3 décimales)
    """
    s = value.strip().replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    if not s:
        raise ValueError("montant vide")

    if "," in s and "." in s:
        # le dernier séparateur est le séparateur décimal
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        parts = s.split(sep)
        if len(parts) > 2:
            # 1,234,567 / 1.234.567: séparateurs de milliers uniquement
            head = parts[0].lstrip("+-")
            if 1 <= len(head) <= 3 and all(len(p) == 3 for p in parts[1:]):
                s = "".join(parts)
            else:
                raise ValueError(f"montant invalide: '{value}'")
        else:
            decimals = len(parts[1])
            if decimals == 0:
                raise ValueError(f"montant invalide: '{value}'")
            if decimals == 3:
                raise ValueError(
                    f"montant ambigu: '{value}' (millier ou décimale ?). "
                    f"Écrivez les décimales, par ex. 12500.00 ou 12.500,00")
            s = parts[0] + "." + parts[1]

    try:
        amount = Decimal(s)
    except InvalidOperation:
        raise ValueError(f"montant invalide: '{value}'")
    if not amount.is_finite():
        raise ValueError(f"montant invalide: '{value}'")
    exact = amount.quantize(Decimal("0.01"))
    if amount != exact:
        raise ValueError(f"montant avec plus de 2 décimales: '{value}'")
    return exact


def parse_csv(content: str) -> ParseResult:
    result = ParseResult()
    reader = csv.DictReader(io.StringIO(content), delimiter=_detect_delimiter(content))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED_COLUMNS if c not in headers]
    if missing:
        result.errors.append(RowError(1, f"colonnes manquantes: {', '.join(missing)}"))
        return result
    reader.fieldnames = headers

    seen: set[str] = set()
    for i, raw in enumerate(reader, start=2):  # ligne 1 = en-têtes
        try:
            number = (raw["invoice_number"] or "").strip()
            customer = (raw["customer_name"] or "").strip()
            if not number:
                raise ValueError("invoice_number vide")
            if not customer:
                raise ValueError("customer_name vide")
            if number in seen:
                raise ValueError(f"doublon dans le fichier: '{number}'")

            currency = (raw["currency"] or "").strip().upper()
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError(f"devise invalide: '{currency}'")

            issue = parse_date(raw["issue_date"] or "")
            due = parse_date(raw["due_date"] or "")
            if due < issue:
                raise ValueError("due_date avant issue_date")

            gross = parse_amount(raw["gross_amount"] or "")
            balance = parse_amount(raw["open_balance"] or "")
            if gross < 0 or balance < 0:
                raise ValueError("montant négatif")
            if balance > gross:
                raise ValueError("open_balance supérieur à gross_amount")

            seen.add(number)
            result.rows.append(
                ParsedRow(i, number, customer, issue, due, currency, gross, balance)
            )
        except ValueError as e:
            result.errors.append(RowError(i, str(e)))
    return result


def _detect_delimiter(content: str) -> str:
    first = content.splitlines()[0] if content else ""
    return ";" if first.count(";") > first.count(",") else ","
