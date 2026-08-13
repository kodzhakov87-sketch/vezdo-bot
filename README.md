# VEZDO Bot

Telegram marketplace MVP for local services in Budva and Bečići.

## What is included

- client requests with optional photos and flexible questions;
- provider registration and manual verification;
- moderated provider offers without early contact sharing;
- provider commission accounting;
- passenger transport, consultations, gifts and general local help;
- operator-only parking and official towing-check workflows;
- Russian, Montenegrin and English interfaces;
- SQLite storage and optional Google Sheets synchronization;
- automated tests and GitHub Actions checks.

Internal operating procedures, third-party contact details and legal drafts are stored separately
from this source repository.

## Requirements

- Python 3.11 or newer;
- a Telegram bot token from BotFather;
- an administrator Telegram ID;
- optional Google service account for Sheets synchronization.

## Local setup

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

Fill in `.env`, then start the bot:

```bash
python main.py
```

Do not commit `.env`, databases, service-account files or payment details.

## Checks

```bash
pytest -q
ruff check .
```

## Deployment

The bot uses Telegram long polling and must run continuously on a server with persistent storage.
The example systemd unit is in `deploy/vezdo-bot.service` and should be adapted to the actual server
user and installation path.

Production changes should be made through a separate branch and Pull Request. Merge into `main`
only after tests pass.

After the initial server setup, install the one-command updater once:

```bash
chmod 750 /opt/vezdo-bot/scripts/deploy.sh
ln -sf /opt/vezdo-bot/scripts/deploy.sh /usr/local/bin/update-vezdo
```

After a reviewed Pull Request is merged, deploy it with:

```bash
update-vezdo
```

The updater refuses tracked local changes, creates a consistent SQLite backup, fast-forwards only
from `origin/main`, updates dependencies, restarts only `vezdo-bot.service`, and verifies that the
service is running.
