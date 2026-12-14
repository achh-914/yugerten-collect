#!/bin/sh
# Sauvegarde quotidienne compressée. À lancer depuis la racine du projet.
# cron (tous les jours à 02h30):
#   30 2 * * * cd /opt/yugerten-collect && ./deploy/backup.sh >> backups/backup.log 2>&1
set -e
mkdir -p backups
FILE="backups/yugerten_$(date +%Y%m%d_%H%M%S).sql.gz"
docker compose -f docker-compose.prod.yml exec -T db \
    pg_dump -U postgres --no-owner yugerten | gzip > "$FILE"
# une sauvegarde vide = échec silencieux: on refuse de la garder
[ "$(stat -c%s "$FILE" 2>/dev/null || stat -f%z "$FILE")" -gt 1000 ] || { rm -f "$FILE"; echo "ECHEC: sauvegarde vide"; exit 1; }
# conserver 14 jours
find backups -name 'yugerten_*.sql.gz' -mtime +14 -delete
echo "OK: $FILE"
