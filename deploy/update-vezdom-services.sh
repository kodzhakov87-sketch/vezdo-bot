#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root'; exit 1; }
cd /opt/vezdom
[[ -f .env && -x .venv/bin/python && -f /root/vezdom-services-update.zip ]] || { echo 'Installed application or archive missing'; exit 1; }
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP=/root/vezdom-before-services-$STAMP.tar.gz
ENV_BACKUP=/root/vezdom-env-before-services-$STAMP
umask 077
cp -p .env "$ENV_BACKUP"
tar -czf "$BACKUP" app
restore() {
    trap - ERR
    tar -xzf "$BACKUP" -C /opt/vezdom
    cp -p "$ENV_BACKUP" /opt/vezdom/.env
    systemctl restart vezdom-web
    echo "Update failed. Previous code and configuration restored: $BACKUP"
    exit 1
}
trap restore ERR
.venv/bin/python - <<'PY'
from pathlib import Path
from zipfile import ZipFile
allowed={'app/estate_web.py','app/service_site.py','app/web/services/index.html','app/web/services/site.css','app/web/services/site.js','app/web/services/copy.json','app/web/analytics.js'}
with ZipFile('/root/vezdom-services-update.zip') as z:
    if set(z.namelist()) != allowed: raise SystemExit('Unexpected archive contents')
    z.extractall('.')
p=Path('.env');lines=p.read_text().splitlines()
lines=[line for line in lines if not line.strip().startswith('ESTATE_SERVICES_ENABLED=')]
p.write_text('\n'.join(lines)+'\nESTATE_SERVICES_ENABLED=true\n')
PY
find app -type d -exec chmod 755 {} +
find app -type f -exec chmod 644 {} +
.venv/bin/python -m py_compile app/estate_web.py app/service_site.py
systemctl restart vezdom-web
READY=false
for attempt in {1..25}; do
    if curl -fsS http://127.0.0.1:8088/health >/dev/null 2>&1; then READY=true; break; fi
    sleep 1
done
[[ $READY == true ]]
CHECK_FILE=$(mktemp)
curl -fsS http://127.0.0.1:8088/ru -o "$CHECK_FILE"
grep -q 'request-form' "$CHECK_FILE"
rm -f -- "$CHECK_FILE"
curl -fsS https://vezdom.com/ru -o /dev/null
trap - ERR
echo 'VEZDOM services page installed. Refresh the website and reopen the Telegram Mini App.'
echo "Code backup: $BACKUP"
echo 'Catalog, photos, saved leads, bot credentials and analytics configuration were preserved.'
