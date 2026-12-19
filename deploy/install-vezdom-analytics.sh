#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root'; exit 1; }
DIR=/opt/vezdom-analytics
mkdir -p "$DIR"
chmod 700 "$DIR"
if [[ ${1:-} == activate ]]; then
    ID=${2:-}
    [[ "$ID" =~ ^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$ ]] || { echo 'Usage: bash /root/install-vezdom-analytics.sh activate WEBSITE_ID'; exit 1; }
    [[ -f /root/vezdom-analytics-update.zip ]] || { echo 'Upload update archive first'; exit 1; }
    BACKUP=/root/vezdom-before-analytics-$(date +%Y%m%d-%H%M%S).tar.gz
    tar -czf "$BACKUP" -C /opt/vezdom app
    /opt/vezdom/.venv/bin/python - <<'PY'
from pathlib import Path
from zipfile import ZipFile
allowed={'app/web/app.js','app/web/gallery.js','app/web/analytics.js','app/web/index.html'}
with ZipFile('/root/vezdom-analytics-update.zip') as z:
    if set(z.namelist()) != allowed: raise SystemExit('Unexpected archive contents')
    z.extractall('/opt/vezdom')
PY
    printf '{"website":"%s"}\n' "$ID" > /opt/vezdom/app/web/analytics-config.json
    find /opt/vezdom/app/web -type d -exec chmod 755 {} +
    find /opt/vezdom/app/web -type f -exec chmod 644 {} +
    systemctl restart vezdom-web
    OK=false
    for attempt in {1..20}; do
        if curl -fsS http://127.0.0.1:8088/health >/dev/null 2>&1; then OK=true; break; fi
        sleep 1
    done
    if [[ $OK != true ]]; then
        tar -xzf "$BACKUP" -C /opt/vezdom
        systemctl restart vezdom-web
        echo "Website failed health check; restored backup: $BACKUP"
        exit 1
    fi
    curl -fsS https://vezdom.com/metrics/script.js >/dev/null
    echo "Analytics activated. Code backup: $BACKUP"
    echo 'Reload the site, accept analytics and open a property to test.'
    exit
fi
if ! command -v docker >/dev/null; then
    apt-get update
    apt-get install -y docker.io docker-compose-v2
fi
docker compose version >/dev/null || { echo 'Docker Compose v2 required. Existing Docker installation was not changed.'; exit 1; }
systemctl start docker
systemctl enable docker
cd "$DIR"
if [[ ! -f .env ]]; then
    umask 077
    printf 'POSTGRES_PASSWORD=%s\nAPP_SECRET=%s\nTWO_FACTOR_ENCRYPTION_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env
fi
if [[ ! -f compose.yml ]]; then
cat > compose.yml <<'YAML'
name: vezdom-analytics
services:
  umami:
    image: ghcr.io/umami-software/umami:latest
    ports:
      - "127.0.0.1:3001:3000"
    environment:
      DATABASE_URL: postgresql://umami:${POSTGRES_PASSWORD}@db:5432/umami
      APP_SECRET: ${APP_SECRET}
      TWO_FACTOR_ENCRYPTION_KEY: ${TWO_FACTOR_ENCRYPTION_KEY}
    depends_on:
      db:
        condition: service_healthy
    init: true
    restart: unless-stopped
  db:
    image: postgres:15-alpine
    environment:
      POSTGRES_DB: umami
      POSTGRES_USER: umami
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - analytics-db:/var/lib/postgresql/data
    restart: unless-stopped
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U umami -d umami"]
      interval: 5s
      timeout: 5s
      retries: 20
volumes:
  analytics-db:
YAML
fi
docker compose up -d
READY=false
for attempt in {1..90}; do
    if curl -fsS http://127.0.0.1:3001/api/heartbeat >/dev/null 2>&1; then READY=true; break; fi
    sleep 2
done
[[ $READY == true ]] || { docker compose logs --tail 30 umami; exit 1; }
# Only the tracker and collector are public. The dashboard stays on loopback.
python3 - <<'PY'
from pathlib import Path
import re, shutil, subprocess, time
p=Path('/etc/nginx/sites-available/vezdom.com')
s=p.read_text()
if '# VEZDOM analytics endpoints' in s: raise SystemExit(0)
block='''
    # VEZDOM analytics endpoints
    location = /metrics/script.js {
        proxy_pass http://127.0.0.1:3001/script.js;
        proxy_set_header Host $host;
    }
    location = /metrics/api/send {
        limit_except POST { deny all; }
        client_max_body_size 32k;
        proxy_pass http://127.0.0.1:3001/api/send;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
'''
s,n=re.subn(r'(server_name\s+[^;]*\bvezdom\.com\b[^;]*;)',lambda m:m[0]+block,s)
if not n: raise SystemExit('Domain server block not found; nginx was not changed')
backup=p.with_name(p.name+'.before-analytics-'+str(int(time.time())))
shutil.copy2(p,backup);p.write_text(s)
if subprocess.run(['nginx','-t']).returncode:
    shutil.copy2(backup,p);raise SystemExit('Nginx validation failed; original restored')
subprocess.run(['systemctl','reload','nginx'],check=True)
PY
curl -fsS https://vezdom.com/metrics/script.js >/dev/null
# Record exact downloaded versions without pulling again on subsequent runs.
docker compose images > installed-images.txt
echo 'UMAMI READY. Dashboard: open an SSH tunnel to 127.0.0.1:3001.'
echo 'First login: admin / umami. Change the password before adding VEZDOM.'
echo 'Then add website vezdom.com and activate with its Website ID.'
