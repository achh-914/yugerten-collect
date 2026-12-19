"""Import depuis l'interface: fichiers envoyés -> analyse -> écran de revue.

Rien n'est enregistré ici. Les factures SANS problème sont renvoyées sous forme de
lignes; la route les signe puis ne les enregistre qu'après clic sur "Confirmer".
Les factures avec un problème ne sont jamais enregistrées (même règle que la CLI)."""
import re
import tempfile
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from app.invoices.csv_parser import ParsedRow, ParseResult, parse_csv
from app.invoices.pdf_import import analyse, to_parse_result

MAX_FILES = 30
MAX_BYTES = 10 * 1024 * 1024  # par fichier
PREFIX = re.compile(r"^\d{3}__")


@dataclass
class SourcedRow:
    source: str
    row: ParsedRow


@dataclass
class Flagged:
    source: str
    number: str | None
    issues: list[tuple[str, str]]  # (code, message)


@dataclass
class Analysis:
    rows: list[SourcedRow] = field(default_factory=list)
    flagged: list[Flagged] = field(default_factory=list)
    csv_errors: list[tuple[str, int, str]] = field(default_factory=list)  # fichier, ligne, raison
    refused: list[tuple[str, str]] = field(default_factory=list)  # fichier, raison


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _safe(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name.replace("\\", "/")).name)
    return base[:80] or "fichier"


def analyse_uploads(files: list[tuple[str, bytes]]) -> Analysis:
    out = Analysis()
    pdfs: list[tuple[str, bytes]] = []
    for name, data in files:
        shown = Path(name.replace("\\", "/")).name or "fichier"
        low = shown.lower()
        if not data:
            out.refused.append((shown, "fichier vide"))
        elif len(data) > MAX_BYTES:
            out.refused.append((shown, f"fichier trop gros (max {MAX_BYTES // 1024 // 1024} Mo)"))
        elif low.endswith(".csv"):
            res = parse_csv(_decode(data))
            out.rows += [SourcedRow(shown, r) for r in res.rows]
            out.csv_errors += [(shown, e.line, e.reason) for e in res.errors]
        elif low.endswith(".pdf"):
            if data[:5] != b"%PDF-":
                out.refused.append((shown, "ce fichier n'est pas un vrai PDF"))
            else:
                pdfs.append((shown, data))
        else:
            out.refused.append((shown, "format non pris en charge (PDF ou CSV seulement)"))

    if pdfs:
        with tempfile.TemporaryDirectory() as tmp:
            paths, shown_by_key = [], {}
            for n, (shown, data) in enumerate(pdfs):
                p = Path(tmp) / f"{n:03d}__{_safe(shown)}"
                p.write_bytes(data)
                paths.append(p)
                shown_by_key[p.name] = shown
            batch = analyse(paths)
        clean_keys = {i.source for i in batch.clean}
        for inv in batch.invoices:
            shown = shown_by_key.get(inv.source, PREFIX.sub("", inv.source))
            if inv.source in clean_keys:
                (parsed,) = to_parse_result([inv]).rows
                out.rows.append(SourcedRow(shown, parsed))
            else:
                out.flagged.append(Flagged(
                    shown, inv.number,
                    [(i.code, i.message) for i in batch.issues.get(inv.source, [])]))

    # même numéro dans deux fichiers du même envoi: on garde le premier, on signale le reste
    seen: set[str] = set()
    kept = []
    for sr in out.rows:
        if sr.row.invoice_number in seen:
            out.flagged.append(Flagged(sr.source, sr.row.invoice_number, [(
                "numero_en_double_lot",
                f"le numéro {sr.row.invoice_number} apparaît déjà dans cet envoi")]))
        else:
            seen.add(sr.row.invoice_number)
            kept.append(sr)
    out.rows = kept
    return out


def encode_rows(rows: list[SourcedRow]) -> list[list[str]]:
    return [[r.row.invoice_number, r.row.customer_name, r.row.issue_date.isoformat(),
             r.row.due_date.isoformat(), r.row.currency, str(r.row.gross_amount),
             str(r.row.open_balance)] for r in rows]


def decode_rows(data) -> ParseResult | None:
    """Relit les lignes d'un blob signé. None si la forme n'est pas celle attendue."""
    if not isinstance(data, list) or not data:
        return None
    result = ParseResult()
    try:
        for n, item in enumerate(data, start=1):
            num, cust, issue, due, cur, gross, bal = item
            result.rows.append(ParsedRow(
                n, str(num), str(cust), date.fromisoformat(issue), date.fromisoformat(due),
                str(cur), Decimal(gross), Decimal(bal)))
    except (ValueError, TypeError, ArithmeticError):
        return None
    return result
