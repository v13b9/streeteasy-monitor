"""What the monitor remembers, in a SQLite file."""

import secrets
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
    # 1 to 2. What became of contacting it (started, sent, unclear or undone), and which attempt that is about.
    """
    ALTER TABLE listings ADD COLUMN contact TEXT;
    ALTER TABLE listings ADD COLUMN claim TEXT;
    UPDATE listings SET contact = 'sent' WHERE contacted_at IS NOT NULL;
    """,
)

_CAN_UNDO = "(contact = 'unclear' OR contact = 'started' AND contacted_at < datetime('now', '-2 minutes'))"
_THIS_ATTEMPT = "contact = 'started' AND claim = :claim"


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
                        'UPDATE listings SET to_email = 1'
                        ' WHERE listing_id = ? AND emailed_at IS NULL AND contacted_at IS NULL',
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
                'SELECT * FROM listings WHERE to_email AND contacted_at IS NULL'
                ' ORDER BY CAST(listing_id AS INTEGER) DESC'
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
                f'SELECT *, {_CAN_UNDO} AS can_undo FROM listings WHERE contacted_at IS NOT NULL'
                ' ORDER BY contacted_at DESC, id DESC'
            ).fetchall()

    def recent(self, count: int = 50) -> list[sqlite3.Row]:
        """The newest listings from the scheduled searches that haven't been contacted."""
        with self._open() as db:
            return db.execute(
                'SELECT * FROM listings WHERE contacted_at IS NULL'
                " AND (to_email OR emailed_at IS NOT NULL OR contact = 'undone')"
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

    def listing(self, listing_id: str) -> sqlite3.Row | None:
        with self._open() as db:
            return db.execute('SELECT * FROM listings WHERE listing_id = ?', (listing_id,)).fetchone()

    def claim(self, listing_id: str) -> str | None:
        """Start contacting a listing. Returns a token for this attempt, or None if it already was contacted, or
        isn't stored: then don't contact it."""
        claim = secrets.token_hex(8)
        done = self._change(
            "contacted_at = datetime('now'), contact = 'started', claim = :claim",
            'contacted_at IS NULL',
            listing_id=listing_id,
            claim=claim,
        )
        return claim if done else None

    def sent(self, listing_id: str) -> None:
        """Record that a message was sent, whatever happened to its claim meanwhile."""
        self._change(
            "contacted_at = coalesce(contacted_at, datetime('now')), contact = 'sent'", 'TRUE', listing_id=listing_id
        )

    def unclear(self, listing_id: str) -> None:
        """Record that a message may have been sent, whatever happened to its claim meanwhile."""
        self._change(
            "contacted_at = coalesce(contacted_at, datetime('now')), contact = 'unclear'",
            "contact IS NOT 'sent'",
            listing_id=listing_id,
        )

    def release(self, listing_id: str, claim: str) -> None:
        """Undo this attempt, because its message wasn't sent."""
        self._change("contacted_at = NULL, contact = 'undone'", _THIS_ATTEMPT, listing_id=listing_id, claim=claim)

    def undo(self, listing_id: str) -> bool:
        """Let a listing be contacted again, unless its message was sent or may still be going out."""
        return self._change("contacted_at = NULL, contact = 'undone', claim = NULL", _CAN_UNDO, listing_id=listing_id)

    def _change(self, change: str, condition: str, **values: str | None) -> bool:
        with self._open() as db:
            done = db.execute(f'UPDATE listings SET {change} WHERE listing_id = :listing_id AND {condition}', values)
            return done.rowcount == 1


def _store(db: sqlite3.Connection, listing: Listing) -> None:
    db.execute(
        'INSERT OR IGNORE INTO listings (listing_id, url, price, address, neighborhood, bedrooms)'
        ' VALUES (?, ?, ?, ?, ?, ?)',
        (str(listing.id), listing.url, listing.price, listing.address, listing.neighborhood, listing.bedrooms),
    )
