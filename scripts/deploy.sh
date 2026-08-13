#!/usr/bin/env bash
set -Eeuo pipefail

PROJECT_DIR="/opt/vezdo-bot"
SERVICE_NAME="vezdo-bot.service"
BRANCH="main"
PYTHON="$PROJECT_DIR/.venv/bin/python"
ENV_FILE="$PROJECT_DIR/.env"
DATA_DIR="$PROJECT_DIR/data"

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
    echo "Ошибка: запустите update-vezdo от root." >&2
    exit 1
fi

for required in "$PROJECT_DIR/.git" "$PYTHON" "$ENV_FILE"; do
    if [[ ! -e "$required" ]]; then
        echo "Ошибка: не найден $required" >&2
        exit 1
    fi
done

cd "$PROJECT_DIR"

if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Ошибка: в рабочей копии есть несохранённые изменения. Обновление остановлено." >&2
    exit 1
fi

CURRENT_COMMIT=$(git rev-parse --short HEAD)
echo "VEZDO: текущая версия $CURRENT_COMMIT"

if [[ -f "$DATA_DIR/vezdo.db" ]]; then
    echo "VEZDO: создаю резервную копию базы..."
    "$PYTHON" scripts/backup.py \
        --source "$DATA_DIR/vezdo.db" \
        --destination "$DATA_DIR/backups"
fi

echo "VEZDO: загружаю проверенную версию из GitHub..."
git fetch origin "$BRANCH"
git merge --ff-only "origin/$BRANCH"

echo "VEZDO: обновляю зависимости..."
"$PYTHON" -m pip install --disable-pip-version-check -e "$PROJECT_DIR"

chgrp -R vezdo "$PROJECT_DIR"
chmod 750 "$PROJECT_DIR"
chmod 640 "$ENV_FILE"
install -d -o vezdo -g vezdo -m 750 "$DATA_DIR" "$DATA_DIR/backups"
chown -R vezdo:vezdo "$DATA_DIR"

echo "VEZDO: перезапускаю только $SERVICE_NAME..."
systemctl restart "$SERVICE_NAME"
sleep 3

if ! systemctl is-active --quiet "$SERVICE_NAME"; then
    echo "Ошибка: VEZDO не запустился. Последние сообщения:" >&2
    journalctl -u "$SERVICE_NAME" -n 30 --no-pager >&2
    exit 1
fi

NEW_COMMIT=$(git rev-parse --short HEAD)
echo "Готово: VEZDO обновлён до $NEW_COMMIT и работает."
