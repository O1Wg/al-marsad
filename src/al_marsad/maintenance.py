"""Housekeeping that keeps a long-running Al-Marsad healthy: logs, backups, quiet hours."""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
from datetime import datetime
from pathlib import Path

from marsad_core.store import Store

log = logging.getLogger("al_marsad")

BACKUP_PREFIX = "al_marsad-"


def setup_logging(log_path: Path) -> None:
    """Write everything to a rotating log file and warnings to the terminal."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("al_marsad")
    if root.handlers:
        return
    root.setLevel(logging.INFO)
    file_handler = logging.handlers.RotatingFileHandler(
        log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    console = logging.StreamHandler()
    console.setLevel(logging.WARNING)
    console.setFormatter(logging.Formatter("[!] %(message)s"))
    root.addHandler(file_handler)
    root.addHandler(console)


def in_quiet_hours(now: datetime, quiet_hours: tuple[int, int] | None) -> bool:
    """True when `now` falls in [start, end) hours; the range may wrap past midnight."""
    if quiet_hours is None:
        return False
    start, end = quiet_hours
    if start == end:
        return False
    hour = now.hour
    return start <= hour < end if start < end else hour >= start or hour < end


async def backup_database(store: Store, directory: Path, *, keep: int = 7,
                          today: datetime | None = None) -> Path | None:
    """Copy the database to `directory` once per day and keep the newest `keep` copies."""
    if keep <= 0:
        return None
    stamp = (today or datetime.now()).strftime("%Y%m%d")
    target = directory / f"{BACKUP_PREFIX}{stamp}.db"
    if not target.exists():
        await store.backup(target)
    copies = sorted(directory.glob(f"{BACKUP_PREFIX}*.db"))
    for old in copies[:-keep]:
        old.unlink(missing_ok=True)
    return target


async def backup_loop(store: Store, directory: Path, *, keep: int = 7,
                      interval_seconds: float = 86_400) -> None:
    while True:
        try:
            target = await backup_database(store, directory, keep=keep)
            if target:
                log.info("Database backup is in %s", target)
        except Exception:  # a failed backup must never stop the society
            log.exception("Database backup failed")
        await asyncio.sleep(interval_seconds)
