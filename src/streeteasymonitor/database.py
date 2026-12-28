"""What the monitor remembers, in a SQLite file."""

import sqlite3
from collections.abc import Generator, Iterable
from contextlib import contextmanager
from pathlib import Path

from .reader import Listing

# Each step upgrades the database by one version, kept in SQLite's user_version. Never edit one that was released.
_UPGRADES = (
    # 0 to 1. A database from 2024 already has this table, holding the listings it contacted.
    """
    CREATE TABLE IF NOT EXISTS listings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        listing_id TEXT UNIQUE,
        url TEXT,
        price REAL,
        address TEXT,
        neighborhood TEXT
    );
    ALTER TABLE listings ADD COLUMN bedrooms INTEGER;
    ALTER TABLE listings ADD COLUMN contacted_at TIMESTAMP;
    ALTER TABLE listings ADD COLUMN to_email INTEGER NOT NULL DEFAULT 0;
    UPDATE listings SET contacted_at = created_at;
    CREATE TABLE searches (url TEXT PRIMARY KEY, newest INTEGER NOT NULL);
    """,
)


class Database:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._open() as db:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            for number, upgrade in enumerate(_UPGRADES[version:], version + 1):
                db.executescript(f'BEGIN; {upgrade} PRAGMA user_version = {number}; COMMIT;')

    @contextmanager
    def _open(self) -> Generator[sqlite3.Connection]:
        """A connection whose changes are all kept, or on an error all undone."""
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def newest(self, url: str) -> int | None:
        """The newest listing ID when this search last ran, or None if it never has."""
        with self._open() as db:
            row = db.execute('SELECT newest FROM searches WHERE url = ?', (url,)).fetchone()
        return row['newest'] if row else None

    def record(self, url: str, newest: int, listings: Iterable[Listing], to_email: bool) -> None:
        """Store what a search found. Listings already stored are left as they are."""
        with self._open() as db:
            db.executemany(
                'INSERT OR IGNORE INTO listings (listing_id, url, price, address, neighborhood, bedrooms, to_email)'
                ' VALUES (?, ?, ?, ?, ?, ?, ?)',
                # Oldest first, so that the newest gets the highest row number.
                [
                    (str(x.id), x.url, x.price, x.address, x.neighborhood, x.bedrooms, to_email)
                    for x in sorted(listings, key=lambda x: x.id)
                ],
            )
            db.execute('INSERT OR REPLACE INTO searches (url, newest) VALUES (?, ?)', (url, newest))

    def to_email(self) -> list[sqlite3.Row]:
        """New listings that haven't been emailed, newest first."""
        with self._open() as db:
            return db.execute('SELECT * FROM listings WHERE to_email ORDER BY id DESC').fetchall()

    def emailed(self, listings: Iterable[sqlite3.Row]) -> None:
        with self._open() as db:
            db.executemany('UPDATE listings SET to_email = 0 WHERE id = ?', [(row['id'],) for row in listings])

    def contacted(self) -> list[sqlite3.Row]:
        """Contacted listings, the last one first."""
        with self._open() as db:
            return db.execute(
                'SELECT * FROM listings WHERE contacted_at IS NOT NULL ORDER BY contacted_at DESC, id DESC'
            ).fetchall()

    def set_contacted(self, listing_id: str) -> None:
        with self._open() as db:
            db.execute('UPDATE listings SET contacted_at = CURRENT_TIMESTAMP WHERE listing_id = ?', (listing_id,))
