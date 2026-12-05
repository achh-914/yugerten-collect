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


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage:\n  python -m scripts.cli import <TENANT_ID> <fichier.csv>\n"
              "  python -m scripts.cli aging <TENANT_ID>")
        sys.exit(1)
    cmd, tenant_id = sys.argv[1], UUID(sys.argv[2])
    if cmd == "import" and len(sys.argv) == 4:
        cmd_import(tenant_id, sys.argv[3])
    elif cmd == "aging":
        cmd_aging(tenant_id)
    else:
        print("Commande invalide")
        sys.exit(1)


if __name__ == "__main__":
    main()
