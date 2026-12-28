import re

import pytest

import app as web
from app import app as entry

FORM = {'min_price': 3000, 'max_price': 4000, 'min_beds': 1, 'max_beds': 2, 'baths': 1, 'areas': ['Park Slope']}


@pytest.fixture
def searches(monkeypatch):
    """The searches the page ran, without running them."""
    ran = []
    monkeypatch.setattr(web, 'main', lambda **kwargs: ran.append(kwargs))
    return ran


@pytest.fixture
def client(db, searches):
    return web.create_app().test_client()


def post(client, **fields):
    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', client.get('/').text)
    assert token
    return client.post('/', data={'csrf_token': token[1], **fields})


def test_shows_contacted_listings(client, db, listing):
    """web 1.1: the page has the form and the contacted listings"""
    db.insert_new_listing(listing)
    page = client.get('/').text
    assert 'name="min_price"' in page
    for text in ('1 Example Street #1A', 'Park Slope', '$3,000'):
        assert text in page


def test_runs_a_search(client, searches, db, listing):
    """web 1.2: a valid form runs the search and returns the table"""
    db.insert_new_listing(listing)
    response = post(client, **FORM)
    assert response.status_code == 200
    assert '1 Example Street #1A' in response.text
    [ran] = searches
    assert (ran['min_price'], ran['max_price'], ran['areas']) == (3000, 4000, ['Park Slope'])


def test_invalid_form(client, searches):
    """web 1.3: a form without a price runs nothing"""
    response = post(client, **{k: v for k, v in FORM.items() if k != 'max_price'})
    assert response.status_code == 302
    assert searches == []


def test_only_this_computer(monkeypatch, db):
    """web 2.1: served on the loopback address, debugger off"""
    started = {}
    monkeypatch.setattr('flask.Flask.run', lambda self, **kwargs: started.update(kwargs))
    entry.run()
    assert started['host'] == '127.0.0.1'
    assert started['debug'] is False


def test_secret_key(monkeypatch, db):
    """web 2.2: a random key, unless one is set"""
    monkeypatch.delenv('SECRET_KEY', raising=False)
    first, second = (web.create_app().config['SECRET_KEY'] for _ in range(2))
    assert len(first) >= 32
    assert first != second
    monkeypatch.setenv('SECRET_KEY', 'mine')
    assert web.create_app().config['SECRET_KEY'] == 'mine'
