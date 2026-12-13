import sys
from datetime import date
from uuid import UUID

from sqlalchemy import text

from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.invoices.aging import BUCKETS, build_aging
from app.invoices.csv_parser import parse_csv
from app.invoices.importer import import_parsed


def cmd_import(tenant_id: UUID, path: str) -> None:
    with open(path, encoding="utf-8-sig") as f:
        result = parse_csv(f.read())
    with tenant_scope(tenant_id):
        summary = import_parsed(result)
    print(f"Créées: {summary.created} | Mises à jour: {summary.updated} | "
          f"Clients créés: {summary.customers_created} | Rejetées: {summary.rejected}")
    for e in result.errors:
        print(f"  ligne {e.line}: {e.reason}")


def cmd_aging(tenant_id: UUID) -> None:
    with tenant_scope(tenant_id), tenant_session() as s:
        rows = s.execute(
            text("SELECT due_date, open_balance, currency FROM invoices")
        ).all()
    report = build_aging(rows, date.today())
    for currency, buckets in report.totals.items():
        print(f"\n== {currency} ==")
        for b in BUCKETS:
            print(f"{b:>8}: {buckets[b]:>14,.2f}")
    print("\nNombre de factures par tranche:", report.counts)


def cmd_import_pdf(tenant_id: UUID, path: str, confirm: bool, report: str) -> None:
    # import tardif: les autres commandes ne dépendent pas de pypdf
    from app.invoices.pdf_import import (
        analyse, collect_pdfs, to_parse_result, write_review_csv,
    )

    files = collect_pdfs(path)
    if not files:
        print("Aucun fichier PDF trouvé.")
        sys.exit(1)
    batch = analyse(files)
    for inv in batch.invoices:
        problems = batch.issues.get(inv.source, [])
        mark = "OK        " if not problems else "EN ATTENTE"
        print(f"[{mark}] {inv.source}  {inv.number or '?'}  "
              f"{inv.client_name or '?'}  TTC={inv.ttc}  solde={inv.balance}")
        for p in problems:
            print(f"             - {p.code}: {p.message}")
    print(f"\n{len(batch.clean)} prête(s), {len(batch.flagged)} en attente (non enregistrées).")
    if batch.flagged:
        n = write_review_csv(batch, report)
        print(f"Rapport de revue: {report} ({n} ligne(s))")
    if not confirm:
        print("\nSimulation: rien n'a été enregistré. Ajoutez --confirm pour "
              "enregistrer les factures prêtes.")
        return
    if not batch.clean:
        print("Rien à enregistrer.")
        return
    with tenant_scope(tenant_id):
        summary = import_parsed(to_parse_result(batch.clean))
    print(f"Enregistrées. Créées: {summary.created} | Mises à jour: {summary.updated} | "
          f"Clients créés: {summary.customers_created}")


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage:\n  python -m scripts.cli import <TENANT_ID> <fichier.csv>\n"
              "  python -m scripts.cli import-pdf <TENANT_ID> <fichier.pdf|dossier> "
              "[--confirm] [--report revue.csv]\n"
              "  python -m scripts.cli aging <TENANT_ID>")
        sys.exit(1)
    cmd, tenant_id = sys.argv[1], UUID(sys.argv[2])
    if cmd == "import-pdf" and len(sys.argv) >= 4:
        rest = sys.argv[3:]
        confirm = "--confirm" in rest
        report = "revue_factures.csv"
        if "--report" in rest:
            report = rest[rest.index("--report") + 1]
        target = next(a for a in rest if not a.startswith("--") and a != report)
        cmd_import_pdf(tenant_id, target, confirm, report)
    elif cmd == "import" and len(sys.argv) == 4:
        cmd_import(tenant_id, sys.argv[3])
    elif cmd == "aging":
        cmd_aging(tenant_id)
    else:
        print("Commande invalide")
        sys.exit(1)


if __name__ == "__main__":
    main()
