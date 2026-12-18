"""Change le mot de passe d'un utilisateur existant (et déconnecte ses sessions).

Usage: python -m scripts.set_password <email>"""
import sys
from getpass import getpass

from sqlalchemy import create_engine, text

from app.auth.password import WeakPassword, check_strength, hash_password
from app.core.config import settings


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python -m scripts.set_password <email>")
        sys.exit(1)
    email = sys.argv[1].strip().lower()
    engine = create_engine(settings.database_admin_url)
    with engine.connect() as conn:
        found = conn.execute(text("SELECT 1 FROM users WHERE email = :e"), {"e": email}).first()
    if not found:
        print(f"Aucun utilisateur {email}. Créez-le avec scripts.create_user.")
        sys.exit(1)
    password = getpass("Nouveau mot de passe: ")
    if password != getpass("Confirmer: "):
        print("Les mots de passe diffèrent")
        sys.exit(1)
    try:
        check_strength(password, email)
    except WeakPassword as e:
        print(e)
        sys.exit(1)
    with engine.begin() as conn:
        conn.execute(
            text("""UPDATE users SET password_hash = :h, session_version = session_version + 1,
                    active = true WHERE email = :e"""),
            {"h": hash_password(password), "e": email})
    print(f"Mot de passe mis à jour pour {email}")


if __name__ == "__main__":
    main()
