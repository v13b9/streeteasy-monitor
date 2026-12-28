import re
from types import SimpleNamespace

import pytest
from pages import node, page

from streeteasymonitor import web
from streeteasymonitor.reader import Query, ReadError, parse

FORM = {
    'min_price': 3000,
    'max_price': 4000,
    'min_beds': 0,
    'max_beds': 2,
    'min_baths': 1,
    'areas': ['Park Slope'],
    'amenities': ['pets'],
}


@pytest.fixture
def searches(monkeypatch):
    """The searches the page ran. Each finds an ad and listings 9 and 8."""
    ran = []
    ad = node(10)

    def search(self, query):
        ran.append(query)
        return SimpleNamespace(listings=parse(page(ad, node(9), node(8), sponsored=[ad]))[0])

    monkeypatch.setattr(web.Reader, 'search', search)
    return ran


@pytest.fixture
def client(db, searches):
    return web.create_app(db.path.parent.parent).test_client()


def post(client, **fields):
    token = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', client.get('/').text)
    assert token
    return client.post('/', data={'csrf_token': token[1], **fields})


def test_shows_contacted_listings(client, db, listing):
    """web 1.1: the page has the form and the contacted listings"""
    db.record('a', 1, [listing(1), listing(2)], to_email=False)
    db.set_contacted('1')
    page = client.get('/').text
    assert 'name="min_price"' in page
    for text in ('1 Example Street #1<', 'Park Slope', '$3,000'):
        assert text in page
    assert '1 Example Street #2' not in page


def test_runs_a_search(client, searches, db, listing):
    """web 1.2: a valid form runs the search, and listings not contacted yet link to StreetEasy"""
    db.record('a', 8, [listing(8)], to_email=False)
    db.set_contacted('8')
    response = post(client, **FORM)
    assert 'href="https://streeteasy.com/building/1-example-street-brooklyn/9"' in response.text
    assert re.findall(r'brooklyn/(\d+)"', response.text) == ['9']
    [query] = searches
    assert (query.min_price, query.max_price, query.min_beds, query.min_baths) == (3000, 4000, 0, 1)
    assert query.url() == Query(('Park Slope',), 3000, 4000, 0, 2, 1, ('pets',)).url()


def test_invalid_form(client, searches):
    """web 1.3: a form without a price runs nothing and says so"""
    response = post(client, **{k: v for k, v in FORM.items() if k != 'max_price'})
    assert 'Max Price' in response.text
    assert searches == []


def test_out_of_range(client, searches):
    """web 1.3: says which values are allowed"""
    assert 'Min Price: Number must be between 0 and' in post(client, **FORM | {'min_price': 99999}).text
    assert searches == []


def test_search_fails(client, monkeypatch):
    """web 1.4: the reason is shown"""

    def refuse(self, query):
        raise ReadError('streeteasy blocked: HTTP 403')

    monkeypatch.setattr(web.Reader, 'search', refuse)
    assert 'streeteasy blocked: HTTP 403' in post(client, **FORM).text


def test_only_this_computer(monkeypatch, db):
    """web 2.1: served on the loopback address, debugger off"""
    started = {}
    monkeypatch.setattr('flask.Flask.run', lambda self, **kwargs: started.update(kwargs))
    web.run(db.path.parent.parent)
    assert started['host'] == '127.0.0.1'
    assert started['debug'] is False


def test_secret_key(monkeypatch, db):
    """web 2.2: a random key, unless one is set"""
    monkeypatch.delenv('SECRET_KEY', raising=False)
    first, second = (web.create_app(db.path.parent.parent).config['SECRET_KEY'] for _ in range(2))
    assert len(first) >= 32
    assert first != second
    monkeypatch.setenv('SECRET_KEY', 'mine')
    assert web.create_app(db.path.parent.parent).config['SECRET_KEY'] == 'mine'
