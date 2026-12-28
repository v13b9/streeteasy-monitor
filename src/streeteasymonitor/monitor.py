"""One run: every search, then one email with what is new."""

import smtplib
import sqlite3
import sys
from collections.abc import Callable, Sequence
from email.message import EmailMessage

from .database import Database
from .reader import Reader, ReadError
from .settings import Email, Search, Settings

FIRST_PAGES = 5  # read when a search first runs, so listings that move up later aren't taken for new
MOST_PAGES = 20  # the furthest a run reads back to the previous one

Send = Callable[[Sequence[sqlite3.Row]], None]


def check(settings: Settings, db: Database, send: Send, reader: Reader | None = None) -> bool:
    """Run every search and pass new listings to `send`. False if anything failed; the reasons go to stderr."""
    reader = reader or Reader()
    fine = True
    # Searches running for the first time go last: what they note as already listed may be news to another search.
    for search in sorted(settings.searches, key=lambda search: db.newest(search.query.url()) is None):
        try:
            _run(search, db, reader)
        except ReadError as error:
            print(f'{search.name}: {error}', file=sys.stderr)
            fine = False
    if new := db.to_email():
        try:
            send(new)
        except (OSError, smtplib.SMTPException) as error:
            print(f'{len(new)} new listings not sent, trying again next time: {error}', file=sys.stderr)
            return False
        db.emailed(new)
    return fine


def _run(search: Search, db: Database, reader: Reader) -> None:
    # A changed search counts as a new one, or everything it newly matches would be emailed.
    url = search.query.url()
    before = db.newest(url)
    first = before is None
    results = reader.search(search.query, FIRST_PAGES if first else MOST_PAGES, back_to=before)
    found = [listing for listing in results.listings if not listing.sponsored]
    newest = max([listing.id for listing in found] + [before or 0])
    db.record(url, newest, [listing for listing in found if search.wants(listing)], to_email=not first)
    if first:
        print(f'{search.name}: first run, {len(found)} current listings noted; new ones will be sent from now on')


def describe(listing: sqlite3.Row) -> str:
    beds = listing['bedrooms']
    facts = [
        'price not given' if listing['price'] is None else f'${listing["price"]:,.0f}',
        '' if beds is None else 'studio' if beds == 0 else f'{beds} bed',
        listing['neighborhood'] or '',
    ]
    return f'{listing["address"]}\n{", ".join(fact for fact in facts if fact)}\n{listing["url"]}'


def show(listings: Sequence[sqlite3.Row]) -> None:
    print('\n\n'.join(describe(listing) for listing in listings))


def emailer(email: Email, password: str) -> Send:
    def send(listings: Sequence[sqlite3.Row]) -> None:
        message = EmailMessage()
        count = len(listings)
        message['Subject'] = f'{count} new StreetEasy listing{"" if count == 1 else "s"}'
        message['From'] = email.user
        message['To'] = email.to
        message.set_content('\n\n'.join(describe(listing) for listing in listings) + '\n')
        server = smtplib.SMTP_SSL if email.port == 465 else smtplib.SMTP
        with server(email.host, email.port, timeout=30) as smtp:
            if email.port != 465:
                smtp.starttls()
            smtp.login(email.user, password)
            smtp.send_message(message)

    return send
