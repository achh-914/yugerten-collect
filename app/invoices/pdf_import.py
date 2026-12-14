"""Import de factures PDF: lecture -> contrôles -> (optionnel) enregistrement.

Les factures avec un problème ne sont JAMAIS enregistrées: elles figurent dans
le rapport de revue (CSV) pour décision humaine."""
import csv
from dataclasses import dataclass, field
from pathlib import Path

from app.invoices.csv_parser import ParsedRow, ParseResult
from app.invoices.pdf_parser import ExtractedInvoice, extract_invoice
from app.invoices.validation import Issue, batch_issues, validate_invoice


@dataclass
class PdfBatch:
    invoices: list[ExtractedInvoice] = field(default_factory=list)
    issues: dict[str, list[Issue]] = field(default_factory=dict)

    @property
    def clean(self) -> list[ExtractedInvoice]:
        return [i for i in self.invoices if not self.issues.get(i.source)]

    @property
    def flagged(self) -> list[ExtractedInvoice]:
        return [i for i in self.invoices if self.issues.get(i.source)]


def collect_pdfs(path: str | Path) -> list[Path]:
    p = Path(path)
    if p.is_dir():
        return sorted(p.glob("*.pdf"))
    return [p]


def analyse(paths: list[Path]) -> PdfBatch:
    batch = PdfBatch()
    for p in paths:
        try:
            inv = extract_invoice(p)
        except Exception as e:  # PDF corrompu, protégé, etc.
            inv = ExtractedInvoice(source=p.name, missing=["lecture du fichier"])
            batch.issues.setdefault(p.name, []).append(
                Issue("lecture_impossible", f"{type(e).__name__}: {e}"))
        batch.invoices.append(inv)
        batch.issues.setdefault(inv.source, []).extend(validate_invoice(inv))
    for src, extra in batch_issues(batch.invoices).items():
        batch.issues.setdefault(src, []).extend(extra)
    return batch


def to_parse_result(invoices: list[ExtractedInvoice]) -> ParseResult:
    """Uniquement des factures déjà sans problème (donc tous champs présents)."""
    result = ParseResult()
    for n, i in enumerate(invoices, start=1):
        (cur,) = i.currencies
        result.rows.append(ParsedRow(
            n, i.number, i.client_name, i.issue_date, i.due_date, cur, i.ttc, i.balance))
    return result


def write_review_csv(batch: PdfBatch, path: str | Path) -> int:
    n = 0
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["fichier", "numero", "code", "detail"])
        for inv in batch.flagged:
            for iss in batch.issues[inv.source]:
                w.writerow([inv.source, inv.number or "", iss.code, iss.message])
                n += 1
    return n
