import sqlite3

import pytest

from streeteasymonitor.database import Database


def test_starts_empty(db):
    """storage 1.1: a new database, in a new folder, has nothing"""
    assert (db.contacted(), db.to_email(), db.newest('any')) == ([], [], None)


def test_stored_once(db, listing):
    """storage 1.2: finding a listing again changes nothing"""
    db.record('a', 1, [listing(1)], [listing(1)])
    db.emailed(db.to_email())
    db.record('b', 1, [listing(1, price=9999)], [listing(1, price=9999)])
    assert db.to_email() == []
    assert db.claim('1')
    [stored] = db.contacted()
    assert (stored['listing_id'], stored['price'], stored['address']) == ('1', 3000, '1 Example Street #1')


def test_contacted(db, listing):
    """storage 1.3: only contacted ones, the last first"""
    db.record('a', 3, [listing(n) for n in (1, 2, 3, 4)], [])
    with sqlite3.connect(db.path) as conn:
        for listing_id, day in (('1', '2024-01-01'), ('2', '2024-01-03'), ('3', '2024-01-02')):
            conn.execute('UPDATE listings SET contacted_at = ? WHERE listing_id = ?', (day, listing_id))
    assert [row['listing_id'] for row in db.contacted()] == ['2', '3', '1']


def test_upgrade(tmp_path, listing):
    """storage 2.1, storage 2.2: 2024's listings stay contacted, however often the file is opened"""
    path = tmp_path / 'old.sqlite3'
    with sqlite3.connect(path) as conn:
        conn.execute("""
            CREATE TABLE listings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                listing_id TEXT UNIQUE,
                url TEXT,
                price REAL,
                address TEXT,
                neighborhood TEXT
            )
        """)
        conn.execute(
            'INSERT INTO listings (created_at, listing_id, url, price, address, neighborhood)'
            " VALUES ('2024-06-18 12:00:00', '7', 'https://x', 3100, '7 Old Street', 'Gowanus')"
        )
    conn.close()
    for _ in range(2):
        db = Database(path)
        [old] = db.contacted()
        assert (old['listing_id'], old['contacted_at'], old['address']) == ('7', '2024-06-18 12:00:00', '7 Old Street')
        assert (old['contact'], db.to_email()) == ('sent', [])
        db.record('a', 8, [listing(8)], [])  # not contacted, and stays so when opened again


def age(db):
    """Make every claim five minutes old."""
    with sqlite3.connect(db.path) as conn:
        conn.execute("UPDATE listings SET contacted_at = datetime('now', '-5 minutes')")


def test_claim(db, listing):
    """storage 1.4: once, unless it is undone"""
    db.store([listing(1)])
    claim = db.claim('1')
    assert claim and not db.claim('1') and not db.claim('2')
    db.release('1', claim)
    assert db.contacted() == [] and db.claim('1')


def test_contact_state(db, listing):
    """storage 1.4: what became of it; only what isn't known to be sent, or going on, can be undone"""
    db.store([listing(1)])
    db.claim('1')
    [row] = db.contacted()
    assert (row['contact'], row['can_undo'], db.undo('1')) == ('started', 0, False)  # may still be going on
    age(db)
    assert (db.contacted()[0]['can_undo'], db.undo('1'), db.contacted()) == (1, True, [])
    assert [row['listing_id'] for row in db.recent()] == ['1']  # so that it can be contacted from the page
    db.claim('1')
    db.unclear('1')
    assert (db.contacted()[0]['contact'], db.undo('1')) == ('unclear', True)
    db.claim('1')
    db.sent('1')
    age(db)
    assert (db.contacted()[0]['contact'], db.contacted()[0]['can_undo'], db.undo('1')) == ('sent', 0, False)


@pytest.mark.parametrize('first_sent', [True, False])
def test_undone_during_a_slow_send(db, listing, first_sent):
    """storage 1.4: a send that was undone too early changes nothing of a later one, but its success is kept"""
    db.store([listing(1)])
    slow = db.claim('1')
    age(db)
    db.undo('1')
    if first_sent:
        db.sent('1')
        assert not db.claim('1')
        return
    second = db.claim('1')
    db.release('1', slow)
    assert (db.claim('1'), db.contacted()[0]['contact']) == (None, 'started')
    db.sent('1')
    db.release('1', second)
    assert db.contacted()[0]['contact'] == 'sent'


def test_contacted_while_waiting_to_be_emailed(db, listing):
    """monitor 1.4: then it isn't news any more"""
    db.record('a', 1, [], [listing(1)])
    db.claim('1')
    assert db.to_email() == []


def test_unclear_after_an_early_undo(db, listing):
    """storage 1.4: what may have been sent stays recorded, also when a later attempt fails"""
    db.store([listing(1)])
    slow = db.claim('1')
    age(db)
    db.undo('1')
    db.unclear('1')
    assert (db.claim('1'), db.contacted()[0]['contact']) == (None, 'unclear')
    db.undo('1')
    second = db.claim('1')
    db.unclear('1')
    db.release('1', second)
    db.release('1', slow)
    assert (db.claim('1'), db.contacted()[0]['contact']) == (None, 'unclear')
    db.sent('1')
    db.unclear('1')
    assert db.contacted()[0]['contact'] == 'sent'


def test_released_listing_stays_on_the_page(db, listing):
    """contact 2.2: one found by a web search can be tried again without searching again"""
    db.store([listing(1)])
    db.release('1', db.claim('1'))
    assert [row['listing_id'] for row in db.recent()] == ['1']
