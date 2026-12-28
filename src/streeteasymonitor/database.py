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
    ALTER TABLE listings ADD COLUMN emailed_at TIMESTAMP;
    UPDATE listings SET contacted_at = created_at;
    CREATE TABLE searches (search TEXT PRIMARY KEY, newest INTEGER NOT NULL);
    CREATE TABLE seen (search TEXT, listing_id TEXT, PRIMARY KEY (search, listing_id)) WITHOUT ROWID;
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

    @contextmanager
    def only_run(self) -> Generator[bool]:
        """Whether no other run is going. Held until the block ends, or the program does."""
        lock = sqlite3.connect(self.path.with_name('running.sqlite3'), timeout=0, isolation_level=None)
        try:
            only = True
            try:
                lock.execute('BEGIN EXCLUSIVE')
            except sqlite3.OperationalError as error:
                if error.sqlite_errorname != 'SQLITE_BUSY':
                    raise
                only = False
            yield only
        finally:
            lock.close()

    def newest(self, search: str) -> int | None:
        """The newest listing ID when this search last ran, or None if it never has."""
        with self._open() as db:
            row = db.execute('SELECT newest FROM searches WHERE search = ?', (search,)).fetchone()
        return row['newest'] if row else None

    def record(self, search: str, newest: int, found: Iterable[Listing], wanted: Iterable[Listing]) -> None:
        """Store what a search found. Of the wanted listings, those new to this search and never emailed are
        marked to be emailed."""
        with self._open() as db:
            for listing in wanted:
                seen = db.execute('SELECT 1 FROM seen WHERE search = ? AND listing_id = ?', (search, str(listing.id)))
                if not seen.fetchone():
                    _store(db, listing)
                    db.execute(
                        'UPDATE listings SET to_email = 1 WHERE listing_id = ? AND emailed_at IS NULL',
                        (str(listing.id),),
                    )
            for listing in found:
                _store(db, listing)
                db.execute('INSERT OR IGNORE INTO seen (search, listing_id) VALUES (?, ?)', (search, str(listing.id)))
            db.execute('INSERT OR REPLACE INTO searches (search, newest) VALUES (?, ?)', (search, newest))

    def to_email(self) -> list[sqlite3.Row]:
        """Listings waiting to be emailed, newest first."""
        with self._open() as db:
            return db.execute(
                'SELECT * FROM listings WHERE to_email ORDER BY CAST(listing_id AS INTEGER) DESC'
            ).fetchall()

    def emailed(self, listings: Iterable[sqlite3.Row]) -> None:
        with self._open() as db:
            db.executemany(
                'UPDATE listings SET to_email = 0, emailed_at = CURRENT_TIMESTAMP WHERE id = ?',
                [(row['id'],) for row in listings],
            )

    def contacted(self) -> list[sqlite3.Row]:
        """Contacted listings, the last one first."""
        with self._open() as db:
            return db.execute(
                'SELECT * FROM listings WHERE contacted_at IS NOT NULL ORDER BY contacted_at DESC, id DESC'
            ).fetchall()

    def recent(self, count: int = 50) -> list[sqlite3.Row]:
        """The newest listings that were sent and haven't been contacted."""
        with self._open() as db:
            return db.execute(
                'SELECT * FROM listings WHERE emailed_at IS NOT NULL AND contacted_at IS NULL'
                ' ORDER BY CAST(listing_id AS INTEGER) DESC LIMIT ?',
                (count,),
            ).fetchall()

    def store(self, listings: Iterable[Listing]) -> None:
        """Store listings so that they can be contacted. Doesn't change what gets emailed."""
        with self._open() as db:
            for listing in listings:
                _store(db, listing)

    def not_contacted(self, listing_ids: list[str]) -> list[sqlite3.Row]:
        """Those of these stored listings that haven't been contacted, in the same order."""
        query = 'SELECT * FROM listings WHERE listing_id = ? AND contacted_at IS NULL'
        with self._open() as db:
            rows = [db.execute(query, (listing_id,)).fetchone() for listing_id in listing_ids]
        return [row for row in rows if row]

    def claim(self, listing_id: str) -> bool:
        """Mark a listing as contacted. False if it already was, or isn't stored: then don't contact it."""
        claim = "UPDATE listings SET contacted_at = datetime('now') WHERE listing_id = ? AND contacted_at IS NULL"
        with self._open() as db:
            return db.execute(claim, (listing_id,)).rowcount == 1

    def release(self, listing_id: str) -> None:
        """Undo a claim, because the message wasn't sent."""
        with self._open() as db:
            db.execute('UPDATE listings SET contacted_at = NULL WHERE listing_id = ?', (listing_id,))


def _store(db: sqlite3.Connection, listing: Listing) -> None:
    db.execute(
        'INSERT OR IGNORE INTO listings (listing_id, url, price, address, neighborhood, bedrooms)'
        ' VALUES (?, ?, ?, ?, ?, ?)',
        (str(listing.id), listing.url, listing.price, listing.address, listing.neighborhood, listing.bedrooms),
    )
