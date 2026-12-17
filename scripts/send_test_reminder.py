"""Essai d'un rappel par email, de bout en bout, depuis le terminal.

  python -m scripts.send_test_reminder            -> liste les tenants et factures échues
  python -m scripts.send_test_reminder TENANT_ID INVOICE_ID

Avec SMTP_TEST_RECIPIENT dans .env, l'email part vers VOTRE adresse, jamais au client.
Le kill switch du tenant doit être activé (admin), sinon rien ne part.
"""
import sys
from datetime import date

from sqlalchemy import create_engine, text

from app.core.config import settings
from app.core.db import tenant_session
from app.core.tenant_context import tenant_scope
from app.messaging import outbound
from app.messaging.email_sender import build_sender


def list_things() -> None:
    eng = create_engine(settings.database_admin_url)
    with eng.connect() as c:
        for t in c.execute(text("SELECT id, name FROM tenants ORDER BY created_at")):
            print(f"TENANT {t.id}  {t.name}")
            rows = c.execute(
                text("""SELECT i.id, i.invoice_number, i.open_balance, i.currency, i.due_date,
                               cu.legal_name, cu.email, cu.preferred_language
                        FROM invoices i JOIN customers cu ON cu.id = i.customer_id
                        WHERE i.tenant_id = :t AND i.due_date < :d AND i.open_balance > 0
                        ORDER BY i.due_date LIMIT 10"""),
                {"t": t.id, "d": date.today()},
            )
            for r in rows:
                print(f"   INVOICE {r.id}  {r.invoice_number}  {r.open_balance} {r.currency}  "
                      f"due {r.due_date}  {r.legal_name}  [{r.preferred_language}]  "
                      f"email={'oui' if r.email else 'NON'}")


def main() -> None:
    if len(sys.argv) != 3:
        list_things()
        return
    tenant_id, invoice_id = sys.argv[1], sys.argv[2]
    from uuid import UUID
    sender = build_sender()
    with tenant_scope(UUID(tenant_id)), tenant_session() as s:
        mid = outbound.draft_reminder(s, UUID(invoice_id), date.today())
        msg = [m for m in outbound.pending_messages(s) if m.id == mid][0]
        print(f"\nA: {msg.to_address}  (langue: {msg.language})")
        print(f"Sujet: {msg.subject}\n\n{msg.body}\n")
        if input("Approuver et envoyer ? (oui/non) ").strip().lower() not in ("oui", "o", "y", "yes"):
            outbound.decide(s, mid, "rejected", "cli:operator")
            print("Rejeté. Rien n'a été envoyé.")
            return
        outbound.decide(s, mid, "approved", "cli:operator")
        print("Résultat:", outbound.send_approved(s, mid, sender))


if __name__ == "__main__":
    main()
