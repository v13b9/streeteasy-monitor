import sqlite3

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


def test_claim(db, listing):
    """storage 1.4: once, unless it is undone"""
    db.store([listing(1)])
    assert [db.claim('1'), db.claim('1'), db.claim('2')] == [True, False, False]
    db.release('1')
    assert (db.contacted(), db.claim('1')) == ([], True)


def test_contact_state(db, listing):
    """storage 1.4: what became of it; only what isn't known to be sent, or going on, can be undone"""
    db.store([listing(1)])
    db.claim('1')
    assert (db.contacted()[0]['contact'], db.undo('1')) == ('started', False)  # may still be going on
    with sqlite3.connect(db.path) as conn:
        conn.execute("UPDATE listings SET contacted_at = datetime('now', '-5 minutes')")
    assert (db.undo('1'), db.contacted()) == (True, [])
    for state, undone in (('unclear', True), ('sent', False)):
        db.claim('1')
        db.finish('1', state)
        assert (db.contacted()[0]['contact'], db.undo('1')) == (state, undone)
