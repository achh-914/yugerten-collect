import sys
import uuid
from getpass import getpass

from sqlalchemy import create_engine, text

from app.auth.password import WeakPassword, check_strength, hash_password
from app.core.config import settings


def main() -> None:
    if len(sys.argv) < 3:
        print("Usage: python -m scripts.create_user <TENANT_ID> <email> [admin|accountant]")
        sys.exit(1)
    tenant_id, email = uuid.UUID(sys.argv[1]), sys.argv[2].strip().lower()
    role = sys.argv[3] if len(sys.argv) > 3 else "admin"
    if role not in ("admin", "accountant"):
        print("Rôle invalide (admin ou accountant)")
        sys.exit(1)
    password = getpass("Mot de passe: ")
    if password != getpass("Confirmer: "):
        print("Les mots de passe diffèrent")
        sys.exit(1)
    try:
        check_strength(password, email)
    except WeakPassword as e:
        print(e)
        sys.exit(1)
    engine = create_engine(settings.database_admin_url)
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO users (id, tenant_id, email, password_hash, role)
                    VALUES (:i, :t, :e, :h, :r)"""),
            {"i": uuid.uuid4(), "t": tenant_id, "e": email,
             "h": hash_password(password), "r": role},
        )
    print(f"Utilisateur créé: {email} ({role})")


if __name__ == "__main__":
    main()
