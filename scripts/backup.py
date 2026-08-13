from __future__ import annotations

import argparse
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


def backup_database(source: Path, destination_dir: Path) -> Path:
    if not source.is_file():
        raise FileNotFoundError(f"Database not found: {source}")
    destination_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destination = destination_dir / f"vezdo-{stamp}.db"
    with sqlite3.connect(source) as source_db, sqlite3.connect(destination) as target_db:
        source_db.backup(target_db)
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a consistent VEZDO SQLite backup")
    parser.add_argument("--source", type=Path, default=Path("data/vezdo.db"))
    parser.add_argument("--destination", type=Path, default=Path("data/backups"))
    args = parser.parse_args()
    print(backup_database(args.source, args.destination))


if __name__ == "__main__":
    main()
