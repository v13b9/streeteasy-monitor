import re
from types import SimpleNamespace

import pytest
from pages import node, page

from streeteasymonitor import web
from streeteasymonitor.contact import NotSent, Sender, Unclear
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
def folder(db):
    return db.path.parent.parent


@pytest.fixture
def details(folder):
    (folder / '.env').write_text('NAME=Sam\nEMAIL=sam@example.com\nMESSAGE="Is it <still> available?"\nPHONE=\n')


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
def messages(monkeypatch):
    """The messages sent. `messages.answer` is what sending returns, or raises."""
    sent = SimpleNamespace(all=[], answer='Pat <Broker>')

    def send(listing_id, sender):
        sent.all.append((listing_id, sender))
        if isinstance(sent.answer, Exception):
            raise sent.answer
        return sent.answer

    monkeypatch.setattr(web.messages, 'send', send)
    return sent


@pytest.fixture
def client(folder, searches, messages):
    return web.create_app(folder).test_client()


def post(client, path='/', **fields):
    token = re.search(r'"X-CSRFToken": "([^"]+)"', client.get('/').text)
    assert token
    return client.post(path, data=fields, headers={'X-CSRFToken': token[1]}).text


def shown(text):
    """The IDs of the listings in some HTML."""
    return re.findall(r'href="https://streeteasy.com/building/1-example-street-brooklyn/(\d+)"', text)


def test_shows_listings(client, db, listing):
    """web 1.1: the form, listings that were sent, and contacted ones"""
    db.record('a', 0, [], [listing(1), listing(2), listing(3)])
    db.emailed(db.to_email())
    db.store([listing(4)])
    db.claim('1')
    text = client.get('/').text
    assert 'name="min_price"' in text
    new, contacted = text.split('>Contacted<')
    assert (shown(new), shown(contacted)) == (['3', '2'], ['1'])
    assert '$3,000' in new and '1 bed' in new


def test_runs_a_search(client, searches, db, listing):
    """web 1.2: listings not contacted yet are shown, and nothing is queued to be emailed"""
    db.store([listing(8)])
    db.claim('8')
    assert shown(post(client, **FORM)) == ['9']
    [query] = searches
    assert query == Query(('Park Slope',), 3000, 4000, 0, 2, 1, ('pets',))
    assert db.to_email() == []


def test_invalid_form(client, searches):
    """web 1.3: a form without a price runs nothing and says so"""
    assert 'Max Price' in post(client, **{k: v for k, v in FORM.items() if k != 'max_price'})
    assert 'Min Price: Number must be between 0 and' in post(client, **FORM | {'min_price': 99999})
    assert searches == []


def test_search_fails(client, monkeypatch):
    """web 1.4: the reason is shown"""

    def refuse(self, query):
        raise ReadError('streeteasy blocked: HTTP 403')

    monkeypatch.setattr(web.Reader, 'search', refuse)
    assert 'streeteasy blocked: HTTP 403' in post(client, **FORM)


def test_only_this_computer(monkeypatch, folder):
    """web 2.1: served on the loopback address, debugger off"""
    started = {}
    monkeypatch.setattr('flask.Flask.run', lambda self, **kwargs: started.update(kwargs))
    web.run(folder)
    assert started['host'] == '127.0.0.1'
    assert started['debug'] is False


def test_secret_key(monkeypatch, folder):
    """web 2.2: a random key, unless one is set"""
    monkeypatch.delenv('SECRET_KEY', raising=False)
    first, second = (web.create_app(folder).config['SECRET_KEY'] for _ in range(2))
    assert len(first) >= 32
    assert first != second
    monkeypatch.setenv('SECRET_KEY', 'mine')
    assert web.create_app(folder).config['SECRET_KEY'] == 'mine'


@pytest.mark.usefixtures('details')
class TestContact:
    def test_once(self, folder, searches, messages, db):
        """contact 2.1: one message, then the listing is contacted"""
        client = web.create_app(folder).test_client()
        results = post(client, **FORM)
        assert re.findall(r'hx-post="([^"]+)"', results) == ['/contact/9', '/contact/8']
        assert results.count('hx-confirm="Send your message about 1 Example Street #') == 2
        assert 'Is it &lt;still&gt; available?' in client.get('/').text
        assert post(client, '/contact/9') == 'Sent to Pat &lt;Broker&gt;'
        assert post(client, '/contact/9') == 'Already contacted.'
        assert messages.all == [('9', Sender('Sam', 'sam@example.com', 'Is it <still> available?', None))]
        assert [row['listing_id'] for row in db.contacted()] == ['9']

    def test_two_presses_at_once(self, folder, searches, messages, monkeypatch):
        """contact 2.1: a press while the first is being sent sends nothing"""
        client, other = (web.create_app(folder).test_client() for _ in range(2))
        post(client, **FORM)
        send, second = web.messages.send, []

        def press_again(listing_id, sender):
            second.append(post(other, '/contact/9'))
            return send(listing_id, sender)

        monkeypatch.setattr(web.messages, 'send', press_again)
        assert post(client, '/contact/9').startswith('Sent')
        assert second == ['Already contacted.']
        assert len(messages.all) == 1

    def test_not_sent(self, folder, searches, messages, db):
        """contact 2.2: says why, and can be tried again"""
        client = web.create_app(folder).test_client()
        post(client, **FORM)
        messages.answer = NotSent('StreetEasy said: <no>')
        assert post(client, '/contact/9') == 'Not sent. StreetEasy said: &lt;no&gt;'
        assert db.contacted() == []
        messages.answer = None
        assert post(client, '/contact/9') == 'Sent'

    def test_maybe_sent(self, folder, searches, messages, db):
        """contact 2.3: counts as contacted"""
        client = web.create_app(folder).test_client()
        post(client, **FORM)
        messages.answer = Unclear('timed out')
        assert 'check your email' in post(client, '/contact/9')
        assert post(client, '/contact/9') == 'Already contacted.'

    def test_only_this_page(self, folder, searches, messages, db, listing):
        """contact 2.5: no token, or another host name"""
        db.store([listing(9)])
        client = web.create_app(folder).test_client()
        assert client.post('/contact/9').status_code == 400
        assert client.get('/', headers={'Host': 'evil.example'}).status_code == 400
        assert client.get('/contact/9').status_code == 405
        assert messages.all == []


@pytest.mark.parametrize('missing', ['NAME', 'EMAIL', 'MESSAGE'])
def test_no_details(folder, searches, messages, db, listing, missing):
    """contact 2.4: no buttons, and nothing can be sent"""
    given = {'NAME': 'Sam', 'EMAIL': 'sam@example.com', 'MESSAGE': 'Hi'} | {missing: ' '}
    (folder / '.env').write_text(''.join(f'{key}="{value}"\n' for key, value in given.items()))
    client = web.create_app(folder).test_client()
    assert 'hx-post="/contact' not in post(client, **FORM)
    assert 'set NAME, EMAIL and MESSAGE' in client.get('/').text
    assert post(client, '/contact/9').startswith('Not sent')
    assert messages.all == []
