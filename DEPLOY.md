# Déploiement (serveur unique)

Modèle de départ, à adapter. Il n'a **pas** été testé sur un vrai serveur.

## Prérequis
- Un serveur Linux (2 Go de RAM suffisent pour démarrer) avec Docker + Docker Compose.
- Un nom de domaine dont l'enregistrement DNS `A` pointe vers le serveur.
- Ports 80 et 443 ouverts. Le port 5432 ne doit PAS l'être (il n'est pas publié).

## Première mise en service
```bash
git clone <votre-repo> /opt/yugerten-collect && cd /opt/yugerten-collect
cp .env.prod.example .env.prod      # puis éditer: domaine + 2 mots de passe
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
curl https://VOTRE_DOMAINE/health   # => {"status":"ok"}
```
Les migrations s'appliquent automatiquement (service `migrate`).

## Créer une société cliente
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm \
  -e DATABASE_URL=postgresql+psycopg://postgres:$POSTGRES_PASSWORD@db:5432/yugerten \
  api python -m scripts.create_tenant "Nom de la société"
```
(`create_tenant` utilise l'URL admin, d'où la variable.)

## Créer un utilisateur (connexion email + mot de passe)
```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm \
  -e DATABASE_ADMIN_URL=postgresql+psycopg://postgres:$POSTGRES_PASSWORD@db:5432/yugerten \
  api python -m scripts.create_user <TENANT_ID> prenom@societe.ma admin
```
Le mot de passe est demandé en ligne de commande (minimum 10 caractères).
Pour déconnecter un utilisateur partout: `UPDATE users SET session_version = session_version + 1 WHERE email = '...'`.
Pour le désactiver: `UPDATE users SET active = false WHERE email = '...'`.

## Mise à jour
```bash
git pull
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

## Sauvegardes
`./deploy/backup.sh` à lancer chaque jour (cron, voir l'en-tête du script).
**Testez une restauration avant d'avoir un client:**
```bash
gunzip -c backups/yugerten_XXXX.sql.gz | docker compose -f docker-compose.prod.yml exec -T db psql -U postgres -d yugerten_test
```
Copiez aussi les sauvegardes HORS du serveur.

## Avant le premier client réel
- Hébergement: choisir la localisation des données en connaissance de cause (loi 09-08 / CNDP).
- Déclaration/autorisation CNDP, politique de confidentialité, contrat de sous-traitance.
- Aucun secret dans git (`.env.prod` est ignoré).
