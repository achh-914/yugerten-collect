#!/bin/sh
# Exécuté UNE fois, à la première création de la base.
# Crée le rôle applicatif (soumis à RLS) avec le mot de passe de l'environnement.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v pw="$APP_USER_PASSWORD" <<'SQL'
CREATE ROLE app_user LOGIN PASSWORD :'pw' NOSUPERUSER NOBYPASSRLS;
SELECT format('GRANT CONNECT ON DATABASE %I TO app_user', current_database()) \gexec
GRANT USAGE ON SCHEMA public TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT ON TABLES TO app_user;
SQL
