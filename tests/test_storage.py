import sqlite3


def test_starts_empty(db):
    """storage 1.1: a new database has no listings"""
    assert db.get_listings_sorted() == []
    assert db.get_existing_ids() == set()


def test_stored_once(db, listing):
    """storage 1.2: adding a listing again changes nothing"""
    db.insert_new_listing(listing)
    db.insert_new_listing(listing | {'price': '9999'})
    [stored] = db.get_listings_sorted()
    assert stored['price'] == 3000
    assert db.get_existing_ids() == {'1'}


def test_newest_first(db, listing):
    """storage 1.3: the last one contacted comes first"""
    for listing_id, day in (('1', '2024-01-01'), ('2', '2024-01-03'), ('3', '2024-01-02')):
        db.insert_new_listing(listing | {'listing_id': listing_id})
        with sqlite3.connect(db.db_path) as conn:
            conn.execute('UPDATE listings SET created_at = ? WHERE listing_id = ?', (day, listing_id))
    assert [row['listing_id'] for row in db.get_listings_sorted()] == ['2', '3', '1']
