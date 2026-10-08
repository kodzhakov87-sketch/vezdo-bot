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
- German, Russian and English real-estate Mini App, catalog, property questions and search briefs;
- admin property creation and editing, photo uploads, cover selection and publication status;
- separate durable lead storage, Telegram administrator notifications and delivery retries.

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

## Real-estate Mini App

See [the real-estate setup and review guide](docs/real-estate.md).
