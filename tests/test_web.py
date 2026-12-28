import re
import sqlite3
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
    db.record('b', 0, [], [listing(5)])  # waiting to be emailed
    db.store([listing(4)])
    db.claim('1')
    db.sent('1')
    text = client.get('/').text
    assert 'name="min_price"' in text
    new, contacted = text.split('>Contacted<')
    assert (shown(new), shown(contacted)) == (['5', '3', '2'], ['1'])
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


def parts(text):
    """A press's answer: what replaces the button, the notice, new listings, contacted ones."""
    cell, notice, lists = re.split(r'<div id="(?:notice|lists)" hx-swap-oob="true">', text)
    new, _, contacted = lists.partition('>Contacted<')
    return cell.strip(), re.sub(r'<[^>]*>', '', notice).strip(), shown(new), shown(contacted)


@pytest.mark.usefixtures('details')
class TestContact:
    @pytest.fixture
    def client(self, folder, db, searches, messages, listing):
        """A page where listing 9 is new from a search."""
        db.record('a', 9, [], [listing(9)])
        db.emailed(db.to_email())
        return web.create_app(folder).test_client()

    def test_once(self, client, messages):
        """contact 2.1: one message, then the listing is contacted"""
        results = post(client, **FORM)
        assert re.findall(r'hx-post="([^"]+)"', results) == ['/contact/9', '/contact/8']
        assert results.count('hx-confirm="Send your message about 1 Example Street #') == 2
        assert 'Is it &lt;still&gt; available?' in client.get('/').text
        assert parts(post(client, '/contact/9')) == (
            'Sent',
            '1 Example Street #9: Sent to Pat &lt;Broker&gt;.',
            [],
            ['9'],
        )
        assert 'Already contacted' in post(client, '/contact/9')
        assert messages.all == [('9', Sender('Sam', 'sam@example.com', 'Is it <still> available?', None))]

    def test_two_presses_at_once(self, folder, client, messages, monkeypatch):
        """contact 2.1: a press while the first is being sent sends nothing"""
        other = web.create_app(folder).test_client()
        send, second = web.messages.send, []

        def press_again(listing_id, sender):
            second.append(post(other, '/contact/9'))
            return send(listing_id, sender)

        monkeypatch.setattr(web.messages, 'send', press_again)
        assert 'Sent to' in post(client, '/contact/9')
        assert 'Already contacted' in second[0]
        assert len(messages.all) == 1

    def test_not_sent(self, client, messages):
        """contact 2.2: says why, and the button is back"""
        messages.answer = NotSent('StreetEasy said: <no>')
        cell, notice, new, contacted = parts(post(client, '/contact/9'))
        assert 'hx-post="/contact/9"' in cell
        assert 'Not sent. StreetEasy said: &lt;no&gt;' in notice
        assert (new, contacted) == (['9'], [])
        messages.answer = None
        assert 'Sent' in post(client, '/contact/9')

    def test_maybe_sent(self, client, messages):
        """contact 2.3: counts as contacted, until it is undone"""
        messages.answer = Unclear('timed out')
        text = post(client, '/contact/9')
        assert 'check your email' in text and 'maybe sent' in text
        assert 'Already contacted' in post(client, '/contact/9')
        assert 'hx-post="/undo/9"' in client.get('/').text
        assert parts(post(client, '/undo/9'))[2:] == (['9'], [])
        messages.answer = None
        assert 'Sent' in post(client, '/contact/9')
        assert '/undo/' not in client.get('/').text
        assert parts(post(client, '/undo/9'))[2:] == ([], ['9'])

    def test_stopped_partway(self, client, db):
        """contact 2.3: the program died before it knew"""
        db.claim('9')
        text = client.get('/').text
        assert 'sending' in text and '/undo/' not in text
        with sqlite3.connect(db.path) as conn:
            conn.execute("UPDATE listings SET contacted_at = datetime('now', '-5 minutes')")
        text = client.get('/').text
        assert 'unfinished' in text and '/undo/9' in text

    def test_only_this_page(self, client, messages, monkeypatch):
        """contact 2.5: no token, another host name, or inside another page"""
        refused = client.post('/contact/9')
        assert (refused.status_code, 'Reload' in refused.text) == (400, True)
        assert client.get('/', headers={'Host': 'evil.example'}).status_code == 400
        assert client.get('/contact/9').status_code == 405
        assert client.get('/').headers['X-Frame-Options'] == 'DENY'
        assert messages.all == []

    def test_page_left_open(self, folder, client):
        """contact 2.5: the page's token doesn't run out"""
        assert web.create_app(folder).config['WTF_CSRF_TIME_LIMIT'] is None

    def test_phone_is_shown(self, folder, client, messages):
        """contact 1.1: all details that are sent are on the page, and none come from elsewhere"""
        page_text = client.get('/').text
        assert 'Sam (sam@example.com, no phone number)' in page_text
        assert 'from the environment' not in page_text
        with (folder / '.env').open('a') as file:
            file.write('PHONE=2125550100\n')
        assert 'Sam (sam@example.com, 2125550100)' in web.create_app(folder).test_client().get('/').text


@pytest.mark.parametrize('missing', ['NAME', 'EMAIL', 'MESSAGE'])
def test_no_details(folder, searches, messages, missing):
    """contact 2.4: no buttons, and nothing can be sent"""
    given = {'NAME': 'Sam', 'EMAIL': 'sam@example.com', 'MESSAGE': 'Hi'}
    del given[missing]
    (folder / '.env').write_text(''.join(f'{key}="{value}"\n' for key, value in given.items()))
    client = web.create_app(folder).test_client()
    assert 'hx-post="/contact' not in post(client, **FORM)
    assert 'set NAME, EMAIL and MESSAGE' in client.get('/').text
    assert 'Not sent' in post(client, '/contact/9')
    assert messages.all == []
