"""python -m scripts.set_customer_email TENANT_ID "Nom exact" email [fr|en|darija|ar]"""
import sys

from sqlalchemy import create_engine, text

from app.core.config import settings

if len(sys.argv) < 4:
    sys.exit(__doc__)
tenant, name, email = sys.argv[1:4]
lang = sys.argv[4] if len(sys.argv) > 4 else None
if lang not in (None, "fr", "en", "darija", "ar"):
    sys.exit("langue invalide")
with create_engine(settings.database_admin_url).begin() as c:
    r = c.execute(
        text("""UPDATE customers SET email = :e,
                preferred_language = COALESCE(:l, preferred_language)
                WHERE tenant_id = :t AND legal_name = :n"""),
        {"e": email, "l": lang, "t": tenant, "n": name},
    )
print(r.rowcount, "client(s) modifié(s)")
