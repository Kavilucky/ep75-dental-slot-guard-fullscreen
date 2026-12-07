#!/usr/bin/env bash
# Резервная копия: расписание кресел, лист ожидания, журнал, сценарии n8n и настройки.
# Правило 3-2-1: 3 копии, 2 носителя, 1 вне сервера. В копии персональные данные пациентов и в .env ключи:
# храните копии закрытыми и зашифрованными. Не удаляйте оригиналы, пока восстановление не проверено.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
[ -f .env ] || { echo "нет файла .env рядом со скриптом"; exit 1; }
set -a; . ./.env; set +a
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="${BACKUP_DIR:-./backups}"
mkdir -p "$OUT"
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > "$OUT/db_${STAMP}.sql.gz"
tar czf "$OUT/config_${STAMP}.tar.gz" .env docker-compose.yml init.sql core.py dental_n8n.json whisper.Dockerfile whisper_service.py
ls -lh "$OUT"/*"${STAMP}"*
echo "Готово. Скопируйте файлы из $OUT на второй носитель и вне сервера, затем проверьте восстановление на тестовой машине."
